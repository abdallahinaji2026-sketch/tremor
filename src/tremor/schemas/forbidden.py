"""Non-advisory by construction: the field denylist.

Rule 6: output schemas have NO fields for action, target price, position size, or
expected direction. `tests/test_schema_forbidden_fields.py` fails CI if any schema in
`tremor.schemas` declares a field whose name matches this list.

If you ever need a field here, stop: that is a product decision, not a schema change.
"""

from __future__ import annotations

# Exact forbidden field names (case-insensitive, underscores/spaces normalised).
FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {
        "action",
        "actions",
        "advice",
        "recommendation",
        "recommendations",
        "recommend",
        "rec",
        "signal",
        "call",
        "target_price",
        "target",
        "price_target",
        "position_size",
        "sizing",
        "allocation",
        "weight",
        "expected_direction",
        "expected_return",
        "expected_move",
        "expected_direction_pct",
        "forecast_direction",
        "predicted_direction",
        "buy",
        "sell",
        "hold",
        "long",
        "short",
        "entry_price",
        "stop_loss",
        "take_profit",
        "trade",
        "portfolio",
        "holdings",
        "user_id",
        "user_state",
    }
)

# Substrings that make a field name advisory even if not an exact match.
FORBIDDEN_SUBSTRINGS: tuple[str, ...] = (
    "recommend",
    "advice",
    "target_price",
    "position_size",
    "expected_direction",
    "predicted_direction",
    "should_buy",
    "should_sell",
)

# Table columns that would violate the same principle at the storage layer.
FORBIDDEN_COLUMNS: frozenset[str] = frozenset(
    {
        "action",
        "recommendation",
        "target_price",
        "position_size",
        "expected_direction",
        "direction_forecast",
        "user_id",
    }
)


def normalise(name: str) -> str:
    """Normalise a field name for denylist comparison."""
    return name.strip().lower().replace(" ", "_").replace("-", "_")


def is_forbidden_field(name: str) -> bool:
    """True if a Pydantic field name is advisory or user-state bearing."""
    key = normalise(name)
    if key in FORBIDDEN_FIELDS:
        return True
    return any(sub in key for sub in FORBIDDEN_SUBSTRINGS)


def is_forbidden_column(name: str) -> bool:
    """True if a SQL column name violates the non-advisory rule."""
    return normalise(name) in FORBIDDEN_COLUMNS
