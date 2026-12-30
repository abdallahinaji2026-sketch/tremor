import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  Bot,
  Check,
  Globe,
  Network,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  Terminal,
  X,
} from "lucide-react";
import {
  AssistantResponse,
  EventStatus,
  ExposureGraph,
  MacroMover,
  MarketDetail,
  OperationalEvent,
} from "./types";
import { Sparkline } from "./components/Sparkline";
import { ExposureGraphPanel } from "./components/ExposureGraphPanel";
import { GeoMapPanel } from "./components/GeoMapPanel";
import { PriceChartPanel } from "./components/PriceChartPanel";
import { OntologyPanel } from "./components/OntologyPanel";

type WorkspaceView = "ALL" | "MARKET" | "GEO" | "ONTOLOGY";
type MacroViewMode = "TILES" | "SCREENER" | "HEATMAP";

export default function App() {
  const [macro, setMacro] = useState<MacroMover[]>([]);
  const [events, setEvents] = useState<OperationalEvent[]>([]);
  const [graph, setGraph] = useState<ExposureGraph | null>(null);
  const [selectedSymbol, setSelectedSymbol] = useState<string>("BZ=F");
  const [selectedEventId, setSelectedEventId] = useState<string>("EVT-HORMUZ-01");
  const [marketDetail, setMarketDetail] = useState<MarketDetail | null>(null);
  const [view, setView] = useState<WorkspaceView>("ALL");
  const [macroMode, setMacroMode] = useState<MacroViewMode>("TILES");
  const [command, setCommand] = useState<string>("");
  const [aiQuery, setAiQuery] = useState<string>("");
  const [aiResponse, setAiResponse] = useState<AssistantResponse | null>(null);
  const [news, setNews] = useState<
    { id: string; title: string; source: string; link: string; published_at: string }[]
  >([]);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [savedToast, setSavedToast] = useState<boolean>(false);
  const [signalsOpen, setSignalsOpen] = useState<boolean>(false);
  const [compareMode, setCompareMode] = useState<boolean>(false);
  const [pinnedSymbols, setPinnedSymbols] = useState<string[]>(() => {
    try {
      const raw = localStorage.getItem("tremor_pinned_symbols");
      return raw ? JSON.parse(raw) : ["BZ=F", "CL=F", "ZIM", "GLD"];
    } catch {
      return ["BZ=F", "CL=F", "ZIM", "GLD"];
    }
  });
  const [utcTime, setUtcTime] = useState<string>(
    new Date().toISOString().slice(11, 19) + " UTC"
  );
  const cmdRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const timer = setInterval(() => {
      setUtcTime(new Date().toISOString().slice(11, 19) + " UTC");
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        cmdRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const loadAll = async () => {
    const [mRes, eRes, gRes, nRes] = await Promise.all([
      fetch("/api/macro"),
      fetch("/api/events"),
      fetch("/api/graph"),
      fetch("/api/news"),
    ]);
    if (mRes.ok) setMacro(await mRes.json());
    if (eRes.ok) setEvents(await eRes.json());
    if (gRes.ok) setGraph(await gRes.json());
    if (nRes.ok) setNews(await nRes.json());
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await fetch("/api/ingest/refresh", { method: "POST" });
      await loadAll();
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    const raw = localStorage.getItem("tremor_workspace");
    if (raw) {
      try {
        const ws = JSON.parse(raw);
        if (ws.view) setView(ws.view);
        if (ws.macroMode) setMacroMode(ws.macroMode);
        if (ws.selectedSymbol) setSelectedSymbol(ws.selectedSymbol);
        if (ws.selectedEventId) setSelectedEventId(ws.selectedEventId);
      } catch {
        // ignore invalid saved state
      }
    }
    loadAll();
    const poll = setInterval(loadAll, 30000);
    return () => clearInterval(poll);
  }, []);

  const saveWorkspace = () => {
    localStorage.setItem(
      "tremor_workspace",
      JSON.stringify({ view, macroMode, selectedSymbol, selectedEventId })
    );
    setSavedToast(true);
    setTimeout(() => setSavedToast(false), 1800);
  };

  const exportBrief = () => {
    const ev = events.find((e) => e.id === selectedEventId);
    const lines = [
      `# TREMOR INTELLIGENCE BRIEF`,
      `Generated: ${new Date().toISOString()}`,
      ``,
      `## Selected Situation: ${ev ? `${ev.id} — ${ev.title}` : selectedEventId}`,
      ev ? `- Region/Chokepoint: ${ev.region} / ${ev.chokepoint}` : "",
      ev ? `- Severity: ${ev.severity}/5 | Confidence: ${Math.round(ev.event_confidence * 100)}% | Status: ${ev.status}` : "",
      ev ? `- Summary: ${ev.summary}` : "",
      ev ? `- Affected Instruments: ${ev.affected_instruments.join(", ")}` : "",
      ``,
      `## Selected Instrument: ${selectedSymbol}`,
      marketDetail
        ? `- Price: ${marketDetail.price} (${marketDetail.change_pct >= 0 ? "+" : ""}${marketDetail.change_pct}%) | 30D Vol: ${marketDetail.volatility_30d}% | Feed: ${marketDetail.feed_status}`
        : "",
      ``,
      `## Top Macro Movers`,
      ...macro.slice(0, 8).map((m) => `- ${m.symbol} (${m.name}): ${m.price} (${m.change_pct >= 0 ? "+" : ""}${m.change_pct}%)`),
    ]
      .filter(Boolean)
      .join("\n");

    const blob = new Blob([lines], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `tremor-brief-${selectedEventId}-${selectedSymbol}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  useEffect(() => {
    if (!selectedSymbol) return;
    fetch(`/api/market/${encodeURIComponent(selectedSymbol)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setMarketDetail(d));
  }, [selectedSymbol]);

  const handleCommand = (e: React.FormEvent) => {
    e.preventDefault();
    const q = command.trim().toUpperCase();
    if (!q) return;
    const foundMacro = macro.find(
      (m) => m.symbol.toUpperCase() === q || m.name.toUpperCase().includes(q)
    );
    if (foundMacro) {
      setSelectedSymbol(foundMacro.symbol);
      setCommand("");
      return;
    }
    const foundEvent = events.find(
      (ev) =>
        ev.id.toUpperCase() === q ||
        ev.chokepoint.toUpperCase().includes(q) ||
        ev.title.toUpperCase().includes(q)
    );
    if (foundEvent) {
      setSelectedEventId(foundEvent.id);
      setCommand("");
      return;
    }
    // Dynamic any-ticker lookup
    setSelectedSymbol(q);
    setCommand("");
  };

  const updateStatus = async (id: string, status: EventStatus) => {
    const res = await fetch(`/api/events/${id}/status`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    if (res.ok) {
      const updated: OperationalEvent = await res.json();
      setEvents((prev) => prev.map((ev) => (ev.id === id ? updated : ev)));
    }
  };

  const askAssistant = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch("/api/assistant", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: aiQuery,
        selected_symbol: selectedSymbol,
        selected_event_id: selectedEventId,
      }),
    });
    if (res.ok) {
      setAiResponse(await res.json());
      setAiQuery("");
    }
  };

  return (
    <div className="flex flex-col h-screen w-screen bg-[#050507] text-zinc-100 overflow-hidden">
      {/* Top Command Bar */}
      <header className="flex items-center justify-between px-3 py-1.5 bg-[#0a0a0e] border-b border-zinc-800 shrink-0">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5 text-amber-400 font-bold tracking-wider mono text-xs">
            <Terminal className="w-3.5 h-3.5" />
            <span>TREMOR</span>
          </div>
          <form onSubmit={handleCommand} className="relative">
            <Search className="w-3 h-3 text-zinc-500 absolute left-2 top-1/2 -translate-y-1/2" />
            <input
              ref={cmdRef}
              value={command}
              onChange={(e) => setCommand(e.target.value)}
              placeholder="CMD: BZ=F, ZIM, HORMUZ... (Ctrl+K)"
              className="bg-black border border-zinc-800 focus:border-amber-500 outline-none pl-7 pr-2 py-1 text-[11px] mono w-64 text-amber-300 placeholder:text-zinc-600"
            />
          </form>
          <div className="flex items-center gap-1 mono text-[10px]">
            {(["ALL", "MARKET", "GEO", "ONTOLOGY"] as WorkspaceView[]).map((v) => (
              <button
                key={v}
                onClick={() => setView(v)}
                className={`px-2 py-0.5 border ${
                  view === v
                    ? "bg-amber-500/15 border-amber-500 text-amber-400"
                    : "border-zinc-800 text-zinc-400 hover:text-zinc-200"
                }`}
              >
                {v}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-3 mono text-[10px] text-zinc-400 shrink-0">
          {(() => {
            const sigCount =
              macro.filter((m) => Math.abs(m.change_pct) >= 1.5).length +
              (marketDetail && marketDetail.volatility_30d >= 25 ? 1 : 0) +
              news.filter((n) =>
                /red sea|hormuz|suez|bab|tanker|oil|vessel|shipping/i.test(n.title)
              ).length;
            return (
              <button
                onClick={() => setSignalsOpen((v) => !v)}
                className={`flex items-center gap-1.5 px-2 py-0.5 border ${
                  sigCount > 0
                    ? "border-amber-500/80 text-amber-400 bg-amber-500/10 animate-signal-pulse"
                    : "border-zinc-700 text-zinc-400"
                }`}
              >
                <ShieldAlert className="w-3 h-3" />
                SIGNALS ({sigCount})
              </button>
            );
          })()}
          <button
            onClick={exportBrief}
            className="px-2 py-0.5 border border-zinc-700 hover:border-amber-500 text-zinc-300"
          >
            EXPORT BRIEF
          </button>
          <button
            onClick={saveWorkspace}
            className="px-2 py-0.5 border border-zinc-700 hover:border-amber-500 text-zinc-300"
          >
            {savedToast ? "SAVED ✓" : "SAVE VIEW"}
          </button>
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="flex items-center gap-1 px-2 py-0.5 border border-zinc-700 hover:border-amber-500 text-amber-400 disabled:opacity-50"
          >
            <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
            {refreshing ? "SYNCING..." : "REFRESH"}
          </button>
          <span className="flex items-center gap-1 text-emerald-400">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            FEED LIVE
          </span>
          <span>NY 08:45</span>
          <span>LDN 13:45</span>
          <span>DXB 17:45</span>
          <span className="text-zinc-200 font-semibold">{utcTime}</span>
        </div>
      </header>

      {/* Collapsible Signal Alerts Strip */}
      {signalsOpen && (
        <div className="bg-[#0d0d14] border-b border-amber-500/40 px-3 py-1.5 flex items-center gap-2 overflow-x-auto animate-alert-in">
          <span className="mono text-[9px] font-bold text-amber-400 shrink-0">
            LIVE SIGNALS:
          </span>
          {macro
            .filter((m) => Math.abs(m.change_pct) >= 1.5)
            .map((m) => (
              <button
                key={`sig-${m.symbol}`}
                onClick={() => setSelectedSymbol(m.symbol)}
                className="mono text-[9px] px-2 py-0.5 border border-amber-500/50 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20 shrink-0 flex items-center gap-1"
              >
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
                SPIKE {m.symbol} {m.change_pct >= 0 ? "+" : ""}
                {m.change_pct.toFixed(2)}%
              </button>
            ))}
          {marketDetail && marketDetail.volatility_30d >= 25 && (
            <span className="mono text-[9px] px-2 py-0.5 border border-rose-500/50 bg-rose-500/10 text-rose-300 shrink-0 flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-rose-400 animate-pulse" />
              HIGH VOL {marketDetail.symbol} ({marketDetail.volatility_30d.toFixed(1)}%)
            </span>
          )}
          {news
            .filter((n) =>
              /red sea|hormuz|suez|bab|tanker|oil|vessel|shipping/i.test(n.title)
            )
            .slice(0, 4)
            .map((n) => (
              <a
                key={`sig-news-${n.id}`}
                href={n.link}
                target="_blank"
                rel="noreferrer"
                className="mono text-[9px] px-2 py-0.5 border border-sky-500/40 bg-sky-500/10 text-sky-300 hover:bg-sky-500/20 shrink-0 truncate max-w-[260px]"
                title={n.title}
              >
                INTEL: {n.title}
              </a>
            ))}
        </div>
      )}

      {/* Main Tiled Grid */}
      <main className="flex-1 grid grid-cols-12 grid-rows-6 gap-1 p-1 min-h-0">
        {/* Panel 1: Macro Movers */}
        {(view === "ALL" || view === "MARKET") && (
          <section
            className={`${
              view === "MARKET" ? "col-span-6 row-span-3" : "col-span-4 row-span-3"
            } bg-[#09090d] border border-zinc-800 flex flex-col min-h-0`}
          >
            <div className="flex items-center justify-between px-2 py-1 border-b border-zinc-800 bg-[#0d0d12]">
              <span className="flex items-center gap-1.5 text-[10px] font-semibold text-amber-400 mono">
                <Activity className="w-3 h-3" /> GLOBAL MACRO MOVERS
              </span>
              <div className="flex items-center gap-1 mono text-[9px]">
                {(["TILES", "SCREENER", "HEATMAP"] as MacroViewMode[]).map((mode) => (
                  <button
                    key={mode}
                    onClick={() => setMacroMode(mode)}
                    className={`px-1.5 py-0.5 border ${
                      macroMode === mode
                        ? "border-amber-500 text-amber-400 bg-amber-500/10"
                        : "border-zinc-800 text-zinc-500 hover:text-zinc-300"
                    }`}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>
            {macroMode === "TILES" && (
              <div className="grid grid-cols-2 gap-1 p-1 overflow-auto">
                {macro.map((m) => {
                  const pos = m.change_pct >= 0;
                  const active = m.symbol === selectedSymbol;
                  return (
                    <button
                      key={m.symbol}
                      onClick={() => setSelectedSymbol(m.symbol)}
                      className={`text-left p-1.5 border transition-colors ${
                        active
                          ? "bg-amber-500/10 border-amber-500"
                          : "bg-[#050507] border-zinc-800/80 hover:border-zinc-700"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-amber-400 mono text-[11px]">
                          {m.symbol}
                        </span>
                        <span
                          className={`mono text-[10px] font-semibold ${
                            pos ? "text-emerald-400" : "text-red-400"
                          }`}
                        >
                          {pos ? "▲ +" : "▼ "}
                          {m.change_pct.toFixed(2)}%
                        </span>
                      </div>
                      <div className="text-[10px] text-zinc-400 truncate">
                        {m.name}
                      </div>
                      <div className="flex items-end justify-between mt-1">
                        <span className="mono text-xs font-bold text-white">
                          {m.price}
                        </span>
                        <Sparkline data={m.sparkline} positive={pos} />
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
            {macroMode === "SCREENER" && (
              <div className="flex-1 overflow-auto">
                <table className="w-full text-left border-collapse mono text-[10px]">
                  <thead className="bg-[#0d0d12] text-zinc-400 sticky top-0">
                    <tr>
                      <th className="p-1.5 border-b border-zinc-800">SYM</th>
                      <th className="p-1.5 border-b border-zinc-800">CLASS</th>
                      <th className="p-1.5 border-b border-zinc-800 text-right">PRICE</th>
                      <th className="p-1.5 border-b border-zinc-800 text-right">CHG%</th>
                      <th className="p-1.5 border-b border-zinc-800 text-right">FEED</th>
                    </tr>
                  </thead>
                  <tbody>
                    {macro.map((m) => {
                      const pos = m.change_pct >= 0;
                      return (
                        <tr
                          key={m.symbol}
                          onClick={() => setSelectedSymbol(m.symbol)}
                          className={`cursor-pointer border-b border-zinc-900 hover:bg-zinc-900/60 ${
                            m.symbol === selectedSymbol ? "bg-amber-500/10" : ""
                          }`}
                        >
                          <td className="p-1.5 font-bold text-amber-400">{m.symbol}</td>
                          <td className="p-1.5 text-zinc-400">{m.asset_class}</td>
                          <td className="p-1.5 text-right text-white">{m.price}</td>
                          <td
                            className={`p-1.5 text-right font-semibold ${
                              pos ? "text-emerald-400" : "text-red-400"
                            }`}
                          >
                            {pos ? "+" : ""}
                            {m.change_pct.toFixed(2)}%
                          </td>
                          <td className="p-1.5 text-right text-zinc-500">{m.feed_status}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {macroMode === "HEATMAP" && (
              <div className="grid grid-cols-3 gap-1 p-1.5 overflow-auto flex-1">
                {macro.map((m) => {
                  const pos = m.change_pct >= 0;
                  const intensity = Math.min(0.45, Math.abs(m.change_pct) * 0.08 + 0.1);
                  return (
                    <button
                      key={m.symbol}
                      onClick={() => setSelectedSymbol(m.symbol)}
                      style={{
                        backgroundColor: pos
                          ? `rgba(34, 197, 94, ${intensity})`
                          : `rgba(239, 68, 68, ${intensity})`,
                      }}
                      className={`p-2 border text-left flex flex-col justify-between ${
                        m.symbol === selectedSymbol
                          ? "border-amber-400"
                          : "border-zinc-800/80"
                      }`}
                    >
                      <span className="mono text-[11px] font-bold text-white">
                        {m.symbol}
                      </span>
                      <span className="mono text-xs font-bold text-white">
                        {pos ? "+" : ""}
                        {m.change_pct.toFixed(2)}%
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        )}

        {/* Panel 2: Gotham Geospatial Map */}
        {view === "ONTOLOGY" && (
          <OntologyPanel
            onSelectEvent={(id) => setSelectedEventId(id)}
            onSelectSymbol={(sym) => setSelectedSymbol(sym)}
          />
        )}
        {(view === "ALL" || view === "GEO") && (
          <section
            className={`${
              view === "GEO" ? "col-span-6 row-span-3" : "col-span-4 row-span-3"
            } bg-[#09090d] border border-zinc-800 flex flex-col min-h-0`}
          >
            <div className="flex items-center justify-between px-2 py-1 border-b border-zinc-800 bg-[#0d0d12]">
              <span className="flex items-center gap-1.5 text-[10px] font-semibold text-amber-400 mono">
                <Globe className="w-3 h-3" /> TREMOR GEOSPATIAL OPS
              </span>
              <span className="text-[10px] text-zinc-500 mono">
                {selectedEventId}
              </span>
            </div>
            <div className="flex-1 min-h-0">
              <GeoMapPanel
                events={events}
                selectedEventId={selectedEventId}
                onSelectEvent={setSelectedEventId}
              />
            </div>
          </section>
        )}

        {/* Panel 3: Situations & Human-in-the-Loop */}
        <section className="col-span-4 row-span-3 bg-[#09090d] border border-zinc-800 flex flex-col min-h-0">
          <div className="flex items-center justify-between px-2 py-1 border-b border-zinc-800 bg-[#0d0d12]">
            <span className="flex items-center gap-1.5 text-[10px] font-semibold text-amber-400 mono">
              <ShieldAlert className="w-3 h-3" /> SITUATION QUEUE
            </span>
            <span className="text-[10px] text-zinc-500 mono">
              {events.length} ACTIVE
            </span>
          </div>
          <div className="flex-1 overflow-auto p-1.5 space-y-1.5">
            {events.map((ev) => {
              const selected = ev.id === selectedEventId;
              return (
                <div
                  key={ev.id}
                  onClick={() => setSelectedEventId(ev.id)}
                  className={`p-2 border cursor-pointer ${
                    selected
                      ? "bg-amber-500/10 border-amber-500"
                      : "bg-[#050507] border-zinc-800 hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="mono text-[10px] text-amber-400 font-bold">
                      {ev.id}
                    </span>
                    <div className="flex items-center gap-1.5 mono text-[9px]">
                      <span className="px-1 bg-red-500/20 text-red-400 border border-red-500/30">
                        SEV {ev.severity}/5
                      </span>
                      <span className="px-1 bg-zinc-800 text-zinc-300">
                        {ev.status}
                      </span>
                    </div>
                  </div>
                  <div className="text-xs font-medium text-zinc-100 mt-1">
                    {ev.title}
                  </div>
                  <div className="text-[11px] text-zinc-400 mt-0.5">
                    {ev.summary}
                  </div>
                  <div className="flex items-center justify-between mt-2 pt-1.5 border-t border-zinc-800/80">
                    <div className="flex gap-1 flex-wrap">
                      {ev.affected_instruments.map((sym) => (
                        <button
                          key={sym}
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedSymbol(sym);
                          }}
                          className="mono text-[9px] px-1 py-0.5 bg-zinc-900 border border-zinc-700 text-emerald-400 hover:border-amber-400"
                        >
                          {sym}
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          updateStatus(ev.id, "APPROVED");
                        }}
                        title="Approve"
                        className="p-1 bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 hover:bg-emerald-500/25"
                      >
                        <Check className="w-3 h-3" />
                      </button>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          updateStatus(ev.id, "REJECTED");
                        }}
                        title="Reject"
                        className="p-1 bg-red-500/15 border border-red-500/40 text-red-400 hover:bg-red-500/25"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Panel 4: Entity & Exposure Graph */}
        {(view === "ALL" || view === "GEO") && (
          <section
            className={`${
              view === "GEO" ? "col-span-6 row-span-3" : "col-span-4 row-span-3"
            } bg-[#09090d] border border-zinc-800 flex flex-col min-h-0`}
          >
            <div className="flex items-center justify-between px-2 py-1 border-b border-zinc-800 bg-[#0d0d12]">
              <span className="flex items-center gap-1.5 text-[10px] font-semibold text-amber-400 mono">
                <Network className="w-3 h-3" /> ONTOLOGY & EXPOSURE GRAPH
              </span>
              <span className="text-[10px] text-zinc-500 mono">
                EVENT → INSTRUMENT
              </span>
            </div>
            <div className="flex-1 min-h-0">
              <ExposureGraphPanel
                graph={graph}
                selectedEventId={selectedEventId}
                selectedSymbol={selectedSymbol}
                onSelectEvent={setSelectedEventId}
                onSelectSymbol={setSelectedSymbol}
              />
            </div>
          </section>
        )}

        {/* Panel 5: Market Detail & Chart */}
        {(view === "ALL" || view === "MARKET") && (
          <section
            className={`${
              view === "MARKET" ? "col-span-6 row-span-3" : "col-span-4 row-span-3"
            } bg-[#09090d] border border-zinc-800 flex flex-col min-h-0`}
          >
            <div className="flex items-center justify-between px-2 py-1 border-b border-zinc-800 bg-[#0d0d12]">
              <span className="text-[10px] font-semibold text-amber-400 mono">
                TREMOR MARKET & RISK VIEW
              </span>
              <div className="flex items-center gap-1.5 mono text-[9px]">
                <button
                  onClick={() => {
                    const next = pinnedSymbols.includes(selectedSymbol)
                      ? pinnedSymbols.filter((s) => s !== selectedSymbol)
                      : [...pinnedSymbols, selectedSymbol];
                    setPinnedSymbols(next);
                    localStorage.setItem("tremor_pinned_symbols", JSON.stringify(next));
                  }}
                  className={`px-1.5 py-0.5 border ${
                    pinnedSymbols.includes(selectedSymbol)
                      ? "border-amber-500 text-amber-400 bg-amber-500/10"
                      : "border-zinc-700 text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  {pinnedSymbols.includes(selectedSymbol) ? "PINNED ★" : "PIN"}
                </button>
                <button
                  onClick={() => setCompareMode((v) => !v)}
                  className={`px-1.5 py-0.5 border ${
                    compareMode
                      ? "border-sky-500 text-sky-400 bg-sky-500/10"
                      : "border-zinc-700 text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  COMPARE ({pinnedSymbols.length})
                </button>
                <span className="text-[10px] text-zinc-500 ml-1">
                  {selectedSymbol}
                </span>
              </div>
            </div>
            <div className="flex-1 min-h-0 overflow-auto">
              {compareMode ? (
                <div className="grid grid-cols-2 gap-1.5 p-2">
                  {Array.from(new Set([...pinnedSymbols, selectedSymbol])).map((sym) => {
                    const item = macro.find((m) => m.symbol === sym);
                    const up = (item?.change_pct ?? 0) >= 0;
                    return (
                      <div
                        key={sym}
                        onClick={() => {
                          setSelectedSymbol(sym);
                          setCompareMode(false);
                        }}
                        className={`p-2 border cursor-pointer transition-colors ${
                          sym === selectedSymbol
                            ? "border-amber-500/70 bg-amber-500/5"
                            : "border-zinc-800 bg-[#0d0d12] hover:border-zinc-600"
                        }`}
                      >
                        <div className="flex items-center justify-between mono text-[10px] mb-1">
                          <span className="font-bold text-zinc-100">{sym}</span>
                          {item ? (
                            <span className={up ? "text-emerald-400" : "text-rose-400"}>
                              {up ? "▲" : "▼"} {Math.abs(item.change_pct).toFixed(2)}%
                            </span>
                          ) : (
                            <span className="text-zinc-500">CUSTOM</span>
                          )}
                        </div>
                        <div className="mono text-[11px] text-zinc-300 mb-1">
                          {item ? item.price.toFixed(2) : "Click to load"}
                        </div>
                        {item && (
                          <Sparkline
                            data={item.sparkline}
                            positive={up}
                            width={140}
                            height={28}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <PriceChartPanel detail={marketDetail} />
              )}
            </div>
          </section>
        )}

        {/* Panel 6: AI Intelligence Assistant */}
        <section
          className={`${
            view === "MARKET" ? "col-span-6 row-span-3" : "col-span-4 row-span-3"
          } bg-[#09090d] border border-zinc-800 flex flex-col min-h-0`}
        >
          <div className="flex items-center justify-between px-2 py-1 border-b border-zinc-800 bg-[#0d0d12]">
            <span className="flex items-center gap-1.5 text-[10px] font-semibold text-amber-400 mono">
              <Bot className="w-3 h-3" /> TREMOR AI ANALYST
            </span>
            <span className="text-[10px] text-zinc-500 mono">
              CTX: {selectedEventId} · {selectedSymbol}
            </span>
          </div>
          <div className="flex-1 overflow-auto p-2 text-xs text-zinc-300 space-y-2">
            {aiResponse ? (
              <div className="space-y-2">
                <p className="leading-relaxed">{aiResponse.answer}</p>
                <div className="border-t border-zinc-800 pt-1.5">
                  <div className="text-[10px] text-amber-400 mono mb-1">
                    SOURCES CITED:
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {aiResponse.citations.map((c, i) => (
                      <span
                        key={i}
                        className="text-[10px] mono px-1.5 py-0.5 bg-zinc-900 border border-zinc-800 text-zinc-400"
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-zinc-500 mono text-[11px]">
                Ask Tremor AI about the selected situation ({selectedEventId}) or
                instrument ({selectedSymbol}). Responses cite active data sources.
              </div>
            )}
            {news.length > 0 && (
              <div className="border-t border-zinc-800 pt-2 mt-2">
                <div className="text-[10px] text-amber-400 mono mb-1">
                  LIVE GEOPOLITICAL & MARITIME WIRE ({news.length})
                </div>
                <div className="space-y-1">
                  {news.slice(0, 6).map((item) => (
                    <a
                      key={item.id}
                      href={item.link}
                      target="_blank"
                      rel="noreferrer"
                      className="block p-1 bg-[#050507] border border-zinc-800/80 hover:border-amber-500/60"
                    >
                      <div className="text-[11px] text-zinc-200 truncate">
                        {item.title}
                      </div>
                      <div className="text-[9px] text-zinc-500 mono">
                        {item.source}
                      </div>
                    </a>
                  ))}
                </div>
              </div>
            )}
          </div>
          <form
            onSubmit={askAssistant}
            className="flex items-center gap-1 p-1.5 border-t border-zinc-800 bg-[#050507]"
          >
            <input
              value={aiQuery}
              onChange={(e) => setAiQuery(e.target.value)}
              placeholder="Ask about exposure, risk, or analogs..."
              className="flex-1 bg-black border border-zinc-800 focus:border-amber-500 outline-none px-2 py-1 text-xs text-zinc-100 placeholder:text-zinc-600"
            />
            <button
              type="submit"
              className="px-2.5 py-1 bg-amber-500/20 border border-amber-500/50 text-amber-400 hover:bg-amber-500/30 flex items-center gap-1 text-xs mono"
            >
              <Send className="w-3 h-3" /> ASK
            </button>
          </form>
        </section>
      </main>

      {/* Bottom Gotham Event Timeline */}
      <footer className="h-9 bg-[#08080c] border-t border-zinc-800 px-3 flex items-center gap-3 shrink-0 overflow-x-auto">
        <span className="mono text-[10px] text-amber-400 font-semibold shrink-0">
          TIMELINE
        </span>
        <div className="flex items-center gap-2 flex-1">
          {events.map((ev) => {
            const active = ev.id === selectedEventId;
            const barColor =
              ev.severity >= 4
                ? "bg-red-500/30 border-red-500 text-red-300"
                : ev.severity === 3
                ? "bg-amber-500/25 border-amber-500 text-amber-300"
                : "bg-sky-500/25 border-sky-500 text-sky-300";
            return (
              <button
                key={ev.id}
                onClick={() => setSelectedEventId(ev.id)}
                className={`px-2 py-0.5 border mono text-[10px] flex items-center gap-2 shrink-0 ${
                  active ? "ring-1 ring-amber-400 " : ""
                }${barColor}`}
              >
                <span className="font-bold">{ev.chokepoint}</span>
                <span className="opacity-80">{ev.occurred_at.slice(11, 16)}Z</span>
                <span className="opacity-70">{ev.status}</span>
              </button>
            );
          })}
        </div>
      </footer>
    </div>
  );
}
