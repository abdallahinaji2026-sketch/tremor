"""scope.yaml loader and the gate every pipeline step passes through.

Rule 7: nothing runs unless `config/scope.yaml` allows it. The gate is a closed
allowlist — an unlisted value is a refusal, not a warning.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

from tremor.schemas.common import ActorClass, EventType, LicenseClass

REPO_ROOT = Path(__file__).resolve().parents[3]
SCOPE_PATH = REPO_ROOT / "config" / "scope.yaml"

ScopeRefusal = Literal[
    "event_type_not_allowed",
    "subtype_not_allowed",
    "chokepoint_not_allowed",
    "actor_class_not_allowed",
    "instrument_not_allowed",
    "fred_series_not_allowed",
    "benchmark_not_allowed",
    "license_class_not_allowed",
    "campaign_not_allowed",
    "firewalled_reference",
]


class ScopeError(Exception):
    """Malformed scope.yaml."""


class OutOfScope(RuntimeError):
    """The pipeline refuses to proceed. Carries the reason for the run log."""

    def __init__(self, reason: ScopeRefusal, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True, slots=True)
class ChokepointSpec:
    id: str
    name: str
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class InstrumentSpec:
    ticker: str
    name: str
    asset_class: str
    license_class: LicenseClass
    verify_listing: bool = True


@dataclass(frozen=True, slots=True)
class FredSpec:
    series_id: str
    name: str
    role: str


@dataclass(frozen=True, slots=True)
class Scope:
    """The immutable allowlist for the whole product."""

    version: str
    slice_name: str
    event_types: frozenset[EventType]
    event_subtypes: frozenset[str]
    chokepoints: dict[str, ChokepointSpec]
    actor_classes: frozenset[ActorClass]
    campaigns: frozenset[str]
    instruments: dict[str, InstrumentSpec]
    fred_series: dict[str, FredSpec]
    benchmark: str
    license_classes: frozenset[LicenseClass]
    publishable_classes: frozenset[LicenseClass]
    firewall_directories: tuple[str, ...]
    firewall_duckdb_files: tuple[str, ...]
    license_inheritance: str
    refusals: dict[str, bool]
    raw: dict[str, Any]

    # -- the gate ------------------------------------------------------------------------

    def check_event_type(self, value: str) -> EventType:
        try:
            et = EventType(value)
        except ValueError as exc:
            raise OutOfScope("event_type_not_allowed", value) from exc
        if et not in self.event_types:
            raise OutOfScope("event_type_not_allowed", value)
        return et

    def check_subtype(self, value: str) -> str:
        if value not in self.event_subtypes:
            raise OutOfScope("subtype_not_allowed", value)
        return value

    def check_chokepoint(self, value: str) -> str:
        if value not in self.chokepoints:
            raise OutOfScope("chokepoint_not_allowed", value)
        return value

    def check_actor_class(self, value: str) -> ActorClass:
        try:
            ac = ActorClass(value)
        except ValueError as exc:
            raise OutOfScope("actor_class_not_allowed", value) from exc
        if ac not in self.actor_classes:
            raise OutOfScope("actor_class_not_allowed", value)
        return ac

    def check_instrument(self, ticker: str) -> InstrumentSpec:
        spec = self.instruments.get(ticker)
        if spec is None:
            raise OutOfScope("instrument_not_allowed", ticker)
        return spec

    def check_fred_series(self, series_id: str) -> FredSpec:
        spec = self.fred_series.get(series_id)
        if spec is None:
            raise OutOfScope("fred_series_not_allowed", series_id)
        return spec

    def check_license(self, value: str) -> LicenseClass:
        try:
            lc = LicenseClass(value)
        except ValueError as exc:
            raise OutOfScope("license_class_not_allowed", value) from exc
        if lc not in self.license_classes:
            raise OutOfScope("license_class_not_allowed", value)
        return lc

    def check_benchmark(self, ticker: str) -> str:
        if ticker != self.benchmark:
            raise OutOfScope("benchmark_not_allowed", ticker)
        return ticker

    def check_campaign(self, value: str) -> str:
        """Campaigns are an allowlist too, but an empty one disables the field."""
        if value in self.campaigns:
            return value
        raise OutOfScope("campaign_not_allowed", value)

    def is_firewalled(self, value: str) -> bool:
        text = str(value)
        return any(marker in text for marker in (*self.firewall_directories, *self.firewall_duckdb_files))

    def check_all(self, **values: str) -> None:
        """Gate a record in one call. Any failure raises OutOfScope."""
        if "event_type" in values:
            self.check_event_type(values["event_type"])
        if "subtype" in values:
            self.check_subtype(values["subtype"])
        if "chokepoint_id" in values:
            self.check_chokepoint(values["chokepoint_id"])
        if "actor_class" in values:
            self.check_actor_class(values["actor_class"])
        if "ticker" in values:
            self.check_instrument(values["ticker"])
        if "license_class" in values:
            self.check_license(values["license_class"])

    def validate(self) -> list[str]:
        """Structural self-check. Returns a list of problems; empty means valid."""
        problems: list[str] = []

        if not self.event_types:
            problems.append("scope allows no event types; the pipeline would be inert")
        if len(self.event_subtypes) == 0:
            problems.append("scope allows no event subtypes")
        if not self.chokepoints:
            problems.append("scope allows no chokepoints")
        for cp in self.chokepoints.values():
            min_lat, min_lon, max_lat, max_lon = cp.bbox
            if min_lat >= max_lat or min_lon >= max_lon:
                problems.append(f"chokepoint {cp.id}: bounding box is inverted")
        if self.benchmark not in self.instruments:
            problems.append(f"benchmark {self.benchmark} is not in the instrument universe")
        for spec in self.instruments.values():
            if spec.license_class not in self.license_classes:
                problems.append(f"instrument {spec.ticker}: unknown license class {spec.license_class}")
        if self.license_inheritance != "most_restrictive":
            problems.append("license_policy.inheritance must be 'most_restrictive'")
        if LicenseClass.COMMERCIAL_OK not in self.publishable_classes:
            problems.append("license_policy.publishable_classes must include commercial_ok")
        if not self.refusals.get("advisory_fields"):
            problems.append("refusals.advisory_fields must be true")
        if not self.refusals.get("out_of_scope_publication"):
            problems.append("refusals.out_of_scope_publication must be true")
        for key in ("portfolio_inputs", "user_state", "per_user_outputs"):
            if not self.refusals.get(key):
                problems.append(f"refusals.{key} must be true")
        return problems

    # -- summary for the CLI ----------------------------------------------------------------

    def summary(self) -> str:
        lines = [
            f"scope v{self.version} :: {self.slice_name}",
            f"  event types   : {', '.join(sorted(et.value for et in self.event_types))}",
            f"  subtypes      : {len(self.event_subtypes)}",
            f"  chokepoints   : {', '.join(sorted(self.chokepoints))}",
            f"  campaigns     : {', '.join(sorted(self.campaigns)) or '(none)'}",
            f"  instruments   : {len(self.instruments)} (benchmark: {self.benchmark})",
            f"  fred series   : {', '.join(sorted(self.fred_series)) or '(none)'}",
            f"  license classes: {', '.join(sorted(c.value for c in self.license_classes))}",
            f"  publishable   : {', '.join(sorted(c.value for c in self.publishable_classes))}",
            (
                f"  firewall      : dirs={list(self.firewall_directories)} "
                f"dbs={list(self.firewall_duckdb_files)}"
            ),
        ]
        return "\n".join(lines)


def load_scope(path: Path | str = SCOPE_PATH) -> Scope:
    """Parse and validate scope.yaml. Raises ScopeError on malformed input."""
    path = Path(path)
    if not path.exists():
        raise ScopeError(f"scope file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    try:
        slice_spec = data["slice"]
        instruments = {
            str(spec["ticker"]).upper(): InstrumentSpec(
                ticker=str(spec["ticker"]).upper(),
                name=str(spec["name"]),
                asset_class=str(spec["asset_class"]),
                license_class=LicenseClass(str(spec["license_class"])),
                verify_listing=bool(spec.get("verify_listing", True)),
            )
            for spec in data["instruments"]
        }
        fred = {
            str(spec["series_id"]): FredSpec(
                series_id=str(spec["series_id"]),
                name=str(spec["name"]),
                role=str(spec.get("role", "context")),
            )
            for spec in data.get("fred_series", [])
        }
        chokepoints = {
            str(cp["id"]): ChokepointSpec(
                id=str(cp["id"]),
                name=str(cp["name"]),
                bbox=tuple(float(v) for v in cp["bbox"]),  # type: ignore[arg-type]
            )
            for cp in data["chokepoints"]
        }
        license_policy = data["license_policy"]
        firewall = data["firewall"]
    except KeyError as exc:
        raise ScopeError(f"scope.yaml is missing required key: {exc}") from exc

    return Scope(
        version=str(data.get("version", "0")),
        slice_name=str(slice_spec["name"]),
        event_types=frozenset(EventType(v) for v in data["event_types"]),
        event_subtypes=frozenset(str(v) for v in data["event_subtypes"]),
        chokepoints=chokepoints,
        actor_classes=frozenset(ActorClass(str(v)) for v in data["actor_classes"]),
        campaigns=frozenset(str(v) for v in data.get("campaigns", [])),
        instruments=instruments,
        fred_series=fred,
        benchmark=str(data["benchmark"]).upper(),
        license_classes=frozenset(LicenseClass(str(v)) for v in data["license_classes"]),
        publishable_classes=frozenset(LicenseClass(str(v)) for v in license_policy["publishable_classes"]),
        firewall_directories=tuple(str(v) for v in firewall["directories"]),
        firewall_duckdb_files=tuple(str(v) for v in firewall["duckdb_files"]),
        license_inheritance=str(license_policy["inheritance"]),
        refusals={str(k): bool(v) for k, v in data["refusals"].items()},
        raw=data,
    )


@lru_cache(maxsize=1)
def get_scope() -> Scope:
    return load_scope()


def require_scope(values: dict[str, str], scope: Scope | None = None) -> None:
    """Convenience wrapper for gating a dict of values."""
    (scope or get_scope()).check_all(**{k: v for k, v in values.items() if v is not None})


def allowed_instruments(scope: Scope | None = None) -> Iterable[InstrumentSpec]:
    return (scope or get_scope()).instruments.values()


__all__ = [
    "SCOPE_PATH",
    "ChokepointSpec",
    "FredSpec",
    "InstrumentSpec",
    "OutOfScope",
    "Scope",
    "ScopeError",
    "allowed_instruments",
    "get_scope",
    "load_scope",
    "require_scope",
]
