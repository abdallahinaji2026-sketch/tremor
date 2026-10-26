"""Run the MNN-LLM extraction probe.

One model load, N identical runs per input, strict JSON parsing, and per-run
timing/memory. Results are appended to JSONL so an interrupted run is inspectable.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from common import (
    MANIFEST_PATH,
    META_PATH,
    MODEL_CONFIG_PATH,
    MODEL_DIR,
    RUNS_PATH,
    build_prompt,
    item_text,
    load_items,
    parse_model_json,
    validate_record,
    advisory_hits,
    RESULTS_DIR,
)

MAX_INPUT_CHARS = 8000
REQUIRED_MODEL_FILES = (
    "config.json",
    "llm_config.json",
    "llm.mnn",
    "llm.mnn.weight",
    "tokenizer.txt",
    "embeddings_bf16.bin",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_model_files() -> dict[str, Any]:
    if not MODEL_CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"model config not found: {MODEL_CONFIG_PATH}\n"
            "See experiments/mnn_probe/SETUP.md for the download command."
        )
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected = manifest.get("files", {})
    files: dict[str, Any] = {}
    problems: list[str] = []
    for name in REQUIRED_MODEL_FILES:
        path = MODEL_DIR / name
        if not path.exists():
            problems.append(f"missing {name}")
            continue
        size = path.stat().st_size
        files[name] = {"size": size, "sha256": sha256_file(path)}
        wanted = expected.get(name)
        if isinstance(wanted, int) and size != wanted:
            problems.append(f"{name}: size {size} != expected {wanted}")
    if problems:
        raise RuntimeError("model files are incomplete or changed:\n- " + "\n- ".join(problems))
    return {"directory": str(MODEL_DIR), "revision": manifest.get("revision"), "files": files}


def command_output(command: list[str], timeout: int = 10) -> str | None:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (completed.stdout or completed.stderr or "").strip()
    return text or None


def host_info() -> dict[str, Any]:
    memory = psutil.virtual_memory()
    info: dict[str, Any] = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_logical": psutil.cpu_count(logical=True),
        "cpu_physical": psutil.cpu_count(logical=False),
        "cpu": command_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor).Name",
            ]
        )
        if os.name == "nt"
        else platform.processor() or None,
        "ram_gb": round(memory.total / (1024**3), 2),
        "gpu": None,
    }
    if shutil.which("nvidia-smi"):
        info["gpu"] = command_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total",
                "--format=csv,noheader",
            ]
        )
    return info


def mnn_version() -> str:
    try:
        return importlib.metadata.version("MNN")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def git_commit() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    commit = completed.stdout.strip()
    return commit or None


def peak_memory_mb(process: psutil.Process) -> float:
    info = process.memory_info()
    peak = getattr(info, "peak_wset", None) or info.rss
    return round(peak / (1024**2), 1)


def read_completed(path: Path) -> tuple[str | None, set[tuple[str, int]]]:
    if not path.exists():
        return None, set()
    run_id = None
    completed: set[tuple[str, int]] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        run_id = run_id or record.get("run_id")
        if not record.get("error"):
            completed.add((str(record.get("item_id")), int(record.get("run_index", -1))))
    return run_id, completed


def make_model(args: argparse.Namespace) -> tuple[Any, Any, float, dict[str, Any], bool]:
    mllm = importlib.import_module("MNN.llm")
    config: dict[str, Any] = {
        "backend_type": "cpu",
        "thread_num": args.threads,
        "precision": "low",
        "memory": "low",
        "max_all_tokens": 4096,
        "max_new_tokens": args.max_new_tokens,
        "reuse_kv": False,
        "use_template": True,
        "sampler_type": args.sampler,
    }
    if args.sampler == "temperature":
        config["temperature"] = args.temperature
        config["top_k"] = args.top_k

    started = time.perf_counter()
    model = mllm.create(str(MODEL_CONFIG_PATH))
    set_config_ok = bool(model.set_config(config))
    model.load()
    load_seconds = time.perf_counter() - started
    status = model.context.status
    if status == mllm.LlmStatus.NOT_LOADED:
        raise RuntimeError(
            f"model failed to load (status={status}, set_config returned {set_config_ok!r})"
        )
    return mllm, model, load_seconds, config, set_config_ok


def run_one(
    mllm: Any,
    model: Any,
    item: dict[str, Any],
    text: str,
    source_kind: str,
    run_index: int,
    args: argparse.Namespace,
    run_id: str,
    process: psutil.Process,
) -> dict[str, Any]:
    truncated = len(text) > MAX_INPUT_CHARS
    used_text = text[:MAX_INPUT_CHARS] if truncated else text
    prompt = build_prompt(used_text)

    model.reset()
    started = time.perf_counter()
    error: str | None = None
    raw: Any = None
    try:
        raw = model.response(prompt)
    except Exception as exc:  # noqa: BLE001 - record, don't abort the whole run
        error = f"{type(exc).__name__}: {exc}"
    wall_seconds = time.perf_counter() - started

    context: dict[str, Any] = {}
    native_log: str | None = None
    try:
        ctx = model.context
        context = {
            "status": str(ctx.status),
            "prompt_len": int(ctx.prompt_len),
            "gen_seq_len": int(ctx.gen_seq_len),
            "all_seq_len": int(ctx.all_seq_len),
            "prefill_us": int(ctx.prefill_us),
            "decode_us": int(ctx.decode_us),
            "sample_us": int(ctx.sample_us),
        }
    except Exception as exc:  # noqa: BLE001
        context = {"error": f"{type(exc).__name__}: {exc}"}
    try:
        log = model.get_log()
        native_log = log.strip()[:8000] if isinstance(log, str) and log.strip() else None
    except Exception:  # noqa: BLE001
        native_log = None

    parsed, parse_method, parse_error = parse_model_json(raw)
    schema_errors = validate_record(parsed) if parsed is not None else ["not_parsed"]
    advisory = advisory_hits(parsed.get("one_line_summary")) if parsed else []

    decode_us = int(context.get("decode_us") or 0)
    gen_tokens = int(context.get("gen_seq_len") or 0)
    tokens_per_second = (gen_tokens / (decode_us / 1e6)) if decode_us > 0 else None

    return {
        "run_id": run_id,
        "timestamp": utc_now(),
        "item_id": item["id"],
        "title": item["title"],
        "run_index": run_index,
        "input_kind": source_kind,
        "input_chars": len(text),
        "input_truncated": truncated,
        "prompt": prompt,
        "raw": raw,
        "parsed": parsed,
        "parse_method": parse_method,
        "parse_error": parse_error,
        "json_valid": parsed is not None,
        "schema_valid": parsed is not None and not schema_errors,
        "schema_errors": schema_errors,
        "advisory_hits": advisory,
        "metrics": {
            "wall_ms": round(wall_seconds * 1000.0, 2),
            "ttft_ms": (
                round(int(context.get("prefill_us") or 0) / 1000.0, 2)
                if context.get("prefill_us") is not None
                else None
            ),
            "prefill_ms": (
                round(int(context.get("prefill_us") or 0) / 1000.0, 2)
                if context.get("prefill_us") is not None
                else None
            ),
            "decode_ms": round(decode_us / 1000.0, 2) if decode_us else None,
            "sample_ms": (
                round(int(context.get("sample_us") or 0) / 1000.0, 2)
                if context.get("sample_us") is not None
                else None
            ),
            "tokens_per_second": round(tokens_per_second, 2) if tokens_per_second else None,
            "prompt_tokens": context.get("prompt_len"),
            "generated_tokens": context.get("gen_seq_len"),
            "status": context.get("status"),
            "peak_wset_mb": peak_memory_mb(process),
        },
        "native_log": native_log,
        "error": error,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3, help="runs per item (default: 3)")
    parser.add_argument("--limit", type=int, default=None, help="only the first N items")
    parser.add_argument("--item", action="append", default=None, help="only this item id (repeatable)")
    parser.add_argument("--threads", type=int, default=8, help="MNN CPU threads (default: 8)")
    parser.add_argument("--max-new-tokens", type=int, default=192)
    parser.add_argument("--sampler", choices=("greedy", "temperature"), default="greedy")
    parser.add_argument("--temperature", type=float, default=0.01)
    parser.add_argument("--top-k", type=int, default=1)
    parser.add_argument("--out", type=Path, default=RUNS_PATH)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--no-warmup", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    items = load_items()
    if args.item:
        wanted = set(args.item)
        items = [item for item in items if item["id"] in wanted]
        missing = wanted - {item["id"] for item in items}
        if missing:
            raise SystemExit(f"unknown item id(s): {sorted(missing)}")
    if args.limit is not None:
        items = items[: args.limit]
    if not items:
        raise SystemExit("no items to run")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)

    prior_run_id, completed = (None, set())
    if args.resume:
        prior_run_id, completed = read_completed(args.out)
    run_id = prior_run_id or datetime.now(timezone.utc).strftime("mnn-%Y%m%dT%H%M%SZ")

    model_files = check_model_files()
    process = psutil.Process(os.getpid())
    meta: dict[str, Any] = {
        "run_id": run_id,
        "started_at": utc_now(),
        "finished_at": None,
        "status": "running",
        "args": {key: (str(value) if isinstance(value, Path) else value) for key, value in vars(args).items()},
        "host": host_info(),
        "mnn_version": mnn_version(),
        "python_executable": sys.executable,
        "git_commit": git_commit(),
        "model": model_files,
        "items": len(items),
        "runs_per_item": args.runs,
        "total_planned_runs": len(items) * args.runs,
    }
    META_PATH.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if not args.quiet:
        print(f"loading {MODEL_CONFIG_PATH} ...", file=sys.stderr, flush=True)
    mllm, model, load_seconds, model_config, set_config_ok = make_model(args)
    meta["model_config"] = model_config
    meta["set_config_return"] = set_config_ok
    meta["load_seconds"] = round(load_seconds, 3)
    if not args.quiet:
        print(f"model loaded in {load_seconds:.1f}s; status={model.context.status}", file=sys.stderr, flush=True)

    if not args.no_warmup:
        warm_started = time.perf_counter()
        try:
            model.reset()
            warm_raw = model.response("Reply with the single word ok.")
            warm_ctx = model.context
            meta["warmup"] = {
                "wall_ms": round((time.perf_counter() - warm_started) * 1000.0, 2),
                "raw": warm_raw,
                "status": str(warm_ctx.status),
                "generated_tokens": int(warm_ctx.gen_seq_len),
            }
        except Exception as exc:  # noqa: BLE001
            meta["warmup"] = {"error": f"{type(exc).__name__}: {exc}"}
        model.reset()
        if not args.quiet:
            print(f"warmup: {meta['warmup']}", file=sys.stderr, flush=True)

    mode = "a" if args.resume else "w"
    failures = 0
    total = len(items) * args.runs
    done = 0
    with args.out.open(mode, encoding="utf-8", newline="\n") as handle:
        for item in items:
            text, source_kind = item_text(item)
            for run_index in range(1, args.runs + 1):
                if args.resume and (item["id"], run_index) in completed:
                    done += 1
                    continue
                record = run_one(
                    mllm,
                    model,
                    item,
                    text,
                    source_kind,
                    run_index,
                    args,
                    run_id,
                    process,
                )
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
                done += 1
                if record["error"]:
                    failures += 1
                if not args.quiet:
                    metrics = record["metrics"]
                    print(
                        f"[{done}/{total}] {item['id']} run {run_index}/{args.runs} "
                        f"{record['input_kind']} wall={metrics['wall_ms']}ms "
                        f"tok/s={metrics['tokens_per_second']} "
                        f"json={record['json_valid']} schema={record['schema_valid']} "
                        f"peak={metrics['peak_wset_mb']}MB",
                        file=sys.stderr,
                        flush=True,
                    )

    meta["finished_at"] = utc_now()
    meta["status"] = "ok" if failures == 0 else "completed_with_errors"
    meta["failures"] = failures
    meta["results_path"] = str(args.out)
    META_PATH.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not args.quiet:
        print(f"wrote {args.out} ({done} runs, {failures} errors)", file=sys.stderr)
    return 0 if failures == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
