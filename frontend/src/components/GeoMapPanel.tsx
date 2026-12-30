import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { OperationalEvent } from "../types";

interface Props {
  events: OperationalEvent[];
  selectedEventId: string | null;
  onSelectEvent: (id: string) => void;
}

export const GeoMapPanel: React.FC<Props> = ({
  events,
  selectedEventId,
  onSelectEvent,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const [scrubStep, setScrubStep] = useState<number | null>(null);

  const sortedEvents = [...events].sort((a, b) =>
    a.occurred_at.localeCompare(b.occurred_at)
  );
  const visibleEvents =
    scrubStep === null ? sortedEvents : sortedEvents.slice(0, scrubStep + 1);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [22.5, 44.5],
      zoom: 4,
      zoomControl: false,
      attributionControl: false,
    });

    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
    }).addTo(map);

    L.control.zoom({ position: "topright" }).addTo(map);

    const layerGroup = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerRef.current = layerGroup;

    return () => {
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layerRef.current;
    if (!group) return;
    group.clearLayers();

    // Maritime corridor: Suez -> Bab el-Mandeb -> Strait of Hormuz
    L.polyline(
      [
        [30.5852, 32.2654],
        [20.0, 38.5],
        [12.5833, 43.3333],
        [14.5, 51.0],
        [23.5, 59.5],
        [26.5667, 56.25],
      ],
      {
        color: "#3b82f6",
        weight: 2,
        dashArray: "5, 5",
        opacity: 0.75,
      }
    ).addTo(group);

    events.forEach((ev) => {
      const selected = ev.id === selectedEventId;
      const color =
        ev.severity >= 4
          ? "#ef4444"
          : ev.severity === 3
          ? "#f59e0b"
          : "#38bdf8";

      const ring = L.circle([ev.location.lat, ev.location.lon], {
        radius: selected ? 260000 : 150000,
        color,
        weight: selected ? 2 : 1,
        fillColor: color,
        fillOpacity: selected ? 0.22 : 0.08,
      }).addTo(group);

      const dot = L.circleMarker([ev.location.lat, ev.location.lon], {
        radius: selected ? 7 : 5,
        color: "#000",
        weight: 1,
        fillColor: color,
        fillOpacity: 1,
      }).addTo(group);

      dot.bindTooltip(
        `<div style="font-family:monospace;font-size:10px;background:#09090d;color:#f4f4f5;padding:2px 4px;border:1px solid ${color}">
          <b>${ev.chokepoint}</b><br/>SEV ${ev.severity}/5 · ${ev.status}
        </div>`,
        { direction: "top", opacity: 0.95 }
      );

      ring.on("click", () => onSelectEvent(ev.id));
      dot.on("click", () => onSelectEvent(ev.id));
    });
  }, [events, selectedEventId, onSelectEvent]);

  return (
    <div className="relative w-full h-full bg-[#04070c]">
      <div ref={containerRef} className="w-full h-full" />
      <div className="absolute bottom-1.5 left-2 z-[1000] text-[10px] text-zinc-400 mono bg-black/80 px-1.5 py-0.5 border border-zinc-800 pointer-events-none">
        CORRIDOR: SUEZ → BAB EL-MANDEB → HORMUZ
      </div>
    </div>
  );
};
