"""networkx backend for GraphPort. First backend; Kùzu replaces it later."""

from __future__ import annotations

import networkx as nx

from tremor.schemas.exposure import MAX_HOPS, ExposureEdge, ExposureHop, ExposurePath


class NetworkxGraphBackend:
    """Directed projection of curated exposure edges over networkx."""

    def __init__(self) -> None:
        self._graph: nx.DiGraph = nx.DiGraph()

    # -- GraphPort ---------------------------------------------------------------

    def __len__(self) -> int:
        return self._graph.number_of_edges()

    def add_edge(self, edge: ExposureEdge) -> None:
        if edge.from_ref == edge.to_ref:
            raise ValueError(f"self-loop refused: {edge.id}")
        self._graph.add_edge(
            edge.from_ref,
            edge.to_ref,
            edge_id=edge.id,
            channel=edge.channel,
            evidence_ref=edge.evidence_ref,
            evidence_strength=edge.evidence_strength,
            hop_count=edge.hop_count,
        )

    def add_edges(self, edges) -> None:
        for edge in edges:
            self.add_edge(edge)

    def paths_to_instrument(
        self,
        *,
        instrument_id: str,
        from_ref: str | None = None,
        max_hops: int = MAX_HOPS,
    ) -> tuple[ExposurePath, ...]:
        if max_hops < 1 or max_hops > MAX_HOPS:
            raise ValueError(f"max_hops must be in [1, {MAX_HOPS}], got {max_hops}")
        if instrument_id not in self._graph:
            return ()
        out: list[ExposurePath] = []
        for node in list(self._graph.nodes):
            if node == instrument_id:
                continue
            if from_ref is not None and node != from_ref:
                continue
            try:
                candidates = list(nx.all_simple_paths(self._graph, node, instrument_id, cutoff=max_hops))
            except nx.NetworkXNoPath:
                continue
            for path in candidates:
                hops: list[ExposureHop] = []
                ok = True
                for left, right in zip(path, path[1:], strict=False):
                    data = self._graph.get_edge_data(left, right)
                    if data is None:
                        ok = False
                        break
                    hops.append(
                        ExposureHop(
                            edge_id=data["edge_id"],
                            channel=data["channel"],
                            from_ref=left,
                            to_ref=right,
                            evidence_ref=data["evidence_ref"],
                            evidence_strength=data["evidence_strength"],
                        )
                    )
                if not ok or not hops:
                    continue
                strength = min(h.evidence_strength for h in hops) if hops else 0.0
                out.append(
                    ExposurePath(
                        instrument_id=instrument_id,
                        hops=tuple(hops),
                        total_strength=strength,
                    )
                )
        # Deterministic ordering: instrument, hops, then edge ids.
        out.sort(key=lambda p: tuple(h.edge_id for h in p.hops))
        return tuple(out)

    def channels_for(self, instrument_id: str) -> tuple[str, ...]:
        channels = set()
        for _, _, data in self._graph.in_edges(instrument_id, data=True) if instrument_id in self._graph else ():
            channels.add(str(data["channel"]))
        return tuple(sorted(channels))
