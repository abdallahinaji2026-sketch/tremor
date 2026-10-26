"""Shared definitions for the MNN-LLM extraction probe.

This module deliberately imports nothing from the Tremor package. The probe is
isolated under experiments/ and reads the curated seed file read-only.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

import yaml

PROBE_DIR = Path(__file__).resolve().parent
REPO_DIR = PROBE_DIR.parents[1]

CURATION_PATH = (
    REPO_DIR / "ledger_seed" / "curation_vessel_attack_vessel_seizure.yaml"
)
ITEMS_PATH = PROBE_DIR / "inputs" / "items.jsonl"
ARTICLES_DIR = PROBE_DIR / "inputs" / "articles"
MODEL_DIR = PROBE_DIR / "models" / "Qwen2.5-0.5B-Instruct-MNN"
MODEL_CONFIG_PATH = MODEL_DIR / "config.json"
MANIFEST_PATH = PROBE_DIR / "model_manifest.json"
RESULTS_DIR = PROBE_DIR / "results"
RUNS_PATH = RESULTS_DIR / "runs.jsonl"
META_PATH = RESULTS_DIR / "meta.json"
SUMMARY_PATH = RESULTS_DIR / "summary.json"

EVENT_TYPES = (
    "vessel_attack",
    "vessel_seizure",
    "blockage_accident",
    "closure_threat_official",
    "military_strike_near_route",
    "carrier_route_suspension",
    "unknown",
)

CHOKEPOINTS = ("hormuz", "bab_el_mandeb", "suez", "unknown")

ACTOR_TYPES = ("state_actor", "non_state_actor_militia", "unknown")

REQUIRED_FIELDS = (
    "event_type",
    "vessel_name",
    "chokepoint",
    "actor_type",
    "date_mentioned",
    "severity",
    "confidence",
    "one_line_summary",
)

TEXT_FIELDS = ("vessel_name", "date_mentioned", "one_line_summary")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# A conservative word-boundary check for language the repository forbids in
# generated prose. It is a screening aid, not a compliance classifier.
ADVISORY_RE = re.compile(
    r"\b("
    r"buy|sell|hold|recommend|recommendation|should|invest|investment|"
    r"position|target\s+price|price\s+target|forecast|bullish|bearish|"
    r"long|short"
    r")\b",
    re.IGNORECASE,
)

PROMPT_TEMPLATE = """\
Extract one maritime event from the headline.
Return ONLY one JSON object with exactly these keys:
event_type, vessel_name, chokepoint, actor_type, date_mentioned, severity,
confidence, one_line_summary.

event_type must be one of: vessel_attack, vessel_seizure, blockage_accident,
closure_threat_official, military_strike_near_route, carrier_route_suspension,
unknown.
chokepoint must be one of: hormuz, bab_el_mandeb, suez, unknown.
  hormuz = Strait of Hormuz, Gulf of Oman, and approaches.
  bab_el_mandeb = Bab el-Mandeb and the southern Red Sea.
  suez = Suez Canal and approaches.
actor_type must be one of: state_actor, non_state_actor_militia, unknown.
vessel_name is a string or null.
date_mentioned is YYYY-MM-DD or null.
severity and confidence are numbers from 0 to 1.
one_line_summary is one factual sentence with no advice.

Examples (illustrative only; do not copy their values):
Headline: "Iranian forces seized the tanker Starlight in the Strait of Hormuz"
{"event_type":"vessel_seizure","vessel_name":"Starlight","chokepoint":"hormuz","actor_type":"state_actor","date_mentioned":null,"severity":0.6,"confidence":0.8,"one_line_summary":"Iranian forces seized the tanker Starlight in the Strait of Hormuz."}
Headline: "Houthi fighters attacked the bulk carrier Oceanic in the Bab el-Mandeb"
{"event_type":"vessel_attack","vessel_name":"Oceanic","chokepoint":"bab_el_mandeb","actor_type":"non_state_actor_militia","date_mentioned":null,"severity":0.6,"confidence":0.8,"one_line_summary":"Houthi fighters attacked the bulk carrier Oceanic in the Bab el-Mandeb."}

Use only facts stated in the headline. Do not guess a vessel, date, actor, or
place. Output only the JSON object, starting with { and ending with }. Do not
write "Here is" or any prose or markdown.

