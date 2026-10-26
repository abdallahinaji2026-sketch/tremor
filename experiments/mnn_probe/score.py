"""Score the MNN-LLM probe against the curated rows.

Primary denominator is every attempted run: a parse failure is a field failure.
A secondary table excludes malformed records so formatting and reasoning are
visible separately. No cloud baseline is invented; absence is reported.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from common import (
    DATE_RE,
    META_PATH,
    REPO_DIR,
    RESULTS_DIR,
    RUNS_PATH,
    SUMMARY_PATH,
    as_number,
    describe,
    gold_vessels,
    load_curation,
    norm_enum,
    norm_vessel_set,
    parse_date,
    spearman,
    validate_record,
    within_days,
)

CORE_FIELDS = ("event_type", "vessel", "chokepoint", "actor")
FIELD_LABELS = {
    "event_type": "event_type",
    "vessel": "vessel_name",
    "chokepoint": "chokepoint",
    "chokepoint_alias": "chokepoint (alias-normalized)",
    "actor": "actor_type",
    "date": "date_mentioned (exact)",
    "date_1d": "date_mentioned (±1 day)",
}

CHOKEPOINT_ALIASES = {
    "strait_of_hormuz": "hormuz",
    "hormuz_strait": "hormuz",
    "gulf_of_oman": "hormuz",
    "persian_gulf": "hormuz",
    "bab_el_mandeb": "bab_el_mandeb",
    "bab_el_mandab": "bab_el_mandeb",
    "bab_al_mandab": "bab_el_mandeb",
    "red_sea": "bab_el_mandeb",
    "southern_red_sea": "bab_el_mandeb",
    "suez_canal": "suez",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def canonical(field: str, value: Any) -> Any:
    if field in {"event_type", "chokepoint", "actor"}:
        return norm_enum(value) if value is not None else None
    if field == "vessel":
        return tuple(sorted(norm_vessel_set(value)))
    if field == "date":
        parsed = parse_date(value)
        if parsed is None:
            return None
        if parsed == "INVALID":
            return "INVALID"
        return parsed.isoformat()
    return value


def alias_chokepoint(value: Any) -> Any:
    normalized = norm_enum(value) if value is not None else None
    return CHOKEPOINT_ALIASES.get(str(normalized), normalized)


def score_run(record: dict[str, Any], gold: dict[str, Any]) -> dict[str, Any]:
    parsed = record.get("parsed")
    item_id = str(record.get("item_id"))
    run_index = int(record.get("run_index", -1))
    gold_date = date.fromisoformat(str(gold["date"]))
    gold_event = norm_enum(gold["subtype"])
    gold_choke = norm_enum(gold["chokepoint_id"])
    gold_actor = norm_enum(gold["actor_class"])
    gold_vessel_set = gold_vessels(gold)

    if not isinstance(parsed, dict):
        return {
            "item_id": item_id,
            "run_index": run_index,
            "parsed": None,
            "pred": {},
            "json_valid": False,
            "schema_valid": False,
            "schema_errors": record.get("schema_errors") or ["not_parsed"],
            "alias_schema_valid": False,
            "alias_schema_errors": ["not_parsed"],
            "event_type_ok": False,
            "vessel_ok": False,
            "chokepoint_ok": False,
            "chokepoint_alias_ok": False,
            "actor_ok": False,
            "date_status": "parse_failure",
            "date_ok": False,
            "date_ok_1d": False,
            "date_non_null": False,
            "date_format_ok": False,
            "date_abstained": False,
            "n_correct_4": 0,
            "n_correct_5": 0,
            "confidence": None,
            "severity": None,
            "advisory_hits": list(record.get("advisory_hits") or []),
            "error": record.get("error"),
            "metrics": record.get("metrics") or {},
            "input_kind": record.get("input_kind"),
        }

    pred_event = canonical("event_type", parsed.get("event_type"))
    pred_vessel = canonical("vessel", parsed.get("vessel_name"))
    pred_choke = canonical("chokepoint", parsed.get("chokepoint"))
    pred_actor = canonical("actor", parsed.get("actor_type"))
    raw_date = parsed.get("date_mentioned")
    date_non_null = raw_date is not None and str(raw_date).strip() != ""
    date_format_ok = (not date_non_null) or (
        isinstance(raw_date, str) and bool(DATE_RE.fullmatch(raw_date.strip()))
    )
    parsed_date = parse_date(raw_date)
    date_abstained = (not date_non_null) or parsed_date is None

    if parsed_date is None:
        date_status = "not_stated"
    elif parsed_date == "INVALID":
        date_status = "invalid"
    elif parsed_date == gold_date:
        date_status = "exact"
    elif within_days(parsed_date, gold_date, 1):
        date_status = "within_1_day"
    else:
        date_status = "wrong"

    event_type_ok = pred_event == gold_event
    vessel_ok = pred_vessel == tuple(sorted(gold_vessel_set))
    chokepoint_ok = pred_choke == gold_choke
    chokepoint_alias_ok = alias_chokepoint(parsed.get("chokepoint")) == gold_choke
    actor_ok = pred_actor == gold_actor
    date_ok = date_status == "exact"
    date_ok_1d = date_status in {"exact", "within_1_day"}
    n_correct_4 = sum((event_type_ok, vessel_ok, chokepoint_ok, actor_ok))
    n_correct_5 = n_correct_4 + int(date_ok)

    confidence = as_number(parsed.get("confidence"))
    if confidence is not None and not 0.0 <= confidence <= 1.0:
        confidence = None
    severity = as_number(parsed.get("severity"))
    if severity is not None and not 0.0 <= severity <= 1.0:
        severity = None
    schema_errors = validate_record(parsed)
    alias_obj = dict(parsed)
    alias_obj["chokepoint"] = alias_chokepoint(parsed.get("chokepoint"))
    parsed_date_value = parse_date(parsed.get("date_mentioned"))
    if isinstance(parsed_date_value, date):
        alias_obj["date_mentioned"] = parsed_date_value.isoformat()
    alias_schema_errors = validate_record(alias_obj)

    return {
        "item_id": item_id,
        "run_index": run_index,
        "parsed": parsed,
        "pred": {
            "event_type": pred_event,
            "vessel_name": pred_vessel,
            "chokepoint": pred_choke,
            "actor_type": pred_actor,
            "date_mentioned": (
                "INVALID"
                if parsed_date == "INVALID"
                else (parsed_date.isoformat() if isinstance(parsed_date, date) else None)
            ),
            "severity": severity,
            "confidence": confidence,
            "one_line_summary": parsed.get("one_line_summary"),
        },
        "json_valid": bool(record.get("json_valid", True)),
        # Revalidate the parsed object with the current schema rules rather than
        # trusting the stored flag. This keeps scoring stable if the validator
        # is tightened after a long run has already produced raw records.
        "schema_valid": not schema_errors,
        "schema_errors": schema_errors,
        "alias_schema_valid": not alias_schema_errors,
        "alias_schema_errors": alias_schema_errors,
        "event_type_ok": event_type_ok,
        "vessel_ok": vessel_ok,
        "chokepoint_ok": chokepoint_ok,
        "chokepoint_alias_ok": chokepoint_alias_ok,
        "actor_ok": actor_ok,
        "date_status": date_status,
        "date_ok": date_ok,
        "date_ok_1d": date_ok_1d,
        "date_non_null": date_non_null,
        "date_format_ok": date_format_ok,
        "date_abstained": date_abstained,
        "n_correct_4": n_correct_4,
        "n_correct_5": n_correct_5,
        "confidence": confidence,
        "severity": severity,
        "advisory_hits": list(record.get("advisory_hits") or []),
        "error": record.get("error"),
        "metrics": record.get("metrics") or {},
        "input_kind": record.get("input_kind"),
    }


def majority(values: list[Any]) -> tuple[Any, int, bool]:
    if not values:
        return None, 0, False
    counter = Counter(repr(value) for value in values)
    top = counter.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return "TIE", top[0][1], True
    best_repr = top[0][0]
    for value in values:
        if repr(value) == best_repr:
            return value, top[0][1], False
    return top[0][0], top[0][1], False


def fmt_value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, tuple):
        return ", ".join(value) if value else "—"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) if value else "—"
    return str(value)


def markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def accuracy(values: list[bool]) -> float | None:
    if not values:
        return None
    return round(sum(1 for value in values if value) / len(values), 4)


def pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def build_summary(records: list[dict[str, Any]], gold_rows: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    gold_by_id = {str(row["id"]): row for row in gold_rows}
    scored = [score_run(record, gold_by_id[str(record["item_id"])]) for record in records]

    # Keep the last completed attempt for each (item, run_index).
    deduped: dict[tuple[str, int], dict[str, Any]] = {}
    for record in scored:
        deduped[(record["item_id"], record["run_index"])] = record
    scored = list(deduped.values())

    by_item: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in scored:
        by_item[record["item_id"]].append(record)
    for item in by_item.values():
        item.sort(key=lambda record: record["run_index"])

    n_runs = len(scored)
    runs_per_item = Counter(record["item_id"] for record in scored)
    run_counts = sorted(set(runs_per_item.values()))

    schema_error_counts: Counter[str] = Counter()
    for record in scored:
        for error in record["schema_errors"]:
            schema_error_counts[error.split("=", 1)[0]] += 1

    validity = {
        "json_valid": accuracy([record["json_valid"] for record in scored]),
        "schema_valid": accuracy([record["schema_valid"] for record in scored]),
        "alias_schema_valid": accuracy([record["alias_schema_valid"] for record in scored]),
        "run_error_free": accuracy([not record["error"] for record in scored]),
        "parse_failures": sum(1 for record in scored if not record["json_valid"]),
        "schema_failures": sum(1 for record in scored if not record["schema_valid"]),
        "alias_schema_failures": sum(1 for record in scored if not record["alias_schema_valid"]),
        "run_errors": sum(1 for record in scored if record["error"]),
        "schema_error_counts": dict(schema_error_counts.most_common()),
    }

    all_runs: dict[str, float | None] = {}
    json_runs: dict[str, float | None] = {}
    schema_runs: dict[str, float | None] = {}
    json_records = [record for record in scored if record["json_valid"]]
    schema_records = [record for record in scored if record["schema_valid"]]

    def field_ok(record: dict[str, Any], field: str) -> bool:
        if field == "date":
            return bool(record["date_ok"])
        if field == "date_1d":
            return bool(record["date_ok_1d"])
        if field == "chokepoint_alias":
            return bool(record["chokepoint_alias_ok"])
        return bool(record[f"{field}_ok"])

    for field in ("event_type", "vessel", "chokepoint", "chokepoint_alias", "actor", "date", "date_1d"):
        all_runs[field] = accuracy([field_ok(record, field) for record in scored])
        json_runs[field] = accuracy([field_ok(record, field) for record in json_records])
        schema_runs[field] = accuracy([field_ok(record, field) for record in schema_records])

    def run_region(record: dict[str, Any]) -> str:
        chokepoint = norm_enum(gold_by_id[record["item_id"]]["chokepoint_id"])
        if chokepoint == "bab_el_mandeb":
            return "Red Sea / Bab el-Mandeb"
        if chokepoint == "hormuz":
            return "Hormuz / Gulf of Oman"
        return "other"

    by_region: dict[str, Any] = {}
    for region in sorted({run_region(record) for record in scored}):
        region_records = [record for record in scored if run_region(record) == region]
        by_region[region] = {
            "runs": len(region_records),
            "items": len({record["item_id"] for record in region_records}),
            "accuracy": {
                field: accuracy([field_ok(record, field) for record in region_records])
                for field in ("event_type", "vessel", "chokepoint", "actor", "date")
            },
        }

    date_status_counts = Counter(record["date_status"] for record in scored)
    parsed_scored = [record for record in scored if record["json_valid"]]
    date_literal_null = [record for record in parsed_scored if not record["date_non_null"]]
    date_null_like = [
        record
        for record in parsed_scored
        if record["date_non_null"] and record["date_abstained"]
    ]
    date_concrete = [
        record
        for record in parsed_scored
        if record["date_non_null"] and not record["date_abstained"]
    ]
    date_strict = [record for record in date_concrete if record["date_format_ok"]]
    date_non_strict = [record for record in date_concrete if not record["date_format_ok"]]

    source_fields = {
        "event_type": "event_type",
        "vessel": "vessel_name",
        "chokepoint": "chokepoint",
        "actor": "actor_type",
    }
    consistency: dict[str, Any] = {}
    for field in CORE_FIELDS:
        stable = 0
        eligible = 0
        for item_records in by_item.values():
            if len(item_records) < 2:
                continue
            eligible += 1
            values = [
                canonical(field, record["parsed"].get(source_fields[field]))
                for record in item_records
                if record["parsed"] is not None
            ]
            if len(values) == len(item_records) and len(set(map(repr, values))) == 1:
                stable += 1
        consistency[field] = {
            "stable_items": stable,
            "eligible_items": eligible,
            "rate": round(stable / eligible, 4) if eligible else None,
        }

    all_core_stable = 0
    all_valid_items = 0
    for item_records in by_item.values():
        if not all(record["schema_valid"] for record in item_records):
            continue
        all_valid_items += 1
        field_values = {
            field: {
                repr(canonical(field, record["parsed"].get(source_fields[field])))
                for record in item_records
            }
            for field in CORE_FIELDS
        }
        if all(len(values) == 1 for values in field_values.values()):
            all_core_stable += 1
    consistency["all_core_fields"] = {
        "stable_items": all_core_stable,
        "eligible_items": all_valid_items,
        "rate": round(all_core_stable / all_valid_items, 4) if all_valid_items else None,
    }

    latency: dict[str, Any] = {}
    for key in ("wall_ms", "ttft_ms", "prefill_ms", "decode_ms", "tokens_per_second", "peak_wset_mb", "prompt_tokens", "generated_tokens"):
        values = [
            record["metrics"].get(key)
            for record in scored
            if isinstance(record["metrics"].get(key), (int, float))
        ]
        latency[key] = describe(values)

    status_counts = Counter(
        str(record["metrics"].get("status")) for record in scored
    )
    correct4_counts = Counter(record["n_correct_4"] for record in scored)
    correct5_counts = Counter(record["n_correct_5"] for record in scored)
    confidence_values = [record["confidence"] for record in scored if record["confidence"] is not None]
    severity_values = [record["severity"] for record in scored if record["severity"] is not None]
    confidence_by_correct: dict[str, Any] = {}
    for correct in range(5):
        values = [
            record["confidence"]
            for record in scored
            if record["n_correct_4"] == correct and record["confidence"] is not None
        ]
        confidence_by_correct[str(correct)] = {
            "n": len(values),
            "mean": round(statistics.fmean(values), 4) if values else None,
            "median": round(statistics.median(values), 4) if values else None,
        }
    rho4 = spearman(
        [record["confidence"] for record in scored if record["confidence"] is not None],
        [record["n_correct_4"] for record in scored if record["confidence"] is not None],
    )
    rho5 = spearman(
        [record["confidence"] for record in scored if record["confidence"] is not None],
        [record["n_correct_5"] for record in scored if record["confidence"] is not None],
    )

    advisory_violations = [record for record in scored if record["advisory_hits"]]
    advisory_examples = [
        {
            "item_id": record["item_id"],
            "run_index": record["run_index"],
            "summary": record["pred"].get("one_line_summary"),
            "hits": record["advisory_hits"],
        }
        for record in advisory_violations[:8]
    ]

    field_names = {
        "event_type": "event_type",
        "vessel": "vessel_name",
        "chokepoint": "chokepoint",
        "actor": "actor_type",
    }
    worst: list[dict[str, Any]] = [
        record
        for record in scored
        if (not record["json_valid"]) or (not record["schema_valid"]) or record["n_correct_4"] < 4
    ]
    worst.sort(
        key=lambda record: (
            0 if (not record["json_valid"] or not record["schema_valid"]) else 1,
            record["n_correct_4"],
            -(record["confidence"] or 0.0),
        )
    )
    seen_items: set[str] = set()
    worst_unique: list[dict[str, Any]] = []
    for record in worst:
        item_key = str(record["item_id"])
        if item_key in seen_items:
            continue
        seen_items.add(item_key)
        worst_unique.append(record)
        if len(worst_unique) >= 5:
            break

    per_item: list[dict[str, Any]] = []
    for gold in gold_rows:
        item_id = str(gold["id"])
        item_records = by_item.get(item_id, [])
        gold_date = date.fromisoformat(str(gold["date"]))
        if not item_records:
            per_item.append({"item_id": item_id, "runs": 0})
            continue
        run1 = next((record for record in item_records if record["run_index"] == 1), item_records[0])
        majority_values = {}
        for field in CORE_FIELDS:
            source_field = {
                "event_type": "event_type",
                "vessel": "vessel_name",
                "chokepoint": "chokepoint",
                "actor": "actor_type",
            }[field]
            parsed_values = [
                canonical(field, record["parsed"].get(source_field))
                for record in item_records
                if record["parsed"] is not None
            ]
            value, count, tied = majority(parsed_values)
            majority_values[field] = {
                "value": value,
                "count": count,
                "tied": tied,
            }
        confidences = [record["confidence"] for record in item_records if record["confidence"] is not None]
        per_item.append(
            {
                "item_id": item_id,
                "title": gold.get("title"),
                "date": str(gold.get("date")),
                "gold": {
                    "event_type": norm_enum(gold.get("subtype")),
                    "vessels": sorted(gold_vessels(gold)),
                    "chokepoint": norm_enum(gold.get("chokepoint_id")),
                    "actor_type": norm_enum(gold.get("actor_class")),
                    "date": gold_date.isoformat(),
                },
                "runs": len(item_records),
                "run1": {
                    "value": {
                        "event_type": run1["pred"].get("event_type"),
                        "vessels": fmt_value(run1["pred"].get("vessel_name")),
                        "chokepoint": run1["pred"].get("chokepoint"),
                        "actor_type": run1["pred"].get("actor_type"),
                        "date": run1["pred"].get("date_mentioned"),
                        "confidence": run1["confidence"],
                    },
                    "correct_4": run1["n_correct_4"],
                    "schema_valid": run1["schema_valid"],
                },
                "majority": majority_values,
                "accuracy": {
                    "event_type": accuracy([record["event_type_ok"] for record in item_records]),
                    "vessel": accuracy([record["vessel_ok"] for record in item_records]),
                    "chokepoint": accuracy([record["chokepoint_ok"] for record in item_records]),
                    "chokepoint_alias": accuracy([record["chokepoint_alias_ok"] for record in item_records]),
                    "actor": accuracy([record["actor_ok"] for record in item_records]),
                    "date": accuracy([record["date_ok"] for record in item_records]),
                },
                "date_status": dict(Counter(record["date_status"] for record in item_records)),
                "confidence": {
                    "n": len(confidences),
                    "mean": round(statistics.fmean(confidences), 4) if confidences else None,
                },
                "input_kind": sorted({record["input_kind"] for record in item_records}),
            }
        )

    baseline = check_baseline()

    summary = {
        "generated_at": utc_now(),
        "run_id": meta.get("run_id"),
        "n_items": len(by_item),
        "n_runs": n_runs,
        "runs_per_item": run_counts[0] if len(run_counts) == 1 else run_counts,
        "meta": meta,
        "validity": validity,
        "accuracy": {
            "all_runs": all_runs,
            "json_valid_only": json_runs,
            "schema_valid_only": schema_runs,
            "by_region": by_region,
        },
        "date_status": dict(date_status_counts),
        "correctness": {
            "core_4_correct_distribution": {str(key): correct4_counts[key] for key in sorted(correct4_counts)},
            "core_plus_date_5_correct_distribution": {str(key): correct5_counts[key] for key in sorted(correct5_counts)},
            "all_five_correct_runs": correct5_counts.get(5, 0),
        },
        "date_behavior": {
            "parsed_runs": len(parsed_scored),
            "literal_null": len(date_literal_null),
            "null_like_string": len(date_null_like),
            "concrete_date": len(date_concrete),
            "strict_yyyy_mm_dd": len(date_strict),
            "concrete_not_strict": len(date_non_strict),
        },
        "consistency": consistency,
        "latency": latency,
        "status_counts": dict(status_counts.most_common()),
        "scores": {
            "severity": describe(severity_values),
            "confidence": describe(confidence_values),
            "confidence_by_correct_core_fields": confidence_by_correct,
            "spearman_confidence_vs_core_correct": rho4,
            "spearman_confidence_vs_core_plus_date": rho5,
        },
        "advisory": {
            "violations": len(advisory_violations),
            "examples": advisory_examples,
        },
        "per_item": per_item,
        "worst_failures": [
            {
                "item_id": record["item_id"],
                "run_index": record["run_index"],
                "gold": {
                    "event_type": norm_enum(gold_by_id[record["item_id"]].get("subtype")),
                    "vessels": sorted(gold_vessels(gold_by_id[record["item_id"]])),
                    "chokepoint": norm_enum(gold_by_id[record["item_id"]].get("chokepoint_id")),
                    "actor_type": norm_enum(gold_by_id[record["item_id"]].get("actor_class")),
                    "date": str(gold_by_id[record["item_id"]].get("date")),
                },
                "wrong_fields": [
                    field_names[field]
                    for field in CORE_FIELDS
                    if not record[f"{field}_ok"]
                ]
                + (["date"] if record["date_status"] in {"wrong", "invalid"} else []),
                "parsed": record["parsed"],
                "schema_valid": record["schema_valid"],
                "schema_errors": record["schema_errors"],
                "confidence": record["confidence"],
                "metrics": record["metrics"],
                "input_kind": record["input_kind"],
                "raw": next(
                    (
                        raw_record.get("raw")
                        for raw_record in records
                        if str(raw_record.get("item_id")) == record["item_id"]
                        and int(raw_record.get("run_index", -1)) == record["run_index"]
                    ),
                    None,
                ),
            }
            for record in worst_unique
        ],
        "baseline": baseline,
        "failures": {
            "run_errors": [
                {
                    "item_id": record["item_id"],
                    "run_index": record["run_index"],
                    "error": record["error"],
                }
                for record in scored
                if record["error"]
            ],
            "parse_failures": [
                {
                    "item_id": record["item_id"],
                    "run_index": record["run_index"],
                    "schema_errors": record["schema_errors"],
                }
                for record in scored
                if not record["json_valid"]
            ],
            "schema_failures": [
                {
                    "item_id": record["item_id"],
                    "run_index": record["run_index"],
                    "schema_errors": record["schema_errors"],
                }
                for record in scored
                if record["json_valid"] and not record["schema_valid"]
            ],
        },
    }
    return summary


def check_baseline() -> dict[str, Any]:
    key_names = ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY")
    present = [name for name in key_names if os.environ.get(name)]
    candidates = [
        REPO_DIR / "tremor_mvp.py",
        REPO_DIR / "src" / "tremor_mvp.py",
        REPO_DIR / "scripts" / "tremor_mvp.py",
        REPO_DIR / "experiments" / "tremor_mvp.py",
    ]
    found = next((str(path.relative_to(REPO_DIR)) for path in candidates if path.exists()), None)
    if not present and not found:
        reason = (
            "Not run: no ANTHROPIC_API_KEY/CLAUDE_API_KEY in the environment, and no "
            "tremor_mvp.py at the repository root, src/, scripts/, or experiments/. "
            "No cloud extraction path exists in this revision, so there is no baseline to reuse."
        )
    elif not present:
        reason = "Not run: no Anthropic/Claude API key in the environment."
    elif not found:
        reason = (
            "Not run: an API key is present, but the referenced tremor_mvp.py extraction "
            "path does not exist in this repository."
        )
    else:
        reason = (
            "Not run: both a key and tremor_mvp.py were found, but this isolated probe "
            "does not execute an unverified cloud path; run the baseline separately."
        )
    return {
        "available": False,
        "api_key_present": bool(present),
        "api_key_names": present,
        "tremor_mvp_path": found,
        "reason": reason,
    }


def build_markdown(summary: dict[str, Any]) -> str:
    meta = summary.get("meta") or {}
    host = meta.get("host") or {}
    model = meta.get("model") or {}
    validity = summary["validity"]
    acc = summary["accuracy"]
    latency = summary["latency"]
    scores = summary["scores"]
    consistency = summary["consistency"]
    baseline = summary["baseline"]

    lines: list[str] = []
    lines.append("# MNN-LLM extraction probe — measured results")
    lines.append("")
    lines.append(f"Generated: `{summary['generated_at']}`  ")
    lines.append(f"Run id: `{summary.get('run_id')}`  ")
    lines.append(f"Items: **{summary['n_items']}**; runs per item: **{summary['runs_per_item']}**; total runs: **{summary['n_runs']}**")
    lines.append("")
    lines.append("## Environment")
    lines.append("")
    lines.append(
        markdown_table(
            ["field", "value"],
            [
                ["OS", host.get("platform")],
                ["CPU", host.get("cpu")],
                ["CPU cores", f"{host.get('cpu_physical')} physical / {host.get('cpu_logical')} logical"],
                ["RAM", f"{host.get('ram_gb')} GB"],
                ["GPU", host.get("gpu") or "—"],
                ["Python", host.get("python")],
                ["MNN", meta.get("mnn_version")],
                ["Model", model.get("revision")],
                ["Backend", (meta.get("model_config") or {}).get("backend_type")],
                ["Threads", (meta.get("model_config") or {}).get("thread_num")],
                ["Sampler", (meta.get("model_config") or {}).get("sampler_type")],
                ["Load seconds", meta.get("load_seconds")],
            ],
        )
    )
    lines.append("")
    lines.append("## Validity")
    lines.append("")
    total_runs = summary["n_runs"]
    lines.append(
        markdown_table(
            ["metric", "rate", "successes", "failures"],
            [
                [
                    "JSON object parsed",
                    pct(validity["json_valid"]),
                    total_runs - validity["parse_failures"],
                    validity["parse_failures"],
                ],
                [
                    "Schema valid",
                    pct(validity["schema_valid"]),
                    total_runs - validity["schema_failures"],
                    validity["schema_failures"],
                ],
                [
                    "Relaxed schema: chokepoint aliases + ISO date normalized (secondary)",
                    pct(validity["alias_schema_valid"]),
                    total_runs - validity["alias_schema_failures"],
                    validity["alias_schema_failures"],
                ],
                [
                    "Run error free",
                    pct(validity["run_error_free"]),
                    total_runs - validity["run_errors"],
                    validity["run_errors"],
                ],
            ],
        )
    )
    lines.append("")
    lines.append("## Schema error breakdown")
    lines.append("")
    error_rows = [
        [error, count] for error, count in summary["validity"]["schema_error_counts"].items()
    ]
    lines.append(markdown_table(["error (value omitted)", "occurrences"], error_rows) if error_rows else "No schema errors.")
    lines.append("")
    lines.append("## Field accuracy")
    lines.append("")
    rows = []
    for field in ("event_type", "vessel", "chokepoint", "chokepoint_alias", "actor", "date", "date_1d"):
        rows.append(
            [
                FIELD_LABELS[field],
                pct(acc["all_runs"][field]),
                pct(acc["json_valid_only"][field]),
                pct(acc["schema_valid_only"][field]),
            ]
        )
    lines.append(markdown_table(["field", "all runs", "JSON-valid only", "schema-valid only"], rows))
    lines.append("")
    lines.append(
        "Core 4-field correct distribution: "
        + ", ".join(f"`{key}/4`={value}" for key, value in summary["correctness"]["core_4_correct_distribution"].items())
    )
    lines.append("")
    lines.append(
        "Core + date 5-field correct distribution: "
        + ", ".join(f"`{key}/5`={value}" for key, value in summary["correctness"]["core_plus_date_5_correct_distribution"].items())
    )
    lines.append("")
    lines.append("Date status counts: " + ", ".join(f"`{key}`={value}" for key, value in sorted(summary["date_status"].items())))
    lines.append("")
    lines.append("## Date discipline")
    lines.append("")
    date_behavior = summary["date_behavior"]
    lines.append(
        markdown_table(
            ["metric", "runs"],
            [
                ["parsed runs", date_behavior["parsed_runs"]],
                ["literal null", date_behavior["literal_null"]],
                ["null-like string (e.g. \"unknown\")", date_behavior["null_like_string"]],
                ["concrete date", date_behavior["concrete_date"]],
                ["concrete date in strict YYYY-MM-DD", date_behavior["strict_yyyy_mm_dd"]],
                ["concrete date not in YYYY-MM-DD", date_behavior["concrete_not_strict"]],
            ],
        )
    )
    lines.append("")
    lines.append("## Consistency across runs")
    lines.append("")
    lines.append(
        markdown_table(
            ["field", "stable items", "eligible items", "rate"],
            [
                [field, value["stable_items"], value["eligible_items"], pct(value["rate"])]
                for field, value in consistency.items()
            ],
        )
    )
    lines.append("")
    lines.append("## Latency and memory (per run)")
    lines.append("")
    rows = []
    for key, label in (
        ("wall_ms", "wall ms"),
        ("ttft_ms", "prefill/TTFT ms"),
        ("decode_ms", "decode ms"),
        ("tokens_per_second", "generated tokens/s"),
        ("peak_wset_mb", "peak working set MB"),
        ("prompt_tokens", "prompt tokens"),
        ("generated_tokens", "generated tokens"),
    ):
        stat = latency[key]
        rows.append(
            [
                label,
                stat["n"],
                stat["median"],
                stat["p10"],
                stat["p90"],
                stat["mean"],
            ]
        )
    lines.append(markdown_table(["metric", "n", "median", "p10", "p90", "mean"], rows))
    lines.append("")
    lines.append(
        "Generation status: "
        + ", ".join(f"`{status}`={count}" for status, count in summary["status_counts"].items())
    )
    lines.append("")
    lines.append("## Severity and confidence (unvalidated; no gold labels)")
    lines.append("")
    lines.append(
        markdown_table(
            ["field", "n", "mean", "median", "min", "max", "sd"],
            [
                [
                    name,
                    stat["n"],
                    stat["mean"],
                    stat["median"],
                    stat["min"],
                    stat["max"],
                    stat["sd"],
                ]
                for name, stat in (("severity", scores["severity"]), ("confidence", scores["confidence"]))
            ],
        )
    )
    lines.append("")
    lines.append(
        f"Spearman(confidence, core fields correct) = {scores['spearman_confidence_vs_core_correct']}; "
        f"Spearman(confidence, core + exact date) = {scores['spearman_confidence_vs_core_plus_date']}."
    )
    lines.append("")
    lines.append("Mean confidence by number of correct core fields:")
    lines.append("")
    lines.append(
        markdown_table(
            ["core fields correct", "n", "mean confidence", "median confidence"],
            [
                [key, value["n"], value["mean"], value["median"]]
                for key, value in scores["confidence_by_correct_core_fields"].items()
            ],
        )
    )
    lines.append("")
    lines.append("## Per-item results")
    lines.append("")
    rows = []
    for item in summary["per_item"]:
        if not item.get("runs"):
            rows.append([item["item_id"], "—", "—", "—", "—", "—", "—"])
            continue
        gold = item["gold"]
        rows.append(
            [
                item["item_id"],
                gold["event_type"],
                fmt_value(item["majority"]["event_type"]["value"]),
                fmt_value(item["majority"]["vessel"]["value"]),
                fmt_value(item["majority"]["chokepoint"]["value"]),
                fmt_value(item["majority"]["actor"]["value"]),
                item["run1"]["correct_4"],
            ]
        )
    lines.append(
        markdown_table(
            ["item", "gold type", "pred type (mode)", "pred vessel (mode)", "pred chokepoint (mode)", "pred actor (mode)", "run1 core/4"],
            rows,
        )
    )
    lines.append("")
    lines.append("## Advisory-language screen")
    lines.append("")
    lines.append(f"Runs with at least one flagged word: **{summary['advisory']['violations']}**")
    if summary["advisory"]["examples"]:
        lines.append("")
        for example in summary["advisory"]["examples"]:
            lines.append(
                f"- `{example['item_id']}` run {example['run_index']}: "
                f"{example['hits']} in “{example['summary']}”"
            )
    lines.append("")
    lines.append("## Cloud baseline")
    lines.append("")
    lines.append(baseline["reason"])
    lines.append("")
    lines.append("## Worst failures")
    lines.append("")
    for failure in summary["worst_failures"]:
        lines.append(
            f"### `{failure['item_id']}` run {failure['run_index']} "
            f"(wrong: {', '.join(failure['wrong_fields']) or 'none'}; "
            f"schema_valid={failure['schema_valid']}; confidence={failure['confidence']})"
        )
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(failure["parsed"], indent=2, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        lines.append("Raw response:")
        lines.append("")
        lines.append("```text")
        lines.append(str(failure.get("raw") or ""))
        lines.append("```")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=RUNS_PATH)
    parser.add_argument("--summary", type=Path, default=SUMMARY_PATH)
    parser.add_argument("--markdown", type=Path, default=RESULTS_DIR / "summary.md")
    args = parser.parse_args()

    if not args.runs.exists():
        raise SystemExit(f"no run file: {args.runs}; run run_probe.py first")
    records: list[dict[str, Any]] = []
    for line in args.runs.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    if not records:
        raise SystemExit(f"no records in {args.runs}")
    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    gold_rows = load_curation()
    gold_ids = {str(row["id"]) for row in gold_rows}
    unknown = sorted({str(record.get("item_id")) for record in records} - gold_ids)
    if unknown:
        raise SystemExit(f"run file contains items absent from the curation file: {unknown}")

    summary = build_summary(records, gold_rows, meta)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    markdown = build_markdown(summary)
    args.markdown.write_text(markdown, encoding="utf-8", newline="\n")

    validity = summary["validity"]
    acc = summary["accuracy"]["all_runs"]
    latency = summary["latency"]
    print(f"items={summary['n_items']} runs={summary['n_runs']} json={pct(validity['json_valid'])} schema={pct(validity['schema_valid'])}")
    print(
        "accuracy(all runs): "
        + " ".join(f"{field}={pct(acc[field])}" for field in ("event_type", "vessel", "chokepoint", "actor", "date"))
    )
    print(
        "latency median: "
        f"wall={latency['wall_ms']['median']}ms "
        f"ttft={latency['ttft_ms']['median']}ms "
        f"tok/s={latency['tokens_per_second']['median']} "
        f"peak={latency['peak_wset_mb']['median']}MB"
    )
    print(f"wrote {args.summary}")
    print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
