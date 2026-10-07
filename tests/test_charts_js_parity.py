"""Cross-runtime parity: the JavaScript formula port must agree with Python.

`node` drives `src/tremor/site/assets/tremor_math.js` over fixture data and
the results are compared (1e-9) against the Python reference implementation.
Skipped when node is unavailable so CI without node still runs.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tremor.charts.formula import FormulaError, evaluate, parse

MATH_JS = Path(__file__).resolve().parents[1] / "src" / "tremor" / "site" / "assets" / "tremor_math.js"

FIELD_KEYS = ["open", "high", "low", "close", "volume"]


def _fixture_fields() -> dict[str, list[float | None]]:
    n = 120
    close = [50.0 + 4 * (i % 7) + 0.5 * (i % 3) for i in range(n)]
    # introduce realistic holes (missing sessions) at scattered indices
    for i in (3, 49, 50, 77, 101):
        close[i] = None

    def shift(values: list[float | None], delta: float) -> list[float | None]:
        return [None if v is None else round(v + delta, 4) for v in values]

    volume = [100000.0 + 7000 * (i % 11) if close[i] is not None else None for i in range(n)]
    return {"close": close, "open": shift(close, -0.8), "high": shift(close, 1.7), "low": shift(close, -1.4), "volume": volume}


def _formulas() -> list[str]:
    return [
        "close",
        "VOLUME",
        "open + close * 2",
        "(close - open) / close * 100",
        "SMA(close, 5)",
        "SMA(close, 20)",
        "EMA(close, 10)",
        "RSI(close, 14)",
        "STDDEV(close, 10)",
        "BB_UPPER(close, 10, 2) - BB_LOWER(close, 10, 2)",
        "ABS(close - open)",
        "LOG(close)",
        "SQRT(close)",
        "MIN(open, close)",
        "MAX(high, low)",
        "2 ^ 3 ^ 2 + 0 * close",
        "-close / 2 + 3",
        "volume / close",
        "SMA(EMA(close, 5), 10)",
        "STDDEV(close, 20) / SMA(close, 20) * 100",
        "BB_UPPER(close, 5, 1.5)",
    ]


def _invalid_formulas() -> list[str]:
    return list(FIELD_KEYS) + ["FOO_BAR", "SMA(close)", "SMA(close, 0)", "SMA(adjclose, 5)", "close +", ""]


pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def test_math_js_evaluation_parity() -> None:
    fields = _fixture_fields()
    expected = [evaluate(parse(f), fields) for f in _formulas()]
    got = _run_node({"mode": "evaluate", "fields": fields, "formulas": _formulas()})
    assert len(got) == len(expected)
    for src, exp, act in zip(_formulas(), expected, got):
        _assert_close(exp, act, src)


def test_math_js_parse_error_parity() -> None:
    fields = _fixture_fields()
    results: dict[str, str] = {}
    for src in _invalid_formulas():
        try:
            parse(src)
            results[src] = "ok"
        except FormulaError:
            results[src] = "error"
    got = _run_node({"mode": "parse", "fields": fields, "formulas": _invalid_formulas()})
    assert got == results, "parse behavior diverged between Python and JS"


def _run_node(payload: dict) -> object:
    harness = Path(__file__).parent / "_parity_harness.js"
    proc = subprocess.run(
        [shutil.which("node") or "node", str(harness), str(MATH_JS)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"node failed: {proc.stderr[-2000:]}"
    return json.loads(proc.stdout)


def _assert_close(expected: list, actual: list, label: str) -> None:
    assert len(expected) == len(actual), label
    for i, (e, a) in enumerate(zip(expected, actual)):
        if e is None:
            assert a is None, f"{label}[{i}]: expected None, got {a}"
        else:
            assert a is not None, f"{label}[{i}]: expected {e}, got None"
            assert abs(e - a) <= 1e-9 * max(1.0, abs(e)), f"{label}[{i}]: {e} != {a}"


def _parity_harness_source() -> str:
    return """// Parity harness: reads {mode, fields, formulas} on stdin, writes JSON on stdout.
const fs = require('fs');
const TM = require(process.argv[2]);
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};
if (payload.mode === 'evaluate') {
  out.results = payload.formulas.map(src => TM.evalSource(src, payload.fields));
} else if (payload.mode === 'parse') {
  out.results = {};
  for (const src of payload.formulas) {
    try { TM.parse(src); out.results[src] = 'ok'; }
    catch (e) { out.results[src] = e.name === 'FormulaError' ? 'error' : 'unexpected:' + e.name; }
  }
}
process.stdout.write(JSON.stringify(out.results));
"""


def test_harness_file_is_current() -> None:
    """Keep the checked-in harness in sync with what this test runs."""
    harness = Path(__file__).parent / "_parity_harness.js"
    assert harness.read_text(encoding="utf-8").rstrip("\n") == _parity_harness_source().rstrip("\n")