import React, { useEffect, useState } from "react";
import {
  ActionLogEntry,
  EntityResolutionRecord,
  OntologyObject,
  OntologyObjectType,
} from "../types";

type SubTab = "OBJECTS" | "FUSION" | "SIGNALS" | "AUDIT";

interface AutomationSignal {
  rule_id: string;
  object_id: string;
  object_type: string;
  label: string;
  condition: string;
  severity: number;
  evaluated_at: string;
}

interface ERCandidate {
  object_a_id: string;
  object_a_label: string;
  object_b_id: string;
  object_b_label: string;
  object_type: string;
  score: number;
  band: string;
  features: string[];
}

interface LineageInfo {
  object_id: string;
  found: boolean;
  source_system?: string;
  lineage_parents?: string[];
  markings?: string[];
  upstream?: { link_type: string; source_id: string; confidence: number }[];
  downstream?: { link_type: string; target_id: string; confidence: number }[];
}

interface OntologyPanelProps {
  onSelectEvent?: (eventId: string) => void;
  onSelectSymbol?: (symbol: string) => void;
}

export const OntologyPanel: React.FC<OntologyPanelProps> = ({
  onSelectEvent,
  onSelectSymbol,
}) => {
  const [tab, setTab] = useState<SubTab>("OBJECTS");
  const [typeFilter, setTypeFilter] = useState<OntologyObjectType | "ALL">("ALL");
  const [markingFilter, setMarkingFilter] = useState<string>("ALL");
  const [objects, setObjects] = useState<OntologyObject[]>([]);
  const [selectedObj, setSelectedObj] = useState<OntologyObject | null>(null);
  const [lineage, setLineage] = useState<LineageInfo | null>(null);
  const [resolutions, setResolutions] = useState<EntityResolutionRecord[]>([]);
  const [logs, setLogs] = useState<ActionLogEntry[]>([]);
  const [signals, setSignals] = useState<AutomationSignal[]>([]);
  const [erCandidates, setErCandidates] = useState<ERCandidate[]>([]);
  const [scanningEr, setScanningEr] = useState(false);
  const [editPropKey, setEditPropKey] = useState("analyst_note");
  const [editPropVal, setEditPropVal] = useState("");
  const [editStrategy, setEditStrategy] = useState<"APPLY_USER_EDITS" | "MOST_RECENT">("APPLY_USER_EDITS");
  const [stressResult, setStressResult] = useState<{
    event_id: string;
    estimated_car_pct: number;
    horizon_days: number;
  } | null>(null);
  const [asOfValid, setAsOfValid] = useState("");
  const [ingesting, setIngesting] = useState(false);
  const [canonPk, setCanonPk] = useState("ENT-ZIM");
  const [otherPks, setOtherPks] = useState("ZIM-ALT-1, ZIM-AIS-9");
  const [mergeLabel, setMergeLabel] = useState("ZIM Integrated Shipping");
  const [mergeConf, setMergeConf] = useState("0.92");
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const loadData = async () => {
    const params = new URLSearchParams();
    if (markingFilter !== "ALL") params.set("user_markings", markingFilter);
    if (asOfValid.trim()) params.set("as_of_valid", asOfValid.trim());
    const qs = params.toString();
    const objUrl = qs ? `/api/ontology/objects?${qs}` : "/api/ontology/objects";
    const [oRes, rRes, lRes, sRes] = await Promise.all([
      fetch(objUrl),
      fetch("/api/ontology/resolutions"),
      fetch("/api/actions/logs?limit=40"),
      fetch("/api/ontology/signals"),
    ]);
    if (oRes.ok) setObjects(await oRes.json());
    if (rRes.ok) setResolutions(await rRes.json());
    if (lRes.ok) setLogs(await lRes.json());
    if (sRes.ok) setSignals(await sRes.json());
  };

  useEffect(() => {
    loadData();
  }, [markingFilter, asOfValid]);

  const selectObject = async (obj: OntologyObject) => {
    setSelectedObj(obj);
    if (obj.object_type === "EVENT" && onSelectEvent) onSelectEvent(obj.id);
    if (obj.object_type === "INSTRUMENT" && onSelectSymbol) onSelectSymbol(obj.id);
    const res = await fetch(`/api/ontology/lineage/${encodeURIComponent(obj.id)}`);
    if (res.ok) setLineage(await res.json());
  };

  const handleUnresolve = async (pk: string) => {
    const res = await fetch(`/api/ontology/unresolve/${encodeURIComponent(pk)}`, {
      method: "POST",
    });
    if (res.ok) await loadData();
  };

  const handleScanEr = async () => {
    setScanningEr(true);
    try {
      const res = await fetch("/api/ontology/er/candidates");
      if (res.ok) setErCandidates(await res.json());
    } finally {
      setScanningEr(false);
    }
  };

  const handleApproveCandidate = async (c: ERCandidate) => {
    const res = await fetch("/api/ontology/resolve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        canonical_object_pk: c.object_a_id,
        other_object_pks: [c.object_b_id],
        label: c.object_a_label,
        confidence: c.score,
      }),
    });
    if (res.ok) {
      setErCandidates((prev) =>
        prev.filter((x) => !(x.object_a_id === c.object_a_id && x.object_b_id === c.object_b_id))
      );
      await loadData();
    }
  };

  const handleRejectCandidate = async (c: ERCandidate) => {
    const res = await fetch(
      `/api/ontology/er/reject?object_a_id=${encodeURIComponent(c.object_a_id)}&object_b_id=${encodeURIComponent(c.object_b_id)}`,
      { method: "POST" }
    );
    if (res.ok) {
      setErCandidates((prev) =>
        prev.filter((x) => !(x.object_a_id === c.object_a_id && x.object_b_id === c.object_b_id))
      );
    }
  };

  const handleAutomationState = async (ruleId: string, state: "ACTIVE" | "MUTED" | "PAUSED") => {
    const res = await fetch(
      `/api/ontology/automations/${encodeURIComponent(ruleId)}/state?state=${state}`,
      { method: "POST" }
    );
    if (res.ok) await loadData();
  };

  const handleEditProperty = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedObj || !editPropKey.trim()) return;
    const res = await fetch("/api/ontology/actions/execute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action_type: "EDIT_OBJECT",
        target_id: selectedObj.id,
        actor: "analyst",
        properties: { [editPropKey.trim()]: editPropVal },
        conflict_strategy: editStrategy,
      }),
    });
    if (res.ok) {
      setEditPropVal("");
      await loadData();
    }
  };

  const handleStressTest = async (eventId: string) => {
    const res = await fetch(
      `/api/aladdin/stress-test?event_id=${encodeURIComponent(eventId)}&horizon_days=5`,
      { method: "POST" }
    );
    if (res.ok) setStressResult(await res.json());
  };

  const handleRunIngestion = async () => {
    setIngesting(true);
    try {
      await fetch("/api/ingest/run", { method: "POST" });
      await loadData();
    } finally {
      setIngesting(false);
    }
  };

  const handleExecuteAction = async (
    actionType: "ESCALATE_EVENT" | "APPROVE_EVENT" | "REJECT_EVENT",
    targetId: string
  ) => {
    setActionMsg(null);
    const res = await fetch("/api/ontology/actions/execute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action_type: actionType,
        target_id: targetId,
        actor: "analyst",
        reason: "Ontology Explorer action",
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      setActionMsg(data.detail || "Action failed");
      return;
    }
    setActionMsg(data.detail);
    await loadData();
  };

  const handleResolve = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canonPk.trim() || !mergeLabel.trim()) return;
    const res = await fetch("/api/ontology/resolve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        canonical_object_pk: canonPk.trim(),
        other_object_pks: otherPks
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        label: mergeLabel.trim(),
        confidence: Math.min(1, Math.max(0, parseFloat(mergeConf) || 0.9)),
        actor: "analyst",
      }),
    });
    if (res.ok) await loadData();
  };

  const filtered = objects.filter(
    (o) =>
      (typeFilter === "ALL" || o.object_type === typeFilter) &&
      (markingFilter === "ALL" || o.markings.includes(markingFilter))
  );

  return (
    <div className="col-span-12 row-span-6 bg-[#0b1118] border border-slate-800 rounded flex flex-col overflow-hidden text-xs">
      <div className="flex items-center justify-between px-3 py-2 border-b border-slate-800 bg-[#0f1722]">
        <div className="flex items-center gap-2">
          <span className="font-semibold tracking-wider text-cyan-400">
            ONTOLOGY &amp; LINEAGE EXPLORER
          </span>
          <span className="text-slate-500">|</span>
          {(["OBJECTS", "FUSION", "SIGNALS", "AUDIT"] as SubTab[]).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-2 py-0.5 rounded text-[11px] font-medium transition ${
                tab === t
                  ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {t === "OBJECTS" && `Objects (${objects.length})`}
              {t === "FUSION" && `Entity Fusion (${resolutions.length})`}
              {t === "SIGNALS" && `Signals (${signals.length})`}
              {t === "AUDIT" && `Action Audit (${logs.length})`}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <input
            value={asOfValid}
            onChange={(e) => setAsOfValid(e.target.value)}
            placeholder="as_of_valid (ISO)"
            title="Bitemporal valid-time filter (e.g. 2026-12-30T00:00:00Z)"
            className="w-36 bg-[#070b10] border border-slate-700 rounded px-2 py-0.5 text-[10px] text-slate-200 font-mono"
          />
          <button
            onClick={handleRunIngestion}
            disabled={ingesting}
            className="px-2 py-0.5 rounded bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/30 text-[10px] disabled:opacity-50"
          >
            {ingesting ? "Ingesting..." : "Run Ingestion"}
          </button>
          <button
            onClick={loadData}
            className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px]"
          >
            Refresh
          </button>
        </div>
      </div>

      {tab === "OBJECTS" && (
        <div className="flex-1 grid grid-cols-12 overflow-hidden">
          <div className="col-span-7 border-r border-slate-800 flex flex-col overflow-hidden">
            <div className="flex items-center gap-1 p-2 border-b border-slate-800 bg-[#0d141d]">
              {(["ALL", "EVENT", "CHOKEPOINT", "ENTITY", "INSTRUMENT", "SOURCE_DOCUMENT"] as const).map(
                (t) => (
                  <button
                    key={t}
                    onClick={() => setTypeFilter(t)}
                    className={`px-2 py-0.5 rounded text-[10px] ${
                      typeFilter === t
                        ? "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {t}
                  </button>
                )
              )}
              <span className="text-slate-600 mx-1">|</span>
              <select
                value={markingFilter}
                onChange={(e) => setMarkingFilter(e.target.value)}
                className="bg-[#070b10] border border-slate-700 rounded px-1.5 py-0.5 text-[10px] text-amber-300 font-mono"
              >
                <option value="ALL">ALL MARKINGS</option>
                <option value="UNCLASSIFIED">UNCLASSIFIED</option>
                <option value="MARITIME_INTEL">MARITIME_INTEL</option>
                <option value="MARKET_FEED">MARKET_FEED</option>
                <option value="OSINT">OSINT</option>
              </select>
            </div>
            <div className="flex-1 overflow-y-auto divide-y divide-slate-800/60">
              {filtered.map((obj) => (
                <button
                  key={obj.id}
                  onClick={() => selectObject(obj)}
                  className={`w-full text-left px-3 py-2 hover:bg-slate-800/50 flex items-center justify-between ${
                    selectedObj?.id === obj.id ? "bg-cyan-950/40" : ""
                  }`}
                >
                  <div>
                    <div className="font-mono text-slate-200">{obj.label}</div>
                    <div className="text-[10px] text-slate-500">
                      {obj.id} · {obj.source_system}
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    {obj.markings.map((m) => (
                      <span
                        key={m}
                        className="px-1.5 py-0.5 rounded bg-slate-800 text-amber-300 text-[9px] font-mono"
                      >
                        {m}
                      </span>
                    ))}
                  </div>
                </button>
              ))}
            </div>
          </div>

          <div className="col-span-5 p-3 overflow-y-auto space-y-3">
            {!selectedObj ? (
              <div className="text-slate-500">Select an Ontology object to inspect provenance &amp; lineage.</div>
            ) : (
              <>
                <div>
                  <div className="text-[10px] text-cyan-400 uppercase">{selectedObj.object_type}</div>
                  <div className="text-sm font-semibold text-slate-100">{selectedObj.label}</div>
                  <div className="text-[10px] text-slate-400 font-mono mt-0.5">
                    ID: {selectedObj.id} · Valid: {selectedObj.valid_from} · Recorded: {selectedObj.recorded_at}
                  </div>
                </div>
                {selectedObj.object_type === "EVENT" && (
                  <div className="p-2 bg-[#0f1722] border border-slate-800 rounded space-y-1.5">
                    <div className="text-[10px] text-amber-400 uppercase font-semibold">
                      Governed Kinetic Actions
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        onClick={() => handleExecuteAction("ESCALATE_EVENT", selectedObj.id)}
                        className="px-2 py-0.5 rounded bg-amber-600/20 hover:bg-amber-600/30 text-amber-300 border border-amber-500/30 text-[10px]"
                      >
                        Escalate (+1 Severity)
                      </button>
                      <button
                        onClick={() => handleExecuteAction("APPROVE_EVENT", selectedObj.id)}
                        className="px-2 py-0.5 rounded bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/30 text-[10px]"
                      >
                        Approve
                      </button>
                      <button
                        onClick={() => handleExecuteAction("REJECT_EVENT", selectedObj.id)}
                        className="px-2 py-0.5 rounded bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 text-[10px]"
                      >
                        Reject
                      </button>
                      <button
                        onClick={() => handleStressTest(selectedObj.id)}
                        className="px-2 py-0.5 rounded bg-cyan-600/20 hover:bg-cyan-600/30 text-cyan-300 border border-cyan-500/30 text-[10px]"
                      >
                        Aladdin Stress Test (5D)
                      </button>
                    </div>
                    {stressResult && stressResult.event_id === selectedObj.id && (
                      <div className="text-[10px] font-mono text-amber-300">
                        Aladdin 5D CAR Shock: {stressResult.estimated_car_pct}%
                      </div>
                    )}
                    {actionMsg && (
                      <div className="text-[10px] font-mono text-cyan-300">{actionMsg}</div>
                    )}
                  </div>
                )}
                <div>
                  <div className="text-[10px] text-slate-400 uppercase mb-1">
                    Inline Property Edit (OSv2)
                  </div>
                  <form onSubmit={handleEditProperty} className="flex flex-wrap gap-1.5 mb-2">
                    <input
                      value={editPropKey}
                      onChange={(e) => setEditPropKey(e.target.value)}
                      placeholder="key"
                      className="w-28 bg-[#070b10] border border-slate-700 rounded px-2 py-0.5 text-[10px] text-slate-200 font-mono"
                    />
                    <input
                      value={editPropVal}
                      onChange={(e) => setEditPropVal(e.target.value)}
                      placeholder="value"
                      className="flex-1 min-w-[100px] bg-[#070b10] border border-slate-700 rounded px-2 py-0.5 text-[10px] text-slate-200"
                    />
                    <select
                      value={editStrategy}
                      onChange={(e) =>
                        setEditStrategy(e.target.value as "APPLY_USER_EDITS" | "MOST_RECENT")
                      }
                      className="bg-[#070b10] border border-slate-700 rounded px-1.5 py-0.5 text-[10px] text-slate-200"
                    >
                      <option value="APPLY_USER_EDITS">APPLY_USER_EDITS</option>
                      <option value="MOST_RECENT">MOST_RECENT</option>
                    </select>
                    <button
                      type="submit"
                      className="px-2 py-0.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white text-[10px]"
                    >
                      Save
                    </button>
                  </form>
                  <div className="text-[10px] text-slate-400 uppercase mb-1">Properties</div>
                  <pre className="bg-[#070b10] border border-slate-800 rounded p-2 text-[11px] text-slate-300 overflow-x-auto">
                    {JSON.stringify(selectedObj.properties, null, 2)}
                  </pre>
                </div>
                {lineage && (
                  <div className="space-y-2">
                    <div className="text-[10px] text-slate-400 uppercase">Lineage &amp; Links</div>
                    <div className="text-[11px] text-slate-300">
                      Parents: {lineage.lineage_parents?.length ? lineage.lineage_parents.join(", ") : "None"}
                    </div>
                    <div className="text-[11px] text-slate-300 flex flex-wrap items-center gap-1">
                      <span>Upstream ({lineage.upstream?.length ?? 0}):</span>
                      {lineage.upstream?.length ? (
                        lineage.upstream.map((u, i) => (
                          <button
                            key={`${u.source_id}-${i}`}
                            onClick={() => {
                              const target = objects.find((o) => o.id === u.source_id);
                              if (target) selectObject(target);
                            }}
                            className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-cyan-900/50 text-cyan-300 font-mono text-[10px]"
                          >
                            {u.source_id} [{u.link_type}]
                          </button>
                        ))
                      ) : (
                        <span>None</span>
                      )}
                    </div>
                    <div className="text-[11px] text-slate-300 flex flex-wrap items-center gap-1">
                      <span>Downstream ({lineage.downstream?.length ?? 0}):</span>
                      {lineage.downstream?.length ? (
                        lineage.downstream.map((d, i) => (
                          <button
                            key={`${d.target_id}-${i}`}
                            onClick={() => {
                              const target = objects.find((o) => o.id === d.target_id);
                              if (target) selectObject(target);
                            }}
                            className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-cyan-900/50 text-cyan-300 font-mono text-[10px]"
                          >
                            [{d.link_type}] {d.target_id}
                          </button>
                        ))
                      ) : (
                        <span>None</span>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {tab === "FUSION" && (
        <div className="flex-1 overflow-y-auto p-3 space-y-3">
          <div className="p-2.5 bg-[#0f1722] border border-slate-800 rounded space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-[11px] font-semibold text-slate-200">
                  Entity Resolver Review Queue (5-Stage ER)
                </div>
                <div className="text-[10px] text-slate-400">
                  Blocking + hybrid similarity scoring across unmerged Ontology objects
                </div>
              </div>
              <button
                type="button"
                onClick={handleScanEr}
                disabled={scanningEr}
                className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-[11px] font-medium"
              >
                {scanningEr ? "Scanning..." : "Run ER Scan"}
              </button>
            </div>
            {erCandidates.length > 0 && (
              <div className="space-y-1.5 max-h-48 overflow-y-auto">
                {erCandidates.map((c) => (
                  <div
                    key={`${c.object_a_id}-${c.object_b_id}`}
                    className="flex items-center justify-between gap-2 p-2 rounded bg-[#070b10] border border-slate-800 text-[11px]"
                  >
                    <div className="min-w-0">
                      <div className="text-slate-200 truncate">
                        <span className="font-mono text-cyan-300">{c.object_a_id}</span> ({c.object_a_label})
                        {" ↔ "}
                        <span className="font-mono text-cyan-300">{c.object_b_id}</span> ({c.object_b_label})
                      </div>
                      <div className="text-[10px] text-slate-400">
                        {c.object_type} · score {c.score} · {c.band} · {c.features.join(", ")}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => handleApproveCandidate(c)}
                        className="px-2 py-0.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white text-[10px]"
                      >
                        Merge
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRejectCandidate(c)}
                        className="px-2 py-0.5 rounded bg-slate-700 hover:bg-slate-600 text-slate-200 text-[10px]"
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <form
            onSubmit={handleResolve}
            className="p-2.5 bg-[#0f1722] border border-slate-800 rounded grid grid-cols-12 gap-2 items-end"
          >
            <div className="col-span-2">
              <label className="block text-[10px] text-slate-400 mb-0.5">Canonical PK</label>
              <input
                value={canonPk}
                onChange={(e) => setCanonPk(e.target.value)}
                className="w-full bg-[#070b10] border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200 font-mono"
              />
            </div>
            <div className="col-span-3">
              <label className="block text-[10px] text-slate-400 mb-0.5">Label</label>
              <input
                value={mergeLabel}
                onChange={(e) => setMergeLabel(e.target.value)}
                className="w-full bg-[#070b10] border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200"
              />
            </div>
            <div className="col-span-4">
              <label className="block text-[10px] text-slate-400 mb-0.5">
                Other Object PKs (comma-separated)
              </label>
              <input
                value={otherPks}
                onChange={(e) => setOtherPks(e.target.value)}
                className="w-full bg-[#070b10] border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200 font-mono"
              />
            </div>
            <div className="col-span-1">
              <label className="block text-[10px] text-slate-400 mb-0.5">Conf</label>
              <input
                value={mergeConf}
                onChange={(e) => setMergeConf(e.target.value)}
                className="w-full bg-[#070b10] border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200 font-mono"
              />
            </div>
            <div className="col-span-2">
              <button
                type="submit"
                className="w-full px-2 py-1 rounded bg-cyan-600 hover:bg-cyan-500 text-white text-[11px] font-medium"
              >
                Merge / Resolve
              </button>
            </div>
          </form>
          {resolutions.length === 0 ? (
            <div className="text-slate-500">No entity resolution records yet.</div>
          ) : (
            resolutions.map((r) => (
              <div
                key={r.canonical_object_pk}
                className="p-2.5 bg-[#0f1722] border border-slate-800 rounded flex items-center justify-between"
              >
                <div>
                  <div className="font-semibold text-slate-200">
                    {r.label}{" "}
                    <span className="text-[10px] font-mono text-cyan-400">({r.canonical_object_pk})</span>
                  </div>
                  <div className="text-[10px] text-slate-400 font-mono">
                    Winner: {r.winner_object_pk} · Merged: [{r.other_object_pks.join(", ")}] · Conf:{" "}
                    {Math.round(r.confidence * 100)}%
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-mono ${
                      r.status === "CANONICAL"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : "bg-slate-700 text-slate-300"
                    }`}
                  >
                    {r.status}
                  </span>
                  {r.status === "CANONICAL" && (
                    <button
                      onClick={() => handleUnresolve(r.canonical_object_pk)}
                      className="px-2 py-0.5 rounded bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 text-[10px]"
                    >
                      Unresolve
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "SIGNALS" && (
        <div className="flex-1 overflow-y-auto p-3 space-y-2">
          <div className="p-2.5 bg-[#0f1722] border border-slate-800 rounded flex flex-wrap items-center justify-between gap-2">
            <div className="text-[11px] font-semibold text-slate-200">
              Automate Circuit-Breakers
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[10px]">
              {["AUTO-HIGH-RISK-EVENT", "AUTO-MACRO-VOLATILITY"].map((ruleId) => (
                <div key={ruleId} className="flex items-center gap-1 bg-[#070b10] border border-slate-800 rounded px-2 py-1">
                  <span className="font-mono text-slate-300">{ruleId}</span>
                  {(["ACTIVE", "MUTED", "PAUSED"] as const).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => handleAutomationState(ruleId, st)}
                      className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200"
                    >
                      {st}
                    </button>
                  ))}
                </div>
              ))}
            </div>
          </div>
          {signals.length === 0 ? (
            <div className="text-slate-500">No active automation signals.</div>
          ) : (
            signals.map((s, idx) => (
              <div
                key={`${s.rule_id}-${s.object_id}-${idx}`}
                className="p-2.5 bg-[#0f1722] border border-slate-800 rounded flex items-center justify-between"
              >
                <div>
                  <div className="font-semibold text-slate-200">
                    {s.label}{" "}
                    <span className="text-[10px] font-mono text-amber-400">({s.rule_id})</span>
                  </div>
                  <div className="text-[10px] text-slate-400 font-mono">
                    {s.object_type} · {s.object_id} · {s.condition}
                  </div>
                </div>
                <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-mono">
                  SEV {s.severity}
                </span>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "AUDIT" && (
        <div className="flex-1 overflow-y-auto p-3 space-y-1.5">
          {logs.length === 0 ? (
            <div className="text-slate-500">No action audit logs recorded yet.</div>
          ) : (
            logs.map((l) => (
              <div
                key={l.id}
                className="px-2.5 py-1.5 bg-[#0f1722] border border-slate-800 rounded flex items-center justify-between font-mono text-[11px]"
              >
                <div className="flex items-center gap-2">
                  <span className="text-amber-400">{l.action_type}</span>
                  <span className="text-cyan-300">{l.target_id}</span>
                  <span className="text-slate-300">{l.detail}</span>
                </div>
                <div className="text-[10px] text-slate-500">
                  {l.actor} · {l.created_at}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
};
