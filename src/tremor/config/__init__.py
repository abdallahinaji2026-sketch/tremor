"""Configuration: the scope gate and pipeline run identity."""

from __future__ import annotations

from tremor.config.pipeline_run import PipelineRun, new_run_id, params_hash
from tremor.config.scope import (
    SCOPE_PATH,
    OutOfScope,
    Scope,
    ScopeError,
    get_scope,
    load_scope,
    require_scope,
)

__all__ = [
    "SCOPE_PATH",
    "OutOfScope",
    "PipelineRun",
    "Scope",
    "ScopeError",
    "get_scope",
    "load_scope",
    "new_run_id",
    "params_hash",
    "require_scope",
]
