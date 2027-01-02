"use client";

import { useState, useMemo } from "react";
import { ChevronDown, ChevronUp, ShieldAlert } from "lucide-react";
import type { CreatorRecord, PlanPick } from "@/lib/types";
import {
  auditToneClass,
  fmtINRCompact,
  fmtViews,
  formatNiche,
  formatToken,
  trendToneClass,
} from "@/lib/format";

interface AuditSectionProps {
  realityBoundary: string[];
  creators: CreatorRecord[];
  picks: PlanPick[];
  onInspect: (creatorId: string) => void;
  onPushback: (message: string) => void;
}

// Single source of truth: eval/v4_part2_results.json & eval/v4_part3_results.json
const PORTFOLIO_ROWS = [
  { comparison: "Full vs Most-Followed", n: "21", wtl: "21 / 0 / 0", medLift: "4.024× [2.133, 5.980]", worst: "1.275× (skincare_beauty / 10L)", p10: "1.566×", highlight: "win" },
  { comparison: "Full vs Greedy Med Views/Price", n: "21", wtl: "17 / 0 / 4", medLift: "1.059× [1.023, 1.166]", worst: "0.724× (skincare_beauty / 10L)", p10: "0.977×", highlight: "win" },
  { comparison: "ML+MILP (no A2/A3) vs Greedy", n: "21", wtl: "17 / 0 / 4", medLift: "1.096× [1.052, 1.246]", worst: "0.648× (skincare_beauty / 10L)", p10: "0.879×", highlight: "neutral" },
  { comparison: "Full vs ML+MILP (no A2/A3)", n: "21", wtl: "7 / 3 / 11", medLift: "0.982× [0.933, 1.021]", worst: "0.858× (fitness_nutrition / 6L)", p10: "0.911×", highlight: "loss" },
  { comparison: "Greedy Med VPP vs Most-Followed", n: "21", wtl: "20 / 0 / 1", medLift: "2.380× [2.013, 5.128]", worst: "0.866× (finance_student / 15L)", p10: "1.694×", highlight: "neutral" },
] as const;

const NICHE_ROWS = [
  { niche: "college_education", n: "1,410", creators: "47", modelMae: "0.8371", recMedMae: "0.8992", w2x: "54.82%", cov: "76.24%", hl: "12.34×" },
  { niche: "cooking_food", n: "1,527", creators: "52", modelMae: "0.9597", recMedMae: "1.0665", w2x: "50.23%", cov: "76.36%", hl: "16.38×" },
  { niche: "fashion_lifestyle", n: "1,822", creators: "57", modelMae: "0.9071", recMedMae: "0.9258", w2x: "54.67%", cov: "76.67%", hl: "12.45×" },
  { niche: "finance_student", n: "1,900", creators: "48", modelMae: "0.8250", recMedMae: "0.8709", w2x: "54.47%", cov: "79.84%", hl: "12.74×" },
  { niche: "fitness_nutrition", n: "1,574", creators: "55", modelMae: "0.8598", recMedMae: "0.9254", w2x: "52.54%", cov: "76.49%", hl: "12.49×" },
  { niche: "skincare_beauty", n: "1,500", creators: "56", modelMae: "0.8531", recMedMae: "0.9215", w2x: "53.80%", cov: "76.20%", hl: "11.98×" },
  { niche: "tech_gadgets", n: "2,340", creators: "56", modelMae: "0.8215", recMedMae: "0.8634", w2x: "53.16%", cov: "79.62%", hl: "14.13×" },
] as const;

const GEMINI_ROWS = [
  { model: "LightGBM + CQR (v4)", mae: "0.8424", mdape: "59.26%", w2x: "54.90%", cov: "78.80%", hl: "12.93×" },
  { model: "Recent Median (10)", mae: "0.9067", mdape: "62.68%", w2x: "51.60%", cov: "—", hl: "—" },
  { model: "Gemini (gemini-3.5-flash-lite)", mae: "0.9115", mdape: "65.37%", w2x: "51.20%", cov: "68.20%", hl: "8.39×" },
  { model: "Recent Average (10)", mae: "1.2136", mdape: "103.24%", w2x: "38.40%", cov: "—", hl: "—" },
] as const;

