import React, { useState } from "react";
import { MarketDetail } from "../types";

interface Props {
  detail: MarketDetail | null;
}

function calcSMA(closes: number[], period: number): (number | null)[] {
  return closes.map((_, i) => {
    if (i < period - 1) return null;
    const slice = closes.slice(i - period + 1, i + 1);
    return slice.reduce((a, b) => a + b, 0) / period;
  });
}

export const PriceChartPanel: React.FC<Props> = ({ detail }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [showSMA, setShowSMA] = useState<boolean>(true);
  const [portfolioCar, setPortfolioCar] = useState<number | null>(null);
  const [eqModule, setEqModule] = useState<string | null>(null);
  const [eqData, setEqData] = useState<Record<string, unknown> | null>(null);

  const loadEquityModule = async (mod: string) => {
    if (!detail) return;
    if (eqModule === mod) {
      setEqModule(null);
      setEqData(null);
      return;
    }
    setEqModule(mod);
    const res = await fetch(`/api/equities/${encodeURIComponent(detail.symbol)}/${mod}`);
    if (res.ok) setEqData(await res.json());
  };

  const runPortfolioStress = async () => {
    const res = await fetch("/api/portfolio/stress-test?symbols=BZ=F,ZIM,CL=F,GC=F&horizon_days=5", {
      method: "POST",
    });
    if (res.ok) {
      const data = await res.json();
      setPortfolioCar(data.portfolio_car_pct);
    }
  };

  if (!detail || detail.bars.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-zinc-500 mono">
        SELECT AN INSTRUMENT
      </div>
    );
  }

  const bars = detail.bars.filter(
    (b) => b.open > 0 && b.high > 0 && b.low > 0 && b.close > 0
  );
  if (bars.length === 0) {
    return (
      <div className="h-full flex items-center justify-center text-zinc-500 mono text-xs">
        NO VALID PRICE BARS
      </div>
    );
  }
  const closes = bars.map((b) => b.close);
  const sma10 = calcSMA(closes, 10);
  const sma20 = calcSMA(closes, 20);

  const min = Math.min(...bars.map((b) => b.low));
  const max = Math.max(...bars.map((b) => b.high));
  const range = max - min || 1;
  const maxVol = Math.max(...bars.map((b) => b.volume)) || 1;

  // Max drawdown from bars
  let peak = bars[0].high;
  let maxDD = 0;
  for (const b of bars) {
    if (b.high > peak) peak = b.high;
    const dd = ((b.low - peak) / peak) * 100;
    if (dd < maxDD) maxDD = dd;
  }

  const w = 560;
  const h = 175;
  const priceH = 126;
  const volTop = 134;
  const volH = 34;
  const step = (w - 46) / bars.length;

  const yPrice = (val: number) =>
    priceH - ((val - min) / range) * (priceH - 14) - 7;

  const smaPoints = (arr: (number | null)[]) =>
    arr
      .map((v, i) =>
        v === null
          ? null
          : `${(12 + i * step + step * 0.35).toFixed(1)},${yPrice(v).toFixed(1)}`
      )
      .filter(Boolean)
      .join(" ");

  const positive = detail.change_pct >= 0;
  const activeBar = hoverIdx !== null ? bars[hoverIdx] : bars[bars.length - 1];

  return (
    <div className="flex flex-col h-full bg-[#07070a] p-2">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-zinc-800 pb-1 mb-1">
        <div className="flex items-baseline gap-2">
          <span className="text-amber-400 font-bold mono text-sm">
            {detail.symbol}
          </span>
          <span className="text-zinc-300 text-xs">{detail.name}</span>
          <button
            onClick={() => setShowSMA((s) => !s)}
            className={`text-[9px] px-1.5 py-0.5 border mono ${
              showSMA
                ? "border-amber-500/60 text-amber-400 bg-amber-500/10"
                : "border-zinc-800 text-zinc-500"
            }`}
          >
            SMA 10/20
          </button>
          <button
            onClick={runPortfolioStress}
            className="text-[9px] px-1.5 py-0.5 border border-cyan-500/50 text-cyan-300 bg-cyan-500/10 hover:bg-cyan-500/20 mono"
          >
            {portfolioCar !== null ? `PORTFOLIO CAR: ${portfolioCar}%` : "STRESS TEST"}
          </button>
        </div>
        <div className="flex items-center gap-2.5 mono text-[11px]">
          <span className="text-white font-bold">{detail.price}</span>
          <span className={positive ? "text-emerald-400" : "text-red-400"}>
            {positive ? "▲ +" : "▼ "}
            {detail.change_pct.toFixed(2)}%
          </span>
          <span
            className={`text-[9px] px-1 py-0.5 border ${
              detail.feed_status === "LIVE"
                ? "border-emerald-500/40 text-emerald-400"
                : "border-amber-500/40 text-amber-400"
            }`}
          >
            {detail.feed_status}
          </span>
        </div>
      </div>

      {/* Equity Terminal Bar */}
      <div className="flex flex-wrap items-center gap-1 py-1 border-b border-zinc-800/80">
        {(["DES", "FA", "GP", "ANR", "ERN", "EE", "RV", "DVD", "OWN", "MEMB", "EQS", "SPLC", "BETA", "HDS", "COMP"] as const).map((mod) => (
          <button
            key={mod}
            onClick={() => loadEquityModule(mod)}
            className={`text-[9px] px-1.5 py-0.5 border mono ${
              eqModule === mod
                ? "border-emerald-500/60 text-emerald-300 bg-emerald-500/15"
                : "border-zinc-800 text-zinc-400 hover:text-zinc-200"
            }`}
          >
            {mod}
          </button>
        ))}
      </div>

      {eqModule && eqData && (
        <div className="px-2.5 py-2 border-b border-zinc-800 bg-[#0b0b10] max-h-36 overflow-y-auto">
          <div className="flex items-center justify-between text-[10px] mono text-emerald-400 mb-1.5">
            <span>{detail.symbol} · {eqModule}</span>
            <button onClick={() => { setEqModule(null); setEqData(null); }} className="text-zinc-500 hover:text-zinc-300">
              CLOSE
            </button>
          </div>
          <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-[10px] mono">
            {Object.entries(eqData)
              .filter(([k]) => k !== "module" && k !== "symbol")
              .map(([k, v]) => (
                <div key={k} className="flex items-center justify-between border-b border-zinc-900 pb-0.5 gap-2">
                  <span className="text-zinc-500 uppercase">{k.replace(/_/g, " ")}</span>
                  <span className="text-zinc-200 truncate max-w-[160px]">
                    {v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v)}
                  </span>
                </div>
              ))}
          </div>
        </div>
      )}

      {/* OHLCV + Risk Strip */}
      <div className="flex items-center justify-between text-[9px] mono text-zinc-400 pb-1">
        <div className="flex items-center gap-2">
          <span className="text-zinc-300">{activeBar.time}</span>
          <span>O {activeBar.open.toFixed(2)}</span>
          <span>H {activeBar.high.toFixed(2)}</span>
          <span>L {activeBar.low.toFixed(2)}</span>
          <span className="text-white">C {activeBar.close.toFixed(2)}</span>
        </div>
        <div className="flex items-center gap-2.5">
          <span>VOL30D {detail.volatility_30d}%</span>
          <span className="text-red-400">MAXDD {maxDD.toFixed(1)}%</span>
          <span className="text-sky-400">
            EXP {(detail.exposure_confidence * 100).toFixed(0)}%
          </span>
        </div>
      </div>

      {/* Chart */}
      <div className="flex-1 min-h-0">
        <svg
          viewBox={`0 0 ${w} ${h}`}
          className="w-full h-full"
          onMouseLeave={() => setHoverIdx(null)}
        >
          {[0.25, 0.5, 0.75].map((p) => (
            <line
              key={p}
              x1="8"
              y1={priceH * p}
              x2={w - 38}
              y2={priceH * p}
              stroke="#18181b"
              strokeDasharray="3 3"
            />
          ))}

          {bars.map((b, i) => {
            const x = 12 + i * step;
            const up = b.close >= b.open;
            const col = up ? "#22c55e" : "#ef4444";
            const yTop = yPrice(Math.max(b.open, b.close));
            const yBot = yPrice(Math.min(b.open, b.close));
            const bodyH = Math.max(1.5, yBot - yTop);
            const vh = (b.volume / maxVol) * volH;

            return (
              <g
                key={b.time}
                onMouseEnter={() => setHoverIdx(i)}
                className="cursor-crosshair"
              >
                <rect
                  x={x - 1}
                  y={0}
                  width={step}
                  height={h}
                  fill={hoverIdx === i ? "#ffffff" : "transparent"}
                  opacity={hoverIdx === i ? 0.05 : 0}
                />
                <line
                  x1={x + step * 0.35}
                  y1={yPrice(b.high)}
                  x2={x + step * 0.35}
                  y2={yPrice(b.low)}
                  stroke={col}
                  strokeWidth="1"
                />
                <rect
                  x={x}
                  y={yTop}
                  width={Math.max(2, step * 0.7)}
                  height={bodyH}
                  fill={col}
                />
                <rect
                  x={x}
                  y={volTop + (volH - vh)}
                  width={Math.max(2, step * 0.7)}
                  height={vh}
                  fill={col}
                  opacity="0.35"
                />
              </g>
            );
          })}

          {showSMA && (
            <>
              <polyline
                fill="none"
                stroke="#f59e0b"
                strokeWidth="1.2"
                points={smaPoints(sma10)}
              />
              <polyline
                fill="none"
                stroke="#38bdf8"
                strokeWidth="1.2"
                points={smaPoints(sma20)}
              />
            </>
          )}

          <text x={w - 34} y="12" fill="#71717a" fontSize="8" className="mono">
            {max.toFixed(1)}
          </text>
          <text x={w - 34} y={priceH - 4} fill="#71717a" fontSize="8" className="mono">
            {min.toFixed(1)}
          </text>
        </svg>
      </div>
    </div>
  );
};
