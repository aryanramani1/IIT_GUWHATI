"use client";

import { useState } from "react";
import type { MonteCarloBin, MonteCarloResult } from "@/lib/types";
import { fmtViews } from "@/lib/format";

interface MonteCarloChartProps {
  monteCarlo?: MonteCarloResult;
}

export function MonteCarloChart({ monteCarlo }: MonteCarloChartProps) {
  const [hovered, setHovered] = useState<{ bin: MonteCarloBin; x: number; y: number } | null>(null);

  const hist = monteCarlo?.histogram ?? [];
  if (!monteCarlo || !hist.length) {
    return (
      <article className="flex flex-col gap-3 rounded-2xl border border-slate-400/14 bg-[#0e1524]/95 p-4 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
        <div className="text-[11px] font-bold uppercase tracking-widest text-cyan-400">
          Correlated Stress Test
        </div>
        <h2 className="text-[16px] font-semibold text-slate-100">
          Monte Carlo Reach Distribution
        </h2>
        <div className="flex h-[260px] items-center justify-center rounded-xl border border-slate-400/12 bg-[#090d16] text-[12.5px] text-slate-500">
          Waiting for Monte Carlo histogram…
        </div>
      </article>
    );
  }

  const nSims = Math.max(1, monteCarlo.n_sims || 2000);
  const W = 640;
  const H = 276;
  const pad = { top: 38, right: 20, bottom: 42, left: 48 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const minX = Math.min(...hist.map((b) => b.from_views));
  const maxX = Math.max(...hist.map((b) => b.to_views));
  const xSpan = Math.max(1, maxX - minX);
  const maxCount = Math.max(1, ...hist.map((b) => b.count));

  const xScale = (v: number) => pad.left + ((v - minX) / xSpan) * innerW;
  const yScale = (c: number) => pad.top + innerH - (c / maxCount) * innerH;

  const varVal = monteCarlo.var_95_floor;
  const p50Val = monteCarlo.portfolio_p50;
  const targetVal = monteCarlo.target_views > 0 ? monteCarlo.target_views : undefined;

  const markers: Array<{ label: string; val: number; color: string; dash?: string }> = [];
  if (varVal !== undefined) markers.push({ label: `VaR ${fmtViews(varVal)}`, val: varVal, color: "#f59e0b", dash: "4 3" });
  if (p50Val !== undefined) markers.push({ label: `P50 ${fmtViews(p50Val)}`, val: p50Val, color: "#22d3ee" });
  if (targetVal !== undefined) markers.push({ label: `Target ${fmtViews(targetVal)}`, val: targetVal, color: "#10b981", dash: "5 3" });
  markers.sort((a, b) => a.val - b.val);

  const placed: Array<{ x: number; lane: number }> = [];
  const markerLayout = markers.map((m) => {
    const cx = Math.max(pad.left, Math.min(W - pad.right, xScale(m.val)));
    let lane = 0;
    for (const prev of placed) {
      if (Math.abs(cx - prev.x) < 92 && prev.lane === lane) {
        lane = (lane + 1) % 2;
      }
    }
    placed.push({ x: cx, lane });
    return { ...m, cx, lane };
  });

  return (
    <article className="flex flex-col gap-3 rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
            Correlated Stress Test
          </div>
          <h2 className="text-[16px] font-semibold tracking-tight text-slate-50">
            Monte Carlo Reach Distribution
          </h2>
          <p className="mt-0.5 text-[12px] text-slate-400">
            Log-normal CQR draws with shared market shock correlation highlighting VaR 95%, P50 &amp; target.
          </p>
        </div>
        <span className="shrink-0 rounded-full border border-slate-400/15 bg-[#090d16] px-2.5 py-1 font-mono text-[11px] text-slate-200 tabular-nums">
          {nSims.toLocaleString("en-IN")} draws · ρ {(monteCarlo.market_correlation ?? 0.25).toFixed(2)}
        </span>
      </div>

      <div className="relative rounded-xl border border-slate-400/12 bg-[#090d16] p-2">
        <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full overflow-visible" role="img" aria-label="Monte Carlo histogram">
          {[0, 1, 2, 3, 4].map((i) => {
            const c = (maxCount * i) / 4;
            const y = yScale(c);
            return (
              <g key={i}>
                <line
                  x1={pad.left}
                  y1={y}
                  x2={W - pad.right}
                  y2={y}
                  stroke="rgba(148,163,184,0.1)"
                  strokeDasharray={i === 0 ? undefined : "3 4"}
                />
                <text x={pad.left - 7} y={y + 4} textAnchor="end" fill="#64748b" fontSize="10" className="svg-mono">
                  {Math.round((c / nSims) * 100)}%
                </text>
              </g>
            );
          })}

          {[0, 1, 2, 3, 4, 5].map((i) => {
            const v = minX + (xSpan * i) / 5;
            return (
              <text key={i} x={xScale(v)} y={H - 21} textAnchor="middle" fill="#64748b" fontSize="10" className="svg-mono">
                {fmtViews(v)}
              </text>
            );
          })}

          <text x={pad.left + innerW / 2} y={H - 4} textAnchor="middle" fill="#94a3b8" fontSize="10.5" fontWeight="600">
            Simulated Portfolio Views
          </text>

          {hist.map((bin, idx) => {
            const mid = (bin.from_views + bin.to_views) / 2;
            const x1 = xScale(bin.from_views);
            const x2 = xScale(bin.to_views);
            const bw = Math.max(3, x2 - x1 - 2.5);
            const y = yScale(bin.count);
            const bh = Math.max(0, pad.top + innerH - y);
            const fill =
              varVal !== undefined && mid < varVal
                ? "rgba(245, 158, 11, 0.78)"
                : targetVal !== undefined && mid >= targetVal
                  ? "rgba(16, 185, 129, 0.72)"
                  : "rgba(34, 211, 238, 0.56)";
            return (
              <rect
                key={`${bin.from_views}-${idx}`}
                x={x1 + 1.25}
                y={y}
                width={bw}
                height={bh}
                rx={3}
                fill={fill}
                className="cursor-pointer transition-opacity hover:opacity-100"
                onMouseEnter={() => setHovered({ bin, x: (x1 + x2) / 2, y })}
                onMouseLeave={() => setHovered(null)}
              />
            );
          })}

          {markerLayout.map((m) => {
            const tw = Math.max(66, m.label.length * 6.2 + 12);
            const px = Math.max(pad.left, Math.min(W - pad.right - tw, m.cx - tw / 2));
            const py = m.lane === 0 ? 5 : 21;
            return (
              <g key={m.label}>
                <line
                  x1={m.cx}
                  y1={pad.top - 2}
                  x2={m.cx}
                  y2={pad.top + innerH}
                  stroke={m.color}
                  strokeWidth={m.dash ? 1.6 : 2}
                  strokeDasharray={m.dash}
                />
                <rect x={px} y={py} width={tw} height={15} rx={4} fill="#090d16" stroke={m.color} strokeOpacity="0.8" />
                <text
                  x={px + tw / 2}
                  y={py + 10.5}
                  textAnchor="middle"
                  fill={m.color}
                  fontSize="9.2"
                  fontWeight="700"
                  className="svg-mono"
                >
                  {m.label}
                </text>
              </g>
            );
          })}
        </svg>

        {hovered ? (
          <div
            className="pointer-events-none absolute z-20 w-48 rounded-xl border border-slate-400/25 bg-[#090d16]/95 p-2.5 text-[11px] text-slate-300 shadow-2xl"
            style={{
              left: `${Math.min(64, Math.max(4, (hovered.x / W) * 100 - 10))}%`,
              top: `${Math.max(6, (hovered.y / H) * 100 - 24)}%`,
            }}
          >
            <div className="mb-1 font-mono font-semibold text-white tabular-nums">
              {fmtViews(hovered.bin.from_views)} – {fmtViews(hovered.bin.to_views)}
            </div>
            <div className="flex justify-between font-mono tabular-nums">
              <span className="text-slate-400">Runs</span>
              <span>{hovered.bin.count.toLocaleString("en-IN")}</span>
            </div>
            <div className="flex justify-between font-mono tabular-nums">
              <span className="text-slate-400">Share</span>
              <span>{((hovered.bin.count / nSims) * 100).toFixed(1)}%</span>
            </div>
          </div>
        ) : null}
      </div>

      {/* Stat legend rail */}
      <div className="grid grid-cols-5 gap-1.5">
        {[
          { label: "VaR 95%", val: fmtViews(monteCarlo.var_95_floor), dot: "bg-amber-400" },
          { label: "P10", val: fmtViews(monteCarlo.portfolio_p10), dot: "bg-slate-400" },
          { label: "P50", val: fmtViews(monteCarlo.portfolio_p50), dot: "bg-cyan-400" },
          { label: "P90", val: fmtViews(monteCarlo.portfolio_p90), dot: "bg-slate-400" },
          { label: "Target", val: fmtViews(monteCarlo.target_views), dot: "bg-emerald-400" },
        ].map((s) => (
          <div key={s.label} className="rounded-lg border border-slate-400/12 bg-[#090d16]/75 px-2 py-1.5">
            <div className="flex items-center gap-1.5 text-[10px] text-slate-400">
              <span className={`h-1.5 w-1.5 rounded-full ${s.dot}`} />
              <span>{s.label}</span>
            </div>
            <div className="mt-0.5 font-mono text-[12px] font-bold text-slate-100 tabular-nums">
              {s.val}
            </div>
          </div>
        ))}
      </div>
    </article>
  );
}