export function AuditSection({
  realityBoundary,
  creators,
  picks,
  onInspect,
  onPushback,
}: AuditSectionProps) {
  const [poolOpen, setPoolOpen] = useState(false);
  const [poolQuery, setPoolQuery] = useState("");
  const [poolFilter, setPoolFilter] = useState<"all" | "in_plan" | "unpicked">("all");

  const inPlanIds = useMemo(() => new Set(picks.map((p) => p.creator_id)), [picks]);
  const filteredPool = useMemo(() => {
    const q = poolQuery.trim().toLowerCase();
    return creators.filter((c) => {
      const inPlan = inPlanIds.has(c.creator_id);
      if (poolFilter === "in_plan" && !inPlan) return false;
      if (poolFilter === "unpicked" && inPlan) return false;
      if (!q) return true;
      return [c.creator_id, c.primary_niche, c.subscriber_tier, c.trend_stage, c.audit_status]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  }, [creators, inPlanIds, poolQuery, poolFilter]);

  return (
    <section id="audit" data-gsap-reveal className="flex flex-col gap-4">
      {/* v4 21-Run Portfolio Backtest Table */}
      <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-5 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
              v4 Locked Blind Holdout · Source: eval/v4_part3_results.json
            </div>
            <h2 className="text-[17px] font-semibold tracking-tight text-white">
              21-Run Portfolio Backtest (7 Niches × ₹6L / ₹10L / ₹15L)
            </h2>
            <p className="mt-1 text-[12px] text-slate-400">
              Window 2026-10-29 to 2026-12-23 (56 days), cap 40%, max 2 posts/creator, risk 0.35, silent = 0 views. Losses reported as-is.
            </p>
          </div>
          <span className="rounded-full border border-slate-400/15 bg-[#090d16] px-3 py-1 font-mono text-[11px] text-slate-300 tabular-nums">
            402 creators · 7 niches · SHA-256 locked
          </span>
        </div>

        <div className="overflow-x-auto rounded-xl border border-slate-400/12 bg-[#090d16]">
          <table className="w-full border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-slate-400/15 bg-[#0e1627] text-left text-[10px] font-bold uppercase tracking-wider text-slate-400">
                <th className="px-3 py-2.5">Comparison</th>
                <th className="px-2 py-2.5 text-right">Runs</th>
                <th className="px-3 py-2.5 text-right">W / T / L</th>
                <th className="px-3 py-2.5 text-right">Median Ratio [95% CI]</th>
                <th className="px-3 py-2.5 text-right">p10</th>
                <th className="px-3 py-2.5">Worst Case</th>
              </tr>
            </thead>
            <tbody>
              {PORTFOLIO_ROWS.map((r, i) => (
                <tr key={i} className="border-b border-slate-400/8 last:border-0">
                  <td className="whitespace-nowrap px-3 py-2 font-medium text-slate-100">{r.comparison}</td>
                  <td className="whitespace-nowrap px-2 py-2 text-right font-mono text-slate-400 tabular-nums">{r.n}</td>
                  <td
                    className={`whitespace-nowrap px-3 py-2 text-right font-mono font-semibold tabular-nums ${
                      r.highlight === "loss" ? "text-amber-200" : r.highlight === "win" ? "text-emerald-200" : "text-slate-100"
                    }`}
                  >
                    {r.wtl}
                  </td>
                  <td
                    className={`whitespace-nowrap px-3 py-2 text-right font-mono font-semibold tabular-nums ${
                      r.highlight === "loss" ? "text-amber-200" : "text-cyan-200"
                    }`}
                  >
                    {r.medLift}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 text-right font-mono text-slate-300 tabular-nums">{r.p10}</td>
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] text-slate-400 tabular-nums">{r.worst}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2.5 text-[11.5px] leading-relaxed text-slate-400">
          On raw realized views, Full System beats Most-Followed 21/0/0 (4.024×) and Greedy 17/0/4 (1.059×), while trailing ML+MILP alone (7/3/11, 0.982× median) because Agents 2 &amp; 3 penalize volatility/audit risk and topic trends rather than chasing raw median views.
        </p>
      </article>

      {/* Full Blind Holdout (12,073) + Gemini Matched (1,000) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-5 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
          <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
            Post-Level Blind Holdout · eval/v4_part2_results.json
          </div>
          <h3 className="mb-3 text-[16px] font-semibold text-white">
            Full Blind Holdout (n = 12,073 · 371 active creators)
          </h3>
          <div className="space-y-1.5 rounded-xl border border-slate-400/12 bg-[#090d16] p-3.5 text-[11.5px]">
            {[
              ["LightGBM+CQR Log-MAE", "0.8632 (RecMed 0.9192, RecAvg 1.1717)"],
              ["Bootstrap Model − RecMed (Log-MAE)", "-0.0560 [-0.0747, -0.0378] (100% better)"],
              ["MdAPE / Within 2×", "60.04% / 53.42% (RecMed 63.39% / 51.03%)"],
              ["80% CQR Coverage (Gate 3 BELOW 78%)", "77.57% (-0.43 pp vs 78%; raw 74.25%; target 78%–82%)"],
              ["Median H/L Width (Gate 4 IMPROVED)", "13.21× (vs v2 13.95×; hi/lo vol 20.66×/8.59×)"],
              ["Promotion Gates (1 / 2 / 3 / 4 / 5)", "PASS / PASS / BELOW 78% / IMPROVED / PASS"],
            ].map(([k, v]) => (
              <div key={k} className="flex flex-wrap justify-between gap-2 border-b border-dashed border-slate-400/10 pb-1 last:border-0 last:pb-0">
                <span className="text-slate-400">{k}</span>
                <span className={`font-mono font-semibold tabular-nums ${k.includes("BELOW 78%") ? "text-amber-200" : "text-slate-100"}`}>
                  {v}
                </span>
              </div>
            ))}
          </div>

          <div className="mt-3 overflow-x-auto rounded-xl border border-slate-400/12 bg-[#090d16]">
            <table className="w-full border-collapse text-[11px]">
              <thead>
                <tr className="border-b border-slate-400/15 bg-[#0e1627] text-left text-[9.5px] font-bold uppercase tracking-wider text-slate-400">
                  <th className="px-2.5 py-2">Niche (7/7 beat RecMed)</th>
                  <th className="px-2 py-2 text-right">n</th>
                  <th className="px-2 py-2 text-right">Model</th>
                  <th className="px-2 py-2 text-right">RecMed</th>
                  <th className="px-2 py-2 text-right">Cov</th>
                  <th className="px-2 py-2 text-right">H/L</th>
                </tr>
              </thead>
              <tbody>
                {NICHE_ROWS.map((nr) => (
                  <tr key={nr.niche} className="border-b border-slate-400/8 last:border-0 font-mono tabular-nums">
                    <td className="px-2.5 py-1.5 font-sans text-slate-200">{formatNiche(nr.niche)}</td>
                    <td className="px-2 py-1.5 text-right text-slate-400">{nr.n}</td>
                    <td className="px-2 py-1.5 text-right text-cyan-200">{nr.modelMae}</td>
                    <td className="px-2 py-1.5 text-right text-slate-400">{nr.recMedMae}</td>
                    <td className="px-2 py-1.5 text-right text-slate-200">{nr.cov}</td>
                    <td className="px-2 py-1.5 text-right text-slate-300">{nr.hl}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>

        <div className="flex flex-col gap-4">
          <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-5 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
              Matched Post-Level LLM Baseline · n = 1,000 (0 Failed)
            </div>
            <h3 className="mb-3 text-[16px] font-semibold text-white">
              LightGBM + CQR (v4) vs. Gemini vs. Baselines
            </h3>
            <div className="overflow-x-auto rounded-xl border border-slate-400/12 bg-[#090d16]">
              <table className="w-full border-collapse text-[11.5px]">
                <thead>
                  <tr className="border-b border-slate-400/15 bg-[#0e1627] text-left text-[9.5px] font-bold uppercase tracking-wider text-slate-400">
                    <th className="px-2.5 py-2">Predictor</th>
                    <th className="px-2 py-2 text-right">Log-MAE</th>
                    <th className="px-2 py-2 text-right">MdAPE</th>
                    <th className="px-2 py-2 text-right">≤2×</th>
                    <th className="px-2 py-2 text-right">Cov</th>
                    <th className="px-2 py-2 text-right">H/L</th>
                  </tr>
                </thead>
                <tbody>
                  {GEMINI_ROWS.map((gr) => (
                    <tr key={gr.model} className="border-b border-slate-400/8 last:border-0 font-mono tabular-nums">
                      <td className="px-2.5 py-2 font-sans text-slate-100">{gr.model}</td>
                      <td className="px-2 py-2 text-right text-cyan-200">{gr.mae}</td>
                      <td className="px-2 py-2 text-right text-slate-200">{gr.mdape}</td>
                      <td className="px-2 py-2 text-right text-slate-200">{gr.w2x}</td>
                      <td className="px-2 py-2 text-right text-slate-300">{gr.cov}</td>
                      <td className="px-2 py-2 text-right text-slate-300">{gr.hl}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-[11px] text-slate-400">
              Bootstrap Model − Gemini (296 creators, 10,000 draws, seed 42): Log-MAE <strong className="font-mono text-emerald-200">-0.0691 [-0.0972, -0.0418]</strong>, Within 2× <strong className="font-mono text-emerald-200">+3.70 pp</strong>, IS_log1p <strong className="font-mono text-emerald-200">-0.4160</strong>.
            </p>
          </article>

          <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-5 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
              Zero-Title Agents Diagnostics · eval/v4_part3_results.json
            </div>
            <h3 className="mb-3 text-[15px] font-semibold text-white">
              Campaign Auditor Stress Test &amp; Trend Scout Hit Rate
            </h3>
            <div className="space-y-1.5 rounded-xl border border-slate-400/12 bg-[#090d16] p-3 text-[11.5px]">
              {[
                ["Audited (0 raw titles read)", "402 (158 clean · 244 flagged · 85 pilot-capped)"],
                ["Synthetic Fraud (32 injected, seed 42)", "Prec 100.00% · Rec 28.12% · F1 43.90%"],
                ["By Attack Pattern", "Spike 72.73% · Bot 0.00% · Gradual 10.00%"],
                ["Avg Fraud Spend % (21 runs)", "Full 28.19% vs Greedy 29.30% (-1.11 pp)"],
                ["Trend Scout (11 Growing / 5 Stable / 4 Fading)", "Pairwise 42/44 (95.45%) · 1.962× rel [1.403, 3.411]"],
                ["Trend Pre→Holdout / >1× Niche", "1.252× [0.927, 1.589] · 36.36% > 1.0×"],
              ].map(([k, v]) => (
                <div key={k} className="flex flex-wrap justify-between gap-2 border-b border-dashed border-slate-400/10 pb-1 last:border-0 last:pb-0">
                  <span className="text-slate-400">{k}</span>
                  <span className="font-mono text-slate-100 tabular-nums">{v}</span>
                </div>
              ))}
            </div>
          </article>
        </div>
      </div>

      {/* Reality Boundary */}
      <article className="rounded-2xl border border-amber-400/25 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-5 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]">
        <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-widest text-amber-300">
          <ShieldAlert className="h-3.5 w-3.5" />
          <span>Snapshot Limitations &amp; Epistemic Honesty (v4)</span>
        </div>
        <h3 className="mb-3 text-[16px] font-semibold text-white">Reality Boundary</h3>
        <ul className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
          {realityBoundary.map((item, idx) => (
            <li
              key={idx}
              className="rounded-xl border border-slate-400/12 border-l-2 border-l-amber-400/75 bg-[#090d16]/85 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-slate-200"
            >
              {item}
            </li>
          ))}
        </ul>
      </article>

      {/* Expandable Creator Universe */}
      <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
              Candidate Pool (Zero-Title v4)
            </div>
            <h3 className="flex items-center gap-2 text-[16px] font-semibold text-white">
              <span>Creator Universe</span>
              <span className="rounded-full border border-slate-400/18 bg-slate-800/70 px-2 py-0.5 font-mono text-[11px] text-slate-200 tabular-nums">
                {creators.length}
              </span>
            </h3>
          </div>
          <button
            type="button"
            onClick={() => setPoolOpen((v) => !v)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-400/20 bg-[#101726] px-3 py-1.5 text-[12px] font-semibold text-slate-100 hover:border-slate-400/40"
          >
            <span>{poolOpen ? "Hide Pool" : "Browse Pool"}</span>
            {poolOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        </div>

        {poolOpen ? (
          <div className="mt-3 space-y-3 border-t border-slate-400/12 pt-3">
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="search"
                value={poolQuery}
                onChange={(e) => setPoolQuery(e.target.value)}
                placeholder="Search ID, niche, trend, audit…"
                className="min-w-[200px] flex-1 rounded-lg border border-slate-400/15 bg-[#090d16] px-3 py-1.5 text-[12.5px] text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/45 focus:outline-none"
              />
              {(["all", "in_plan", "unpicked"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setPoolFilter(f)}
                  className={`cursor-pointer rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                    poolFilter === f
                      ? "border-cyan-400/40 bg-cyan-400/14 text-cyan-200"
                      : "border-slate-400/15 bg-[#090d16] text-slate-400 hover:text-white"
                  }`}
                >
                  {f === "all" ? "All" : f === "in_plan" ? "In Plan" : "Unpicked"}
                </button>
              ))}
            </div>
            <div className="max-h-[380px] overflow-auto rounded-xl border border-slate-400/12 bg-[#090d16]">
              <table className="w-full border-collapse text-[11.5px]">
                <thead>
                  <tr className="sticky top-0 border-b border-slate-400/15 bg-[#0e1627] text-left text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    <th className="px-3 py-2">Creator</th>
                    <th className="px-2 py-2">Status</th>
                    <th className="px-2 py-2">Niche / Tier</th>
                    <th className="px-2 py-2 text-right">Sim Price</th>
                    <th className="px-2 py-2 text-right">Pred Q50</th>
                    <th className="px-2 py-2">Trend</th>
                    <th className="px-2 py-2 text-right">Trust</th>
                    <th className="px-2 py-2">Audit</th>
                    <th className="px-3 py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPool.map((c) => {
                    const inPlan = inPlanIds.has(c.creator_id);
                    return (
                      <tr
                        key={c.creator_id}
                        onClick={() => onInspect(c.creator_id)}
                        className="cursor-pointer border-b border-slate-400/8 last:border-0 hover:bg-cyan-400/6"
                      >
                        <td className="px-3 py-2 font-mono font-bold text-white">{c.creator_id}</td>
                        <td className="px-2 py-2">
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                              inPlan
                                ? "border-emerald-400/40 bg-emerald-400/12 text-emerald-200"
                                : "border-slate-400/20 text-slate-400"
                            }`}
                          >
                            {inPlan ? "In Plan" : "Unpicked"}
                          </span>
                        </td>
                        <td className="px-2 py-2 text-slate-200">
                          {formatNiche(c.primary_niche)}{" "}
                          <span className="capitalize text-slate-500">· {c.subscriber_tier}</span>
                        </td>
                        <td className="px-2 py-2 text-right font-mono text-slate-200 tabular-nums">
                          {fmtINRCompact(c.simulated_price_inr ?? c.unit_price_inr)}
                        </td>
                        <td className="px-2 py-2 text-right font-mono text-cyan-200 tabular-nums">
                          {fmtViews(c.pred_views_q50)}
                        </td>
                        <td className="px-2 py-2">
                          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${trendToneClass(c.trend_stage)}`}>
                            {formatToken(c.trend_stage)}
                          </span>
                        </td>
                        <td className="px-2 py-2 text-right font-mono text-slate-200 tabular-nums">
                          {c.trust_factor.toFixed(2)}
                        </td>
                        <td className="px-2 py-2">
                          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${auditToneClass(c.audit_status, c.audit_flags)}`}>
                            {formatToken(c.audit_status)}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              if (inPlan) onInspect(c.creator_id);
                              else onPushback(`Why not ${c.creator_id}?`);
                            }}
                            className="cursor-pointer rounded-md border border-slate-400/20 px-2 py-0.5 text-[10.5px] font-medium text-slate-200 hover:border-cyan-400/50 hover:text-cyan-200"
                          >
                            {inPlan ? "Inspect" : "Why not?"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </article>
    </section>
  );
}
