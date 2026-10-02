"""Pipeline run identity. Every row carries a pipeline_run_id, so runs are traceable."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from tremor.schemas.common import LicenseClass


def new_run_id(step: str) -> str:
    """Sortable-ish, human-readable run id."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{step}-{stamp}-{uuid.uuid4().hex[:6]}"


@dataclass(frozen=True, slots=True)
class PipelineRun:
    """A single idempotent pipeline execution."""

    id: str
    step: str
    started_at: datetime
    params: dict[str, Any] = field(default_factory=dict)
    status: str = "running"
    license_class: LicenseClass = LicenseClass.RESEARCH_ONLY
    source_ids: tuple[str, ...] = ()

    def as_row(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        return {
            "id": self.id,
            "step": self.step,
            "started_at": self.started_at,
            "finished_at": None if self.status == "running" else now,
            "status": self.status,
            "params_json": json.dumps(self.params, default=str, sort_keys=True),
            "pipeline_run_id": self.id,
            "license_class": self.license_class.value,
            "valid_from": self.started_at,
            "valid_to": datetime(9999, 12, 31, tzinfo=UTC),
            "known_at": self.started_at,
            "source_ids": list(self.source_ids) or [self.id],
        }


def params_hash(params: dict[str, Any]) -> str:
    """Stable hash of scoring params, pinned into score_run for reproducibility."""
    blob = json.dumps(params, default=str, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


__all__ = ["PipelineRun", "new_run_id", "params_hash"]
