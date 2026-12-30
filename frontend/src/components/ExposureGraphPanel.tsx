import React, { useState } from "react";
import { ExposureGraph, GraphNode } from "../types";

interface Props {
  graph: ExposureGraph | null;
  selectedEventId: string | null;
  selectedSymbol: string | null;
  onSelectEvent: (id: string) => void;
  onSelectSymbol: (sym: string) => void;
}

const COLUMNS: Record<GraphNode["type"], number> = {
  EVENT: 60,
  CHOKEPOINT: 210,
  ENTITY: 360,
  INSTRUMENT: 520,
};

const TYPE_COLOR: Record<GraphNode["type"], string> = {
  EVENT: "#f59e0b",
  CHOKEPOINT: "#ef4444",
  ENTITY: "#38bdf8",
  INSTRUMENT: "#22c55e",
};

export const ExposureGraphPanel: React.FC<Props> = ({
  graph,
  selectedEventId,
  selectedSymbol,
  onSelectEvent,
  onSelectSymbol,
}) => {
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  if (!graph) {
    return (
      <div className="flex items-center justify-center h-full text-zinc-500 mono">
        LOADING ONTOLOGY GRAPH...
      </div>
    );
  }

  const grouped: Record<GraphNode["type"], GraphNode[]> = {
    EVENT: [],
    CHOKEPOINT: [],
    ENTITY: [],
    INSTRUMENT: [],
  };
  graph.nodes.forEach((n) => grouped[n.type].push(n));

  const positions = new Map<string, { x: number; y: number }>();
  (Object.keys(grouped) as GraphNode["type"][]).forEach((type) => {
    const list = grouped[type];
    const x = COLUMNS[type];
    list.forEach((node, idx) => {
      const y = 42 + idx * 46;
      positions.set(node.id, { x, y });
    });
  });

  const activeId = hoveredId || selectedEventId || selectedSymbol;

  // Multi-hop Search-Around: traverse forward & backward from activeId
  const connectedNodes = new Set<string>();
  const connectedEdges = new Set<number>();
  if (activeId) {
    connectedNodes.add(activeId);
    const queue = [activeId];
    while (queue.length > 0) {
      const curr = queue.shift()!;
      graph.edges.forEach((e, idx) => {
        if (e.source === curr && !connectedNodes.has(e.target)) {
          connectedNodes.add(e.target);
          connectedEdges.add(idx);
          queue.push(e.target);
        } else if (e.target === curr && !connectedNodes.has(e.source)) {
          connectedNodes.add(e.source);
          connectedEdges.add(idx);
          queue.push(e.source);
        } else if (e.source === curr || e.target === curr) {
          connectedEdges.add(idx);
        }
      });
    }
  }

  return (
    <div className="w-full h-full flex flex-col overflow-hidden bg-[#07070a]">
      <div className="px-2.5 py-1 border-b border-slate-800/80 flex items-center justify-between text-[10px] mono text-zinc-400">
        <span>
          {activeId
            ? `SEARCH-AROUND: ${activeId} (${connectedNodes.size} nodes, ${connectedEdges.size} links)`
            : `GRAPH: ${graph.nodes.length} nodes · ${graph.edges.length} links (hover or click to trace)`}
        </span>
      </div>
      <div className="flex-1 overflow-auto">
      <svg
        viewBox="0 0 620 280"
        className="w-full h-full min-h-[240px]"
        onMouseLeave={() => setHoveredId(null)}
      >
        <text x="60" y="18" fill="#a1a1aa" fontSize="9" textAnchor="middle" className="mono">
          EVENTS
        </text>
        <text x="210" y="18" fill="#a1a1aa" fontSize="9" textAnchor="middle" className="mono">
          CHOKEPOINTS
        </text>
        <text x="360" y="18" fill="#a1a1aa" fontSize="9" textAnchor="middle" className="mono">
          ENTITIES
        </text>
        <text x="520" y="18" fill="#a1a1aa" fontSize="9" textAnchor="middle" className="mono">
          INSTRUMENTS
        </text>

        {graph.edges.map((e, i) => {
          const p1 = positions.get(e.source);
          const p2 = positions.get(e.target);
          if (!p1 || !p2) return null;
          const highlighted = activeId ? connectedEdges.has(i) : false;
          const midX = (p1.x + p2.x) / 2;
          const midY = (p1.y + p2.y) / 2;

          return (
            <g key={i}>
              <line
                x1={p1.x + 52}
                y1={p1.y}
                x2={p2.x - 52}
                y2={p2.y}
                stroke={highlighted ? "#f59e0b" : "#27272a"}
                strokeWidth={highlighted ? 2 : 1.1}
                strokeOpacity={highlighted ? 0.95 : 0.45}
              />
              {highlighted && (
                <text
                  x={midX}
                  y={midY - 3}
                  fill="#fbbf24"
                  fontSize="7"
                  textAnchor="middle"
                  className="mono"
                >
                  {e.relation} {(e.weight * 100).toFixed(0)}%
                </text>
              )}
            </g>
          );
        })}

        {graph.nodes.map((node) => {
          const pos = positions.get(node.id);
          if (!pos) return null;
          const isSelected =
            node.id === selectedEventId ||
            node.id === selectedSymbol ||
            node.id === hoveredId;
          const color = TYPE_COLOR[node.type];

          return (
            <g
              key={node.id}
              transform={`translate(${pos.x}, ${pos.y})`}
              className="cursor-pointer"
              onMouseEnter={() => setHoveredId(node.id)}
              onClick={() => {
                if (node.type === "EVENT") onSelectEvent(node.id);
                if (node.type === "INSTRUMENT") onSelectSymbol(node.id);
              }}
            >
              <rect
                x="-52"
                y="-15"
                width="104"
                height="30"
                rx="3"
                fill={isSelected ? "#18181b" : "#0c0c10"}
                stroke={isSelected ? "#f59e0b" : color}
                strokeWidth={isSelected ? 1.8 : 1}
              />
              <text
                x="0"
                y="-1"
                fill="#f4f4f5"
                fontSize="8.5"
                textAnchor="middle"
                className="mono"
              >
                {node.label.length > 16 ? node.label.slice(0, 15) + "…" : node.label}
              </text>
              <text
                x="0"
                y="10"
                fill={color}
                fontSize="7.5"
                textAnchor="middle"
                className="mono"
              >
                RISK {(node.risk_score * 100).toFixed(0)}%
              </text>
            </g>
          );
        })}
      </svg>
      </div>
    </div>
  );
};
