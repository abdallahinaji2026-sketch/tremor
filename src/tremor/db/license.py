"""License classes: inheritance, the publish gate, and the academic firewall.

Rule 3. Three rules, enforced in code and covered by CI tests:

1. Derived data inherits the MOST restrictive class of its inputs.
2. The publish step refuses anything not `commercial_ok`.
3. Firewalled academic data (Bloomberg / WRDS) is never a source for a published row.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tremor.db.connection import FirewallViolation, is_firewalled_path
from tremor.schemas.common import (
    PUBLISHABLE,
    RESTRICTIVENESS,
    LicenseClass,
    is_publishable,
    most_restrictive,
)

#: Database file names that hold firewalled academic data.
ACADEMIC_DUCKDB_FILES: frozenset[str] = frozenset({"academic.duckdb"})

#: Path fragments that indicate academic data.
ACADEMIC_PATH_MARKERS: tuple[str, ...] = ("FIREWALL", "academic", "wrds", "bloomberg")


class LicenseViolation(RuntimeError):
    """Raised when a license class rule is broken."""


class PublishRefused(LicenseViolation):
    """Raised when a non-commercial_ok artifact reaches the publish step."""


@dataclass(frozen=True, slots=True)
class LicenseAudit:
    """Result of a license check, kept for the run log."""

    label: str
    license_class: LicenseClass
    inputs: tuple[LicenseClass, ...]
    publishable: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "license_class": self.license_class.value,
            "inputs": [c.value for c in self.inputs],
            "publishable": self.publishable,
        }


@dataclass(frozen=True, slots=True)
class LicenseTracker:
    """Accumulates license classes so a derived row can inherit correctly.

    Usage: attach a source, add a derivation, then resolve. The tracker refuses to
    resolve to a class more permissive than anything it has seen.
    """

    label: str
    _inputs: list[LicenseClass] = field(default_factory=list)

    def add_input(self, license_class: LicenseClass | str) -> LicenseTracker:
        self._inputs.append(LicenseClass(license_class))
        return self

    def add_inputs(self, classes: Iterable[LicenseClass | str]) -> LicenseTracker:
        for c in classes:
            self.add_input(c)
        return self

    def resolve(self) -> LicenseAudit:
        inherited = most_restrictive(self._inputs)
        return LicenseAudit(
            label=self.label,
            license_class=inherited,
            inputs=tuple(self._inputs),
            publishable=is_publishable(inherited),
        )


def derive_license(
    label: str,
    inputs: Iterable[LicenseClass | str],
) -> LicenseAudit:
    """Derive a license class from inputs: the most restrictive one wins."""
    resolved = [LicenseClass(c) for c in inputs]
    if not resolved:
        raise LicenseViolation(f"{label}: cannot derive a license class with no inputs")
    inherited = most_restrictive(resolved)
    return LicenseAudit(
        label=label,
        license_class=inherited,
        inputs=tuple(resolved),
        publishable=is_publishable(inherited),
    )


def assert_publishable(items: Iterable[Mapping[str, Any]], *, label: str = "artifact") -> None:
    """The publish step. Refuses anything not commercial_ok. No exceptions, no override."""
    refused: list[tuple[str, str]] = []
    for item in items:
        raw = item.get("license_class")
        if raw is None:
            refused.append((str(item.get("id", "<no id>")), "missing license_class"))
            continue
        try:
            cls = LicenseClass(raw)
        except ValueError:
            # An unrecognised class is not a licence we hold: refuse it outright.
            refused.append((str(item.get("id", "<no id>")), f"unknown({raw})"))
            continue
        if not is_publishable(cls):
            refused.append((str(item.get("id", "<no id>")), cls.value))
    if refused:
        detail = ", ".join(f"{ident}={value}" for ident, value in refused)
        raise PublishRefused(
            f"publishing refused: {len(refused)} {label} item(s) are not commercial_ok -> {detail}"
        )


def assert_no_academic_source(source_ids: Iterable[str], source_paths: Iterable[Path | str]) -> None:
    """No published row may reference firewalled academic data."""
    for path in source_paths:
        if is_firewalled_path(path) or _looks_academic(path):
            raise FirewallViolation(f"academic source referenced in published data: {path}")
    for sid in source_ids:
        if _looks_academic(sid):
            raise FirewallViolation(f"academic source id referenced in published data: {sid}")


def _looks_academic(value: Path | str) -> bool:
    text = str(value).lower()
    return any(marker in text for marker in ACADEMIC_PATH_MARKERS)


def restrictiveness(license_class: LicenseClass | str) -> int:
    return RESTRICTIVENESS[LicenseClass(license_class)]


__all__ = [
    "ACADEMIC_DUCKDB_FILES",
    "ACADEMIC_PATH_MARKERS",
    "PUBLISHABLE",
    "LicenseAudit",
    "LicenseTracker",
    "LicenseViolation",
    "PublishRefused",
    "assert_no_academic_source",
    "assert_publishable",
    "derive_license",
    "restrictiveness",
]
