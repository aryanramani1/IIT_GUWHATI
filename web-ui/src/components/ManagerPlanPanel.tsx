"use client";

import { AlertCircle, AlertTriangle, CheckCircle2, Download, ShieldAlert, Scale, Undo2, Users } from "lucide-react";
import type { CampaignPlan, MonteCarloResult, PlanSummary } from "@/lib/types";
import { fmtINRExact, fmtViews, formatNiche } from "@/lib/format";

interface ManagerPlanPanelProps {
  plan?: CampaignPlan;
  monteCarlo?: MonteCarloResult;
  planSummary?: PlanSummary;
  activeRisk: number;
  budgetAssumed: boolean;
  approvedAt: string | null;
  approvalClearedNotice: boolean;
  goalText: string;
  busy: boolean;
  onSelectRisk: (risk: number) => void;
  onApprove: () => void;
  onDownloadApproval: () => void;
  onInspect: (creatorId: string) => void;
  onRemoveCreator: (creatorId: string) => void;
  onUndoOverride: (creatorId: string) => void;
}

const RISK_CHOICES = [
  { value: 0.0, label: "Most upside" },
  { value: 0.15, label: "Growth" },
  { value: 0.35, label: "Balanced" },
  { value: 0.5, label: "Cautious" },
  { value: 0.65, label: "Safer" },
  { value: 0.85, label: "Defensive" },
  { value: 1.0, label: "Strictest floor" },
];

function confidenceClass(level?: string): string {
  if (level === "Higher") return "border-emerald-400/40 bg-emerald-500/12 text-emerald-200";
  if (level === "Moderate") return "border-amber-400/40 bg-amber-500/12 text-amber-200";
  return "border-rose-400/40 bg-rose-500/12 text-rose-200";
}

