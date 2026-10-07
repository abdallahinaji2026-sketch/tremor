"""GraphPort: the interface the exposure graph implements.

Every backend (networkx now, Kùzu later) exposes exactly this surface. Code
outside `tremor.graph` must depend on this protocol, never on networkx.

The graph is a derived view of the curated edges: it holds no facts of its own,
and deleting it is always safe.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from tremor.schemas.exposure import ExposureEdge, ExposurePath


class GraphPortError(RuntimeError):
    """The graph could not serve a request."""


@runtime_checkable
class GraphPort(Protocol):
    """Read/write surface for the exposure graph."""

    def add_edge(self, edge: ExposureEdge) -> None:
        """Insert one curated, evidence-backed edge."""
        ...

    def add_edges(self, edges: list[ExposureEdge] | tuple[ExposureEdge, ...]) -> None:
        ...

    def paths_to_instrument(
        self,
        *,
        instrument_id: str,
        from_ref: str | None = None,
        max_hops: int = 3,
    ) -> tuple[ExposurePath, ...]:
        """All contiguous evidence-backed paths into `instrument_id`, ≤ max_hops."""
        ...

    def channels_for(self, instrument_id: str) -> tuple[str, ...]:
        """Distinct channels by which `instrument_id` is reachable."""
        ...

    def __len__(self) -> int:
        """Number of edges loaded."""
        ...
