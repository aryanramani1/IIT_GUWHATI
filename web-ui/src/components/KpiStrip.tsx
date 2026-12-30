"use client";

import { useEffect, useRef } from "react";
import gsap from "gsap";
import type { CampaignPlan, MonteCarloResult } from "@/lib/types";
import { fmtINRCompact, fmtViews } from "@/lib/format";

interface KpiStripProps {
  plan?: CampaignPlan;
  monteCarlo?: MonteCarloResult;
  solveMs?: number | null;
  updating: boolean;
  budgetAssumed?: boolean;
}

export function KpiStrip({ plan, monteCarlo, solveMs, updating, budgetAssumed }: KpiStripProps) {
  const q50Ref = useRef<HTMLDivElement>(null);
  const varRef = useRef<HTMLDivElement>(null);
  const probRef = useRef<HTMLDivElement>(null);
  const spentRef = useRef<HTMLDivElement>(null);
  const prevVals = useRef({ q50: 0, var95: 0, prob: 0, spent: 0 });

  useEffect(() => {
    if (!plan) return;
    const targets = {
      q50: plan.expected_views_q50 ?? 0,
      var95: monteCarlo?.var_95_floor ?? 0,
      prob: monteCarlo?.target_hit_prob_pct ?? 0,
      spent: plan.spent_inr ?? 0,
    };

    const proxy = { ...prevVals.current };
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: reduce)", () => {
        if (q50Ref.current) q50Ref.current.textContent = fmtViews(targets.q50);
        if (varRef.current) varRef.current.textContent = fmtViews(targets.var95);
        if (probRef.current) probRef.current.textContent = `${targets.prob.toFixed(1)}%`;
        if (spentRef.current) spentRef.current.textContent = fmtINRCompact(targets.spent);
        prevVals.current = targets;
      });
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.to(proxy, {
          ...targets,
          duration: 0.55,
          ease: "power3.out",
          onUpdate: () => {
            if (q50Ref.current) q50Ref.current.textContent = fmtViews(proxy.q50);
            if (varRef.current) varRef.current.textContent = fmtViews(proxy.var95);
            if (probRef.current) probRef.current.textContent = `${proxy.prob.toFixed(1)}%`;
            if (spentRef.current) spentRef.current.textContent = fmtINRCompact(proxy.spent);
          },
          onComplete: () => {
            prevVals.current = targets;
          },
        });
      });
    });
    return () => ctx.revert();
  }, [plan, monteCarlo]);

  const low = plan?.expected_views_low80 ?? 0;
  const q50 = plan?.expected_views_q50 ?? 0;
  const high = plan?.expected_views_high80 ?? 0;
  const span = Math.max(1, high - low);
  const axisMin = Math.max(0, low - span * 0.18);
  const axisMax = high + span * 0.18;
  const denom = Math.max(1, axisMax - axisMin);
  const bandLeft = Math.max(0, Math.min(92, ((low - axisMin) / denom) * 100));
  const bandRight = Math.max(0, Math.min(92, 100 - ((high - axisMin) / denom) * 100));
  const qTick = Math.max(2, Math.min(98, ((q50 - axisMin) / denom) * 100));

  const prob = monteCarlo?.target_hit_prob_pct ?? 0;
  const circ = 2 * Math.PI * 24;
  const arcOffset = circ * (1 - Math.max(0, Math.min(100, prob)) / 100);
  const arcColor = prob >= 70 ? "#10b981" : prob >= 45 ? "#22d3ee" : "#f59e0b";

  const utilRatio = plan && plan.budget_inr > 0 ? Math.min(1, plan.spent_inr / plan.budget_inr) : 0;

  return (
    <section
      data-gsap-reveal
      aria-label="Portfolio KPI telemetry"
      className={`grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4 transition-opacity ${
        updating ? "opacity-75" : "opacity-100"
      }`}
    >
      {/* Expected Reach Q50 */}
      <article className="relative overflow-hidden rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#101726]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_40px_-28px_rgba(0,0,0,0.9)]">
        <div className="pointer-events-none absolute inset-x-4 top-0 h-px bg-gradient-to-r from-transparent via-cyan-400/70 to-transparent" />
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Expected Reach Q50
          </span>
          <span className="rounded-full border border-slate-400/15 bg-slate-800/70 px-2 py-0.5 font-mono text-[10.5px] text-slate-200 tabular-nums">
            {plan ? `₹${plan.effective_cpm_inr_simulated.toFixed(1)} CPM` : "— CPM"}
          </span>
        </div>
        <div
          ref={q50Ref}
          className="mt-2 font-mono text-[29px] font-bold leading-none tracking-tight text-cyan-50 tabular-nums"
        >
          {plan ? fmtViews(plan.expected_views_q50) : "—"}
        </div>
        <div className="mt-3.5 space-y-1.5">
          <div className="relative h-1.5 overflow-hidden rounded-full bg-slate-400/15">
            <div
              className="absolute inset-y-0 rounded-full bg-gradient-to-r from-cyan-400/40 via-cyan-400/90 to-emerald-400/60 transition-all duration-500"
              style={{ left: `${bandLeft}%`, right: `${bandRight}%` }}
            />
            <div
              className="absolute inset-y-0 w-0.5 bg-white shadow-[0_0_8px_#22d3ee]"
              style={{ left: `${qTick}%` }}
            />
          </div>
          <div className="flex justify-between font-mono text-[10px] text-slate-400 tabular-nums">
            <span>L80 {plan ? fmtViews(low) : "—"}</span>
            <span>80% CQR</span>
            <span>H80 {plan ? fmtViews(high) : "—"}</span>
          </div>
        </div>
      </article>

      {/* VaR 95% Worst-Case Floor */}
      <article className="relative overflow-hidden rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#101726]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_40px_-28px_rgba(0,0,0,0.9)]">
        <div className="pointer-events-none absolute inset-x-4 top-0 h-px bg-gradient-to-r from-transparent via-amber-400/70 to-transparent" />
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Simulated P5 (VaR 95%)
          </span>
          <span className="rounded-full border border-slate-400/15 bg-slate-800/70 px-2 py-0.5 font-mono text-[10.5px] text-slate-200 tabular-nums">
            {monteCarlo?.market_correlation !== undefined
              ? `ρ ${monteCarlo.market_correlation.toFixed(2)}`
              : "ρ —"}
          </span>
        </div>
        <div
          ref={varRef}
          className="mt-2 font-mono text-[29px] font-bold leading-none tracking-tight text-amber-100 tabular-nums"
        >
          {monteCarlo?.var_95_floor !== undefined ? fmtViews(monteCarlo.var_95_floor) : "—"}
        </div>
        <p className="mt-3.5 font-mono text-[11px] text-slate-400 tabular-nums">
          {monteCarlo
            ? `P10 ${fmtViews(monteCarlo.portfolio_p10)} · P50 ${fmtViews(monteCarlo.portfolio_p50)} · P90 ${fmtViews(monteCarlo.portfolio_p90)}`
            : "Awaiting Monte Carlo simulation"}
        </p>
      </article>

      {/* Target-Hit Probability */}
      <article className="relative overflow-hidden rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#101726]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_40px_-28px_rgba(0,0,0,0.9)]">
        <div className="pointer-events-none absolute inset-x-4 top-0 h-px bg-gradient-to-r from-transparent via-emerald-400/70 to-transparent" />
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Target-Hit Probability
          </span>
          <span className="rounded-full border border-slate-400/15 bg-slate-800/70 px-2 py-0.5 font-mono text-[10.5px] text-slate-200 tabular-nums">
            {monteCarlo?.target_views ? `≥ ${fmtViews(monteCarlo.target_views)}` : "Auto Target"}
          </span>
        </div>
        <div className="mt-1.5 flex items-center justify-between gap-3">
          <div>
            <div
              ref={probRef}
              className="font-mono text-[29px] font-bold leading-none tracking-tight text-emerald-100 tabular-nums"
            >
              {monteCarlo ? `${prob.toFixed(1)}%` : "—"}
            </div>
            <p className="mt-2 font-mono text-[11px] text-slate-400 tabular-nums">
              {(monteCarlo?.n_sims ?? 2000).toLocaleString("en-IN")} correlated draws
            </p>
          </div>
          <svg viewBox="0 0 60 60" className="h-12 w-12 shrink-0 -rotate-90" aria-hidden="true">
            <circle cx="30" cy="30" r="24" fill="none" stroke="rgba(148,163,184,0.16)" strokeWidth="5" />
            <circle
              cx="30"
              cy="30"
              r="24"
              fill="none"
              stroke={arcColor}
              strokeWidth="5"
              strokeLinecap="round"
              strokeDasharray={circ}
              strokeDashoffset={arcOffset}
              className="transition-all duration-500"
            />
          </svg>
        </div>
      </article>

      {/* Budget Allocated + MILP Solve ms */}
      <article className="relative overflow-hidden rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#101726]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_40px_-28px_rgba(0,0,0,0.9)]">
        <div className="pointer-events-none absolute inset-x-4 top-0 h-px bg-gradient-to-r from-transparent via-slate-300/40 to-transparent" />
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Budget Allocated
          </span>
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/35 bg-emerald-400/10 px-2 py-0.5 font-mono text-[10.5px] font-semibold text-emerald-200 tabular-nums">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            {solveMs !== null && solveMs !== undefined ? `${solveMs.toFixed(1)} ms` : "— ms"}
          </span>
        </div>
        <div
          ref={spentRef}
          className="mt-2 font-mono text-[29px] font-bold leading-none tracking-tight text-slate-50 tabular-nums"
        >
          {plan ? fmtINRCompact(plan.spent_inr) : "—"}
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-400/15">
          <div
            className="h-full origin-left bg-gradient-to-r from-cyan-400 to-emerald-400 transition-transform duration-500"
            style={{ transform: `scaleX(${utilRatio.toFixed(4)})` }}
          />
        </div>
        <p className="mt-2 font-mono text-[11px] leading-snug text-slate-400 tabular-nums">
          {plan ? (
            <>
              of {fmtINRCompact(plan.budget_inr)}{" "}
              {budgetAssumed ? (
                <span className="rounded border border-amber-400/40 bg-amber-500/15 px-1 py-0.5 text-[9.5px] font-semibold uppercase text-amber-200">
                  assumed
                </span>
              ) : null}{" "}
              ({fmtINRCompact(plan.unspent_inr)} left)
              <br />
              {plan.creators_backed} creators · {plan.total_posts} posts · Util{" "}
              {plan.objective_utility.toFixed(1)}
            </>
          ) : (
            "Awaiting MILP optimization"
          )}
        </p>
      </article>
    </section>
  );
}