export function ManagerPlanPanel({
  plan,
  monteCarlo,
  planSummary,
  activeRisk,
  budgetAssumed,
  approvedAt,
  approvalClearedNotice,
  goalText,
  busy,
  onSelectRisk,
  onApprove,
  onDownloadApproval,
  onInspect,
  onRemoveCreator,
  onUndoOverride,
}: ManagerPlanPanelProps) {
  if (!plan) {
    return (
      <section id="summary" className="rounded-2xl border border-slate-400/14 bg-[#0e1524]/90 p-6 text-center text-[13px] text-slate-400">
        Enter a campaign goal above to build a recommended creator plan.
      </section>
    );
  }

  const hasUserTarget = Boolean(planSummary?.has_user_target && monteCarlo?.target_views && monteCarlo.target_views > 0);
  const targetViews = hasUserTarget ? (monteCarlo?.target_views ?? 0) : 0;
  const hitProb = hasUserTarget ? (monteCarlo?.target_hit_prob_pct ?? 0) : 0;
  const lowEffWarnings = planSummary?.low_efficiency_warnings ?? [];
  const activeOverrides = planSummary?.active_overrides ?? [];
  const categoriesUsed = planSummary?.categories_used ?? ["All 7 categories"];
  const allSameRisk = Boolean(planSummary?.all_risk_options_same_plan);
  const distinctCount = planSummary?.distinct_risk_plan_count ?? 1;
  const totalRiskCount = planSummary?.total_risk_options ?? 7;
  const utilPct = plan.budget_inr > 0 ? Math.min(100, Math.round((plan.spent_inr / plan.budget_inr) * 100)) : 0;

  return (
    <div id="summary" className="flex flex-col gap-4">
      {/* Categories Used + Approval Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cyan-400/25 bg-[#0e1524]/95 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-slate-200">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
            Categories used
          </span>
          {categoriesUsed.map((cat) => (
            <span
              key={cat}
              className="rounded-full border border-cyan-400/35 bg-cyan-400/10 px-2.5 py-0.5 text-[12px] font-semibold text-cyan-100"
            >
              {cat}
            </span>
          ))}
          {planSummary && planSummary.excluded_by_brand_fit_count > 0 ? (
            <span className="text-[11.5px] text-slate-400">
              ({planSummary.excluded_by_brand_fit_count} off-category creators excluded)
            </span>
          ) : null}
          {planSummary?.niche_weight_note ? (
            <span className="text-[11px] text-amber-200/90" title={planSummary.niche_weight_note}>
              · Multi-category legacy weight caveat (see Technical details)
            </span>
          ) : null}
        </div>

        <div className="flex items-center gap-2">
          {approvedAt ? (
            <button
              type="button"
              onClick={onDownloadApproval}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-emerald-400/45 bg-emerald-500/20 px-3.5 py-2 text-[12.5px] font-semibold text-emerald-100 hover:bg-emerald-500/30"
            >
              <Download className="h-4 w-4" />
              <span>Download summary</span>
            </button>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={onApprove}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-emerald-400 px-4 py-2 text-[12.5px] font-semibold text-[#041b12] transition-colors hover:bg-emerald-300 disabled:opacity-50"
            >
              <CheckCircle2 className="h-4 w-4" />
              <span>Approve plan</span>
            </button>
          )}
        </div>
      </div>

      {/* Approval Removed Notice */}
      {approvalClearedNotice && !approvedAt ? (
        <div
          role="status"
          className="flex items-center gap-2 rounded-xl border border-amber-400/35 bg-amber-500/10 px-3.5 py-2 text-[12.5px] text-amber-100"
        >
          <AlertCircle className="h-4 w-4 shrink-0 text-amber-300" />
          <span>The plan changed, so the previous approval was removed. Review and approve again when ready.</span>
        </div>
      ) : null}

      {/* Active Override Warning Banner */}
      {activeOverrides.length > 0 ? (
        <section
          role="alert"
          aria-label="Active overrides"
          className="rounded-2xl border border-amber-400/45 bg-amber-500/12 px-4 py-3 text-[12.5px] text-amber-100"
        >
          <div className="flex items-center gap-2 font-semibold text-amber-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" />
            <span>
              {activeOverrides.length === 1
                ? "Override active on this plan"
                : `${activeOverrides.length} overrides active on this plan`}
            </span>
          </div>
          <div className="mt-2 space-y-2">
            {activeOverrides.map((ov) => (
              <div
                key={ov.creator_id}
                className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-amber-400/30 bg-[#090d16]/75 px-3 py-2.5"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-[13px] font-bold text-white">
                      {ov.creator_id}
                    </span>
                    <span className="text-[11.5px] text-amber-200/90">overrides:</span>
                    {ov.blocking_rules.map((r) => (
                      <span
                        key={r.code}
                        className="rounded-full border border-amber-400/40 bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-semibold text-amber-100"
                      >
                        {r.label}
                      </span>
                    ))}
                  </div>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11.5px] text-amber-100/90">
                    {ov.blocking_rules.map((r) => (
                      <li key={r.code}>{r.reason}</li>
                    ))}
                  </ul>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onUndoOverride(ov.creator_id)}
                  className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-amber-300/45 bg-amber-400/20 px-3 py-1.5 text-[12px] font-semibold text-amber-50 transition-colors hover:bg-amber-400/30 disabled:opacity-50"
                >
                  <Undo2 className="h-3.5 w-3.5" />
                  <span>Undo</span>
                </button>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {/* Final Approval Summary */}
      {approvedAt ? (
        <section
          aria-label="Approved plan summary"
          className="rounded-2xl border border-emerald-400/45 bg-emerald-500/10 p-5 text-slate-100"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                <span>Plan approved · {approvedAt}</span>
              </div>
              <h2 className="mt-1 text-[17px] font-semibold text-white">Final Approval Summary</h2>
              {goalText ? <p className="mt-0.5 text-[12.5px] text-emerald-100/80">Brief: {goalText}</p> : null}
            </div>
            <span className="rounded-full border border-emerald-400/35 bg-[#090d16]/70 px-3 py-1 text-[11px] text-emerald-200">
              Any change removes this approval
            </span>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-2.5 text-[12.5px] sm:grid-cols-4">
            <div className="rounded-xl border border-emerald-400/20 bg-[#090d16]/60 p-3">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400">Categories</div>
              <div className="mt-1 font-semibold text-white">{categoriesUsed.join(" + ")}</div>
            </div>
            <div className="rounded-xl border border-emerald-400/20 bg-[#090d16]/60 p-3">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400">Budget spent</div>
              <div className="mt-1 font-mono font-semibold text-white tabular-nums">
                {fmtINRExact(plan.spent_inr)} of {fmtINRExact(plan.budget_inr)}
                {budgetAssumed ? " (assumed)" : ""}
              </div>
            </div>
            <div className="rounded-xl border border-emerald-400/20 bg-[#090d16]/60 p-3">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400">Expected views</div>
              <div className="mt-1 font-mono font-semibold text-white tabular-nums">
                {fmtViews(plan.expected_views_q50)}
              </div>
              <div className="text-[10.5px] text-amber-200">
                Range {fmtViews(plan.expected_views_low80)}–{fmtViews(plan.expected_views_high80)} (not validated for a whole plan)
              </div>
            </div>
            <div className="rounded-xl border border-emerald-400/20 bg-[#090d16]/60 p-3">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400">Creators &amp; posts</div>
              <div className="mt-1 font-mono font-semibold text-white tabular-nums">
                {plan.creators_backed} creators · {plan.total_posts} posts
              </div>
            </div>
          </div>

          {activeOverrides.length > 0 ? (
            <div className="mt-3 rounded-xl border border-amber-400/40 bg-amber-500/12 p-3 text-[12px] text-amber-100">
              <div className="font-semibold text-amber-200">Active overrides approved with this plan</div>
              <ul className="mt-1.5 space-y-1">
                {activeOverrides.map((ov) => (
                  <li key={ov.creator_id}>
                    <strong className="font-mono text-white">{ov.creator_id}</strong>:{" "}
                    {ov.blocking_rules.map((r) => r.reason).join(" ")}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <p className="mt-3 text-[12px] text-emerald-100/90">
            Summary downloaded automatically. Fees are simulated from subscriber counts; verify creator quotes and flagged histories before paying.
          </p>
        </section>
      ) : null}

      {/* Plain-Language Headline Cards (target card shown ONLY when user gave a target) */}
      <section className={`grid grid-cols-1 gap-3.5 ${hasUserTarget ? "md:grid-cols-3" : "md:grid-cols-2"}`}>
        {/* ONE Expected Views Number */}
        <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#101726]/95 to-[#0b101b]/95 p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Expected views
          </div>
          <div className="mt-2 font-mono text-[32px] font-bold leading-none text-cyan-50 tabular-nums">
            {fmtViews(plan.expected_views_q50)}
          </div>
          <p className="mt-3 text-[12px] text-slate-300">
            Possible range:{" "}
            <span className="font-mono font-semibold text-slate-100 tabular-nums">
              {fmtViews(plan.expected_views_low80)} to {fmtViews(plan.expected_views_high80)}
            </span>
          </p>
          <p className="mt-1 inline-flex items-center rounded-md border border-amber-400/35 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-200">
            not validated for a whole plan
          </p>
        </article>

        {/* Budget Spent */}
        <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#101726]/95 to-[#0b101b]/95 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Budget spent (simulated fees)
            </span>
            {budgetAssumed ? (
              <span className="rounded border border-amber-400/40 bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-200">
                assumed
              </span>
            ) : null}
          </div>
          <div className="mt-2 font-mono text-[32px] font-bold leading-none text-slate-50 tabular-nums">
            {fmtINRExact(plan.spent_inr)}
          </div>
          <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-400/15">
            <div
              className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-emerald-400"
              style={{ width: `${utilPct}%` }}
            />
          </div>
          <p className="mt-2 text-[12px] text-slate-300 tabular-nums">
            of {fmtINRExact(plan.budget_inr)} ({fmtINRExact(plan.unspent_inr)} left) ·{" "}
            {plan.creators_backed} creators, {plan.total_posts} posts
          </p>
        </article>

        {/* Target Chance — ONLY rendered when the user gave a target */}
        {hasUserTarget ? (
          <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#101726]/95 to-[#0b101b]/95 p-4">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Chance of hitting target
            </div>
            <div className="mt-2 font-mono text-[32px] font-bold leading-none text-emerald-100 tabular-nums">
              {hitProb.toFixed(1)}%
            </div>
            <p className="mt-3 text-[12px] text-slate-200 tabular-nums">
              Target: <strong className="font-mono">{fmtViews(targetViews)}</strong> views
            </p>
            <p className="mt-1 text-[11.5px] text-slate-400">
              {planSummary?.target_source ?? "Your target from goal or details"}
            </p>
          </article>
        ) : null}
      </section>

      {/* Plain-Language Risk Choice Bar */}
      <section className="rounded-2xl border border-slate-400/14 bg-[#0e1524]/95 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[14px] font-semibold text-white">Risk preference</h2>
            <p className="text-[12px] text-slate-400">
              Choose whether to chase higher upside or protect against low outcomes.
            </p>
          </div>
          {allSameRisk ? (
            <span className="rounded-full border border-amber-400/40 bg-amber-500/12 px-3 py-1 text-[12px] font-semibold text-amber-200">
              All risk options give the same plan under these rules.
            </span>
          ) : distinctCount < totalRiskCount ? (
            <span className="rounded-full border border-slate-400/20 bg-slate-800/60 px-3 py-1 text-[11.5px] text-slate-300">
              {distinctCount} different plans across {totalRiskCount} risk options
            </span>
          ) : null}
        </div>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {RISK_CHOICES.map((opt) => {
            const active = Math.abs(activeRisk - opt.value) < 0.04;
            return (
              <button
                key={opt.value}
                type="button"
                disabled={busy}
                onClick={() => onSelectRisk(opt.value)}
                className={`cursor-pointer rounded-full border px-3 py-1.5 text-[12px] font-medium transition-colors disabled:opacity-50 ${
                  active
                    ? "border-cyan-400/60 bg-cyan-400/18 text-cyan-50"
                    : "border-slate-400/20 bg-[#090d16] text-slate-300 hover:border-slate-400/40 hover:text-white"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </section>

      {/* Creators to Hire (Simple Reason + How Sure We Are) */}
      <section
        id="creators"
        className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4"
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-cyan-400" />
            <h2 className="text-[16px] font-semibold text-white">
              Recommended creators ({plan.creators_backed})
            </h2>
          </div>
          <span className="text-[11.5px] text-slate-400">
            Fees are simulated estimates, not real quotes.
          </span>
        </div>

        {lowEffWarnings.length > 0 ? (
          <div
            role="alert"
            className="mb-3 rounded-xl border border-amber-400/40 bg-amber-500/10 px-3.5 py-2.5 text-[12px] text-amber-100"
          >
            <div className="flex items-center gap-2 font-semibold text-amber-200">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" />
              <span>Low views-to-spend share warning</span>
            </div>
            <ul className="mt-1.5 list-disc space-y-0.5 pl-6 text-amber-100/95">
              {lowEffWarnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {plan.picks.map((pick) => (
            <article
              key={pick.creator_id}
              className="flex flex-col justify-between gap-2.5 rounded-xl border border-slate-400/14 bg-[#090d16] p-3.5"
            >
              <div className="space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[15px] font-bold text-white">
                        {pick.creator_id}
                      </span>
                      <span className="rounded-full border border-slate-400/18 bg-slate-800/70 px-2 py-0.5 text-[10.5px] text-slate-200">
                        {formatNiche(pick.primary_niche)}
                      </span>
                      {pick.match_role ? (
                        <span className="rounded-full border border-cyan-400/30 bg-cyan-400/10 px-2 py-0.5 text-[10.5px] text-cyan-200">
                          {pick.match_role}
                        </span>
                      ) : null}
                    </div>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${confidenceClass(
                      pick.confidence_level
                    )}`}
                  >
                    Confidence: {pick.confidence_level ?? "Low"}
                  </span>
                </div>

                <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[12px] text-slate-200 tabular-nums">
                  <span>
                    <strong className="text-white">{pick.posts}</strong> {pick.posts === 1 ? "post" : "posts"}
                  </span>
                  <span>
                    Fee <strong className="text-white">{fmtINRExact(pick.total_cost_inr)}</strong> ({(pick.spend_share_pct ?? pick.budget_share_pct).toFixed(1)}% of spend)
                  </span>
                  <span>
                    Expected views <strong className="text-cyan-200">{fmtViews(pick.pred_views_q50)}</strong>
                  </span>
                </div>

                {pick.low_view_share_warning && pick.low_view_share_message ? (
                  <p className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-500/12 px-2.5 py-1 text-[11.5px] font-medium text-amber-100">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-300" />
                    <span>{pick.low_view_share_message}</span>
                  </p>
                ) : null}

                <p className="text-[12.5px] leading-relaxed text-slate-200">
                  {pick.simple_reason ?? `${formatNiche(pick.primary_niche)} creator booked for ${pick.posts} post(s).`}
                </p>
                {pick.confidence_reason ? (
                  <p className="text-[11.5px] text-slate-400">
                    Why {pick.confidence_level?.toLowerCase() ?? "low"}: {pick.confidence_reason}
                  </p>
                ) : null}
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-slate-400/10 pt-2">
                <button
                  type="button"
                  onClick={() => onInspect(pick.creator_id)}
                  className="cursor-pointer rounded-lg border border-slate-400/20 px-2.5 py-1 text-[11.5px] font-medium text-slate-200 hover:border-cyan-400/45"
                >
                  View details
                </button>
                <button
                  type="button"
                  onClick={() => onRemoveCreator(pick.creator_id)}
                  className="cursor-pointer rounded-lg border border-rose-500/35 bg-rose-500/10 px-2.5 py-1 text-[11.5px] font-medium text-rose-200 hover:bg-rose-500/20"
                >
                  Remove
                </button>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* What Was Given Up & What Could Prove This Plan Wrong */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <article className="rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4">
          <div className="mb-2.5 flex items-center gap-2">
            <Scale className="h-4 w-4 text-cyan-400" />
            <h3 className="text-[15px] font-semibold text-white">What was given up</h3>
          </div>
          <ul className="space-y-2 text-[12.5px] leading-relaxed text-slate-200">
            {(planSummary?.what_was_given_up ?? []).map((item, idx) => (
              <li
                key={idx}
                className="rounded-xl border border-slate-400/12 bg-[#090d16]/85 px-3 py-2"
              >
                {item}
              </li>
            ))}
          </ul>
        </article>

        <article className="rounded-2xl border border-amber-400/25 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4">
          <div className="mb-2.5 flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-amber-300" />
            <h3 className="text-[15px] font-semibold text-white">
              What could prove this plan wrong
            </h3>
          </div>
          <ul className="space-y-2 text-[12.5px] leading-relaxed text-slate-200">
            {(planSummary?.what_could_prove_wrong ?? []).map((item, idx) => (
              <li
                key={idx}
                className="rounded-xl border border-slate-400/12 border-l-2 border-l-amber-400/70 bg-[#090d16]/85 px-3 py-2"
              >
                {item}
              </li>
            ))}
          </ul>
        </article>
      </section>
    </div>
  );
}
