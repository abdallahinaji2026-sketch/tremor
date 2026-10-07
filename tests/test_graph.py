"""M3: the exposure graph behind GraphPort (networkx backend)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tremor.graph import GraphPort, NetworkxGraphBackend
from tremor.schemas.exposure import ExposureEdge

pytestmark = pytest.mark.usefixtures("con")

T0 = datetime(2024, 1, 1, tzinfo=UTC)
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _edge(id: str, frm: str, to: str, channel: str = "route_disruption", strength: float = 0.8) -> ExposureEdge:
    return ExposureEdge(
        id=id,
        from_ref=frm,
        to_ref=to,
        channel=channel,
        hop_count=1,
        evidence_ref=f"evidence/{id}.yaml",
        evidence_strength=strength,
        license_class="commercial_ok",
        source_ids=("edc-manual",),
        pipeline_run_id="test-run",
        valid_from=T0,
        known_at=NOW,
    )


def test_backend_satisfies_graph_port() -> None:
    assert isinstance(NetworkxGraphBackend(), GraphPort)


def test_paths_to_instrument_contiguous_and_bounded() -> None:
    backend = NetworkxGraphBackend()
    backend.add_edges(
        [
            _edge("e1", "hormuz", "tanker_rate", "freight_rate"),
            _edge("e2", "tanker_rate", "ZIM", "route_disruption"),
            _edge("e3", "hormuz", "BNO", "input_cost"),
        ]
    )
    paths = backend.paths_to_instrument(instrument_id="ZIM", from_ref="hormuz")
    assert len(paths) == 1
    path = paths[0]
    assert path.n_hops == 2
    assert [h.to_ref for h in path.hops] == ["tanker_rate", "ZIM"]
    assert all(h.evidence_ref for h in path.hops)


def test_max_hops_is_enforced() -> None:
    backend = NetworkxGraphBackend()
    backend.add_edges(
        [
            _edge("e1", "a", "b"),
            _edge("e2", "b", "c"),
            _edge("e3", "c", "d"),
            _edge("e4", "d", "ZIM"),
        ]
    )
    assert backend.paths_to_instrument(instrument_id="ZIM", from_ref="a") == ()
    assert len(backend.paths_to_instrument(instrument_id="ZIM", from_ref="a", max_hops=3)) == 0
    with pytest.raises(ValueError, match="max_hops"):
        backend.paths_to_instrument(instrument_id="ZIM", max_hops=4)


def test_evidence_is_mandatory_and_self_loop_refused() -> None:
    with pytest.raises(ValueError):
        ExposureEdge(
            id="bad",
            from_ref="a",
            to_ref="b",
            channel="route_disruption",
            hop_count=1,
            evidence_ref="",  # mandatory evidence must be non-empty
            evidence_strength=0.5,
            license_class="commercial_ok",
            source_ids=("edc-manual",),
            pipeline_run_id="test-run",
            valid_from=T0,
            known_at=NOW,
        )
    backend = NetworkxGraphBackend()
    with pytest.raises(ValueError, match="self-loop"):
        backend.add_edge(_edge("loop", "a", "a"))


def test_channels_for_is_deduplicated() -> None:
    backend = NetworkxGraphBackend()
    backend.add_edges(
        [
            _edge("e1", "h", "ZIM", "freight_rate"),
            _edge("e2", "b", "ZIM", "freight_rate"),
            _edge("e3", "s", "ZIM", "safe_haven"),
        ]
    )
    assert backend.channels_for("ZIM") == ("freight_rate", "safe_haven")