Headline: "{title}"
"""


def load_curation() -> list[dict[str, Any]]:
    """Read the curated seed rows. Read-only; the probe never writes this file."""
    payload = yaml.safe_load(CURATION_PATH.read_text(encoding="utf-8"))
    rows = payload["rows"]
    if not isinstance(rows, list):
        raise ValueError(f"{CURATION_PATH} does not contain a rows list")
    return rows


def load_items() -> list[dict[str, Any]]:
    if not ITEMS_PATH.exists():
        raise FileNotFoundError(
            f"{ITEMS_PATH} is missing; run `python experiments/mnn_probe/build_inputs.py`"
        )
    items: list[dict[str, Any]] = []
    for line in ITEMS_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(json.loads(line))
    return items


def item_text(item: dict[str, Any]) -> tuple[str, str]:
    """Return (text, source_kind) for one input item.

    If a human pasted an article into inputs/articles/<id>.txt, that file wins.
    Otherwise the stored headline is used, exactly as the curated row stores it.
    """
    article_path = item.get("article_path")
    if article_path:
        path = PROBE_DIR / article_path
        if path.exists():
            text = path.read_text(encoding="utf-8").strip()
            if text:
                return text, "article"
    return str(item["title"]).strip(), "headline"


def build_prompt(title: str) -> str:
    # The published model config has a user-only chat template, so the whole
    # instruction block is sent as one user turn. Literal JSON braces in the
    # template mean str.format is unsuitable; replace the single placeholder.
    return PROMPT_TEMPLATE.replace("{title}", title)


def _balanced_json_objects(text: str) -> list[str]:
    """Return balanced {...} substrings, respecting strings and escapes.

    A small model often emits prose and more than one JSON block. Taking the
    first '{' through the last '}' would splice two blocks into invalid JSON,
    so scan for balanced objects and try each one in order.
    """
    objects: list[str] = []
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return objects
        depth = 0
        in_string = False
        escape = False
        end = -1
        for position in range(start, len(text)):
            char = text[position]
            if in_string:
                if escape:
                    escape = False
                elif char == "\\":
                    escape = True
                elif char == '"':
                    in_string = False
            else:
                if char == '"':
                    in_string = True
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        end = position
                        break
        if end < 0:
            return objects
        objects.append(text[start : end + 1])
        index = end + 1


def parse_model_json(raw: Any) -> tuple[dict[str, Any] | None, str, str | None]:
    """Tolerantly extract one JSON object from a model response.

    Counts a response as a parse failure unless a JSON object can be recovered.
    Accepted tolerance: leading/trailing prose, markdown fences, trailing
    commas, and multiple objects (the first parseable object wins). Anything
    else is a failure.
    """
    if not isinstance(raw, str):
        return None, "not_text", "model response was not text"
    text = raw.strip().lstrip("\ufeff")
    method = "raw"
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
        method = "fenced"
    candidates = _balanced_json_objects(text)
    if not candidates:
        return None, method, "no JSON object found"
    first_error: str | None = None
    for position, candidate in enumerate(candidates, start=1):
        for repair, suffix in ((False, ""), (True, "+trailing_comma")):
            attempt = re.sub(r",\s*([}\]])", r"\1", candidate) if repair else candidate
            try:
                obj = json.loads(attempt)
            except json.JSONDecodeError as exc:
                if first_error is None:
                    first_error = f"JSONDecodeError: {exc.msg} at char {exc.pos}"
                continue
            if not isinstance(obj, dict):
                continue
            suffix_method = f"{method}+object" if method != "raw" else "object"
            if position > 1:
                suffix_method += f"_{position}"
            return obj, suffix_method + suffix, None
    return None, method, first_error or "no JSON object found"


def validate_record(obj: dict[str, Any]) -> list[str]:
    """Return schema errors. An empty list means the record is usable."""
    errors: list[str] = []
    for field in REQUIRED_FIELDS:
        if field not in obj:
            errors.append(f"missing:{field}")

    for field in TEXT_FIELDS:
        if field in obj and obj[field] is not None and not isinstance(obj[field], str):
            errors.append(f"not_string:{field}")

    for field, allowed in (
        ("event_type", EVENT_TYPES),
        ("chokepoint", CHOKEPOINTS),
        ("actor_type", ACTOR_TYPES),
    ):
        value = obj.get(field)
        if value is None:
            errors.append(f"null:{field}")
        elif isinstance(value, str):
            normalized = norm_enum(value)
            if normalized not in allowed:
                errors.append(f"out_of_enum:{field}={value!r}")
        else:
            errors.append(f"not_string:{field}")

    for field in ("severity", "confidence"):
        value = obj.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"not_number:{field}")
        elif not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0:
            errors.append(f"out_of_range:{field}={value!r}")

    date_value = obj.get("date_mentioned")
    if date_value is not None:
        if not isinstance(date_value, str):
            errors.append("not_string:date_mentioned")
        elif parse_date(date_value) == "INVALID":
            errors.append(f"bad_date:date_mentioned={date_value!r}")

    summary = obj.get("one_line_summary")
    if summary is None:
        errors.append("null:one_line_summary")
    elif isinstance(summary, str):
        if not summary.strip():
            errors.append("empty:one_line_summary")
        elif "\n" in summary.strip():
            errors.append("multiline:one_line_summary")

    return errors


def norm_text(value: Any) -> str:
    text = str(value).strip().lower()
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def norm_enum(value: Any) -> str:
    return norm_text(value).replace(" ", "_")


def norm_vessel_set(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, (list, tuple, set)):
        raw_parts = [str(part) for part in value]
    else:
        raw_parts = re.split(r"\s*(?:,|;|/|\band\b)\s*", str(value))
    vessels: set[str] = set()
    for part in raw_parts:
        text = norm_text(part)
        text = re.sub(r"^(the|mv|mt|my)\s+", "", text).strip()
        if text and text not in {"unknown", "none", "null", "n a", "not stated"}:
            vessels.add(text)
    return vessels


def parse_date(value: Any) -> date | str | None:
    """Parse an extracted date. Returns None for not-stated, 'INVALID' if bad."""
    if value is None:
        return None
    text = str(value).strip()
    lowered = text.lower()
    if lowered in {
        "",
        "null",
        "none",
        "unknown",
        "n/a",
        "na",
        "not stated",
        "not mentioned",
        "not specified",
    }:
        return None
    match = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return "INVALID"
    for fmt in (
        "%Y/%m/%d",
        "%d %B %Y",
        "%d %b %Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%m/%d/%Y",
        "%d-%m-%Y",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return "INVALID"


def gold_vessels(row: dict[str, Any]) -> set[str]:
    return norm_vessel_set(row.get("vessels") or [])


def advisory_hits(text: Any) -> list[str]:
    if not isinstance(text, str):
        return []
    return sorted({m.group(0).lower() for m in ADVISORY_RE.finditer(text)})


def as_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def quantile(values: Iterable[float], probability: float) -> float | None:
    data = sorted(float(v) for v in values)
    if not data:
        return None
    if len(data) == 1:
        return data[0]
    index = (len(data) - 1) * probability
    lower = math.floor(index)
    upper = math.ceil(index)
    if lower == upper:
        return data[lower]
    return data[lower] * (upper - index) + data[upper] * (index - lower)


def describe(values: Iterable[float]) -> dict[str, float | int | None]:
    data = [float(v) for v in values]
    if not data:
        return {
            "n": 0,
            "mean": None,
            "median": None,
            "p10": None,
            "p90": None,
            "min": None,
            "max": None,
            "sd": None,
        }
    mean = statistics.fmean(data)
    sd = statistics.pstdev(data) if len(data) > 1 else 0.0
    return {
        "n": len(data),
        "mean": round(mean, 4),
        "median": round(statistics.median(data), 4),
        "p10": round(quantile(data, 0.10) or 0.0, 4),
        "p90": round(quantile(data, 0.90) or 0.0, 4),
        "min": round(min(data), 4),
        "max": round(max(data), 4),
        "sd": round(sd, 4),
    }


def spearman(xs: list[float], ys: list[float]) -> float | None:
    """Spearman rank correlation without scipy; None when undefined."""
    if len(xs) != len(ys) or len(xs) < 3:
        return None

    def ranks(values: list[float]) -> list[float]:
        order = sorted(range(len(values)), key=lambda i: values[i])
        result = [0.0] * len(values)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
                j += 1
            rank = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                result[order[k]] = rank
            i = j + 1
        return result

    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    numerator = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    denominator = math.sqrt(
        sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)
    )
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def within_days(left: date, right: date, days: int) -> bool:
    return abs((left - right).days) <= days
