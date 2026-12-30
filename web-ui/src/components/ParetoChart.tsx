"use client";

import { useState, useMemo } from "react";
import type { ParetoPoint } from "@/lib/types";
import { fmtINRCompact, fmtViews } from "@/lib/format";

interface ParetoChartProps {
  frontier: ParetoPoint[];
  activeRisk: number;
  onSelectRisk: (riskAversion: number) => void;
}

type ParetoAxisMode = "floor" | "risk";

export function ParetoChart({ frontier, activeRisk, onSelectRisk }: ParetoChartProps) {
  const [mode, setMode] = useState<ParetoAxisMode>("floor");
  const [hovered, setHovered] = useState<{ pt: ParetoPoint; x: number; y: number } | null>(null);

  const activePoint = useMemo(() => {
    if (!frontier.length) return null;
    return frontier.reduce((best, p) =>
      Math.abs(p.risk_aversion - activeRisk) < Math.abs(best.risk_aversion - activeRisk) ? p : best
    );
  }, [frontier, activeRisk]);

  const W = 640;
  const H = 276;
  const pad = { top: 24, right: 26, bottom: 44, left: 60 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const sortedPts = useMemo(
    () =>
      [...frontier].sort((a, b) =>
        mode === "floor"
          ? a.expected_views_low80 - b.expected_views_low80
          : a.risk_aversion - b.risk_aversion
      ),
    [frontier, mode]
  );

  if (!sortedPts.length) {
    return (
      <article className="flex flex-col gap-3 rounded-2xl border border-slate-400/14 bg-[#0e1524]/95 p-4 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
        <div className="text-[11px] font-bold uppercase tracking-widest text-cyan-400">
          Optimization Manifold
        </div>
        <h2 className="text-[16px] font-semibold text-slate-100">
          7-Point Pareto Efficient Frontier
        </h2>
        <div className="flex h-[260px] items-center justify-center rounded-xl border border-slate-400/12 bg-[#090d16] text-[12.5px] text-slate-500">
          Waiting for Pareto frontier data…
        </div>
      </article>
    );
  }

  const getX = (p: ParetoPoint) =>
    mode === "floor" ? p.expected_views_low80 : p.risk_aversion;

  const xVals = sortedPts.map(getX);
  let xMin = Math.min(...xVals);
  let xMax = Math.max(...xVals);
  if (xMin === xMax) {
    xMin = xMin * 0.9;
    xMax = xMax * 1.1 || 1;
  } else {
    const xp = (xMax - xMin) * 0.08;
    xMin = Math.max(0, xMin - xp);
    xMax += xp;
  }

  const yMinRaw = Math.min(...sortedPts.map((p) => p.expected_views_low80));
  const yMaxRaw = Math.max(...sortedPts.map((p) => p.expected_views_high80));
  const ySpan = Math.max(1, yMaxRaw - yMinRaw);
  const yMin = Math.max(0, yMinRaw - ySpan * 0.08);
  const yMax = yMaxRaw + ySpan * 0.08;

  const xScale = (v: number) => pad.left + ((v - xMin) / Math.max(1e-9, xMax - xMin)) * innerW;
  const yScale = (v: number) => pad.top + innerH - ((v - yMin) / Math.max(1e-9, yMax - yMin)) * innerH;

  const upperPath = sortedPts
    .map((p, i) => `${i === 0 ? "M" : "L"}${xScale(getX(p)).toFixed(1)},${yScale(p.expected_views_high80).toFixed(1)}`)
    .join(" ");
  const lowerRev = [...sortedPts]
    .reverse()
    .map((p) => `L${xScale(getX(p)).toFixed(1)},${yScale(p.expected_views_low80).toFixed(1)}`)
    .join(" ");
  const q50Line = sortedPts
    .map((p, i) => `${i === 0 ? "M" : "L"}${xScale(getX(p)).toFixed(1)},${yScale(p.expected_views_q50).toFixed(1)}`)
    .join(" ");
  const lowLine = sortedPts
    .map((p, i) => `${i === 0 ? "M" : "L"}${xScale(getX(p)).toFixed(1)},${yScale(p.expected_views_low80).toFixed(1)}`)
    .join(" ");

  // Deduplicated X ticks
  const xTicks: Array<{ px: number; label: string }> = [];
  sortedPts.forEach((p, idx) => {
    const px = xScale(getX(p));
    const label = mode === "floor" ? fmtViews(p.expected_views_low80) : `λ ${p.risk_aversion.toFixed(2)}`;
    if (xTicks.some((t) => t.label === label || Math.abs(px - t.px) < 52)) {
      if (idx === sortedPts.length - 1 && xTicks.length && xTicks[xTicks.length - 1].label !== label) {
        xTicks[xTicks.length - 1] = { px, label };
      }
      return;
    }
    xTicks.push({ px, label });
  });

  return (
    <article className="flex flex-col gap-3 rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
            Optimization Manifold
          </div>
          <h2 className="text-[16px] font-semibold tracking-tight text-slate-50">
            7-Point Pareto Efficient Frontier
          </h2>
          <p className="mt-0.5 text-[12px] text-slate-400">
            Click any point to shift <code className="rounded bg-cyan-400/10 px-1 py-0.5 font-mono text-[11px] text-cyan-200">risk_aversion</code> and re-solve <code className="rounded bg-cyan-400/10 px-1 py-0.5 font-mono text-[11px] text-cyan-200">/api/plan</code>.
          </p>
        </div>
        <div className="inline-flex rounded-xl border border-slate-400/15 bg-[#090d16] p-0.5">
          {(
            [
              { id: "floor", label: "vs 80% Floor" },
              { id: "risk", label: "vs Risk λ" },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setMode(tab.id)}
              className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11.5px] font-semibold transition-colors ${
                mode === tab.id
                  ? "border border-cyan-400/35 bg-cyan-400/15 text-cyan-100"
                  : "border border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      <div className="relative rounded-xl border border-slate-400/12 bg-[#090d16] p-2">
        <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full overflow-visible" role="img" aria-label="Pareto Efficient Frontier chart">
          <defs>
            <linearGradient id="paretoRibbon" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#10b981" stopOpacity="0.04" />
            </linearGradient>
          </defs>

          {[0, 1, 2, 3, 4].map((i) => {
            const val = yMin + ((yMax - yMin) * i) / 4;
            const y = yScale(val);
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
                <text
                  x={pad.left - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="#64748b"
                  fontSize="10"
                  className="svg-mono"
                >
                  {fmtViews(val)}
                </text>
              </g>
            );
          })}

          {xTicks.map((t, i) => (
            <text
              key={`${t.label}-${i}`}
              x={t.px}
              y={H - 22}
              textAnchor="middle"
              fill="#64748b"
              fontSize="10"
              className="svg-mono"
            >
              {t.label}
            </text>
          ))}

          <text x={pad.left + innerW / 2} y={H - 4} textAnchor="middle" fill="#94a3b8" fontSize="10.5" fontWeight="600">
            {mode === "floor" ? "Estimated 80% CQR Lower Bound (Low80)" : "Risk Aversion (λ)"}
          </text>

          <path d={`${upperPath} ${lowerRev} Z`} fill="url(#paretoRibbon)" />
          <path d={lowLine} fill="none" stroke="rgba(245,158,11,0.48)" strokeWidth="1.3" strokeDasharray="4 4" />
          <path d={q50Line} fill="none" stroke="#22d3ee" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />

          {sortedPts.map((pt) => {
            const cx = xScale(getX(pt));
            const cy = yScale(pt.expected_views_q50);
            const isActive = activePoint?.risk_aversion === pt.risk_aversion;
            return (
              <g
                key={`${pt.risk_aversion}-${pt.label}`}
                role="button"
                tabIndex={0}
                className="cursor-pointer outline-none"
                aria-label={`${pt.label} lambda ${pt.risk_aversion.toFixed(2)} Q50 ${fmtViews(pt.expected_views_q50)}`}
                onMouseEnter={() => setHovered({ pt, x: cx, y: cy })}
                onMouseLeave={() => setHovered(null)}
                onFocus={() => setHovered({ pt, x: cx, y: cy })}
                onBlur={() => setHovered(null)}
                onClick={() => onSelectRisk(pt.risk_aversion)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectRisk(pt.risk_aversion);
                  }
                }}
              >
                <circle cx={cx} cy={cy} r={16} fill="transparent" />
                {isActive ? (
                  <circle
                    cx={cx}
                    cy={cy}
                    r={8}
                    fill="none"
                    stroke="#22d3ee"
                    strokeWidth={1.6}
                    className="pareto-pulse-ring"
                  />
                ) : null}
                <circle
                  cx={cx}
                  cy={cy}
                  r={isActive ? 7 : pt.is_distinct ? 5.5 : 4.2}
                  fill={isActive ? "#22d3ee" : "#090d16"}
                  stroke={isActive ? "#ecfeff" : pt.is_distinct ? "#22d3ee" : "#64748b"}
                  strokeWidth={isActive ? 2.4 : pt.is_distinct ? 2 : 1.5}
                  strokeDasharray={pt.is_distinct ? undefined : "2 2"}
                />
              </g>
            );
          })}
        </svg>

        {hovered ? (
          <div
            className="pointer-events-none absolute z-20 w-56 rounded-xl border border-slate-400/25 bg-[#090d16]/95 p-2.5 text-[11px] text-slate-300 shadow-2xl"
            style={{
              left: `${Math.min(62, Math.max(2, (hovered.x / W) * 100 - 12))}%`,
              top: `${Math.max(4, (hovered.y / H) * 100 - 38)}%`,
            }}
          >
            <div className="mb-1 flex items-center justify-between font-semibold text-white">
              <span>{hovered.pt.label}</span>
              <span className={hovered.pt.is_distinct ? "text-cyan-300" : "text-slate-400"}>
                {hovered.pt.is_distinct ? "Distinct" : "Tied"}
              </span>
            </div>
            <div className="flex justify-between font-mono tabular-nums">
              <span className="text-slate-400">Risk λ</span>
              <span>{hovered.pt.risk_aversion.toFixed(2)}</span>
            </div>
            <div className="flex justify-between font-mono tabular-nums">
              <span className="text-slate-400">Q50</span>
              <span className="text-cyan-200">{fmtViews(hovered.pt.expected_views_q50)}</span>
            </div>
            <div className="flex justify-between font-mono tabular-nums">
              <span className="text-slate-400">80% Band</span>
              <span>
                {fmtViews(hovered.pt.expected_views_low80)}–{fmtViews(hovered.pt.expected_views_high80)}
              </span>
            </div>
            <div className="flex justify-between font-mono tabular-nums">
              <span className="text-slate-400">Spend</span>
              <span>{fmtINRCompact(hovered.pt.spent_inr)}</span>
            </div>
            <div className="mt-1 text-[10px] text-slate-400">
              Picks: <span className="font-mono text-slate-200">{hovered.pt.picks_ids.join(", ")}</span>
            </div>
          </div>
        ) : null}
      </div>

      {/* 7-point quick selector rail */}
      <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
        {frontier.map((pt) => {
          const isActive = activePoint?.risk_aversion === pt.risk_aversion;
          return (
            <button
              key={pt.risk_aversion}
              type="button"
              onClick={() => onSelectRisk(pt.risk_aversion)}
              className={`flex cursor-pointer flex-col items-center gap-0.5 rounded-lg border px-1.5 py-1.5 transition-all hover:-translate-y-0.5 ${
                isActive
                  ? "border-cyan-400/50 bg-cyan-400/14 text-white"
                  : pt.is_distinct
                    ? "border-slate-400/14 bg-[#090d16]/75 text-slate-400 hover:border-slate-400/30 hover:text-slate-100"
                    : "border-dashed border-slate-400/20 bg-[#090d16]/55 text-slate-500 hover:text-slate-200"
              }`}
              title={`${pt.label} · λ=${pt.risk_aversion.toFixed(2)} · Q50 ${fmtViews(pt.expected_views_q50)}`}
            >
              <span className="max-w-full truncate text-[9.5px] font-semibold">{pt.label}</span>
              <span className={`font-mono text-[10.5px] font-bold tabular-nums ${isActive ? "text-cyan-300" : "text-slate-200"}`}>
                {fmtViews(pt.expected_views_q50)}
              </span>
            </button>
          );
        })}
      </div>
    </article>
  );
}
