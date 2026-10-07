"""Chart features GP / COMP / G / GPO: scope-gated data and formula language.

The static-site rendering lives in `tremor.site`; this package holds only the
data loading, the formula reference implementation, and their contracts.
"""

from __future__ import annotations

from tremor.charts.data import FIELDS, ChartDataError, ChartPayload, load_chart_payload
from tremor.charts.formula import EXAMPLE_FORMULAS, FormulaError, evaluate, parse, parse_all
from tremor.charts.formula_eval import FUNCTION_REFERENCE, FUNCTIONS

__all__ = [
    "EXAMPLE_FORMULAS",
    "FIELDS",
    "FUNCTIONS",
    "FUNCTION_REFERENCE",
    "ChartDataError",
    "ChartPayload",
    "FormulaError",
    "evaluate",
    "load_chart_payload",
    "parse",
    "parse_all",
]
