"use client";

import { Fragment, useState } from "react";
import { CheckCircle2, Download, FlaskConical, Scale, Undo2 } from "lucide-react";
import type { CampaignPlan, MonteCarloResult, PlanSummary } from "@/lib/types";
import { fmtINRExact, fmtViews, formatNiche, formatToken, parsePipeList } from "@/lib/format";

export function PlanNotices({
  planSummary,
  approvedAt,
  approvalClearedNotice,
  busy,
  onUndoOverride,
}: {
  planSummary?: PlanSummary;
  approvedAt: string | null;
  approvalClearedNotice: boolean;
  busy: boolean;
  onUndoOverride: (creatorId: string) => void;
}) {
  const activeOverrides = planSummary?.active_overrides ?? [];
  return (
    <>
      {approvalClearedNotice && !approvedAt ? (
        <div
          role="status"
          className="flex items-center gap-2 rounded-lg border border-[#e3e3e3] bg-white px-4 py-2.5 text-[13px] text-[#1a1a1a] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#f4f4f5]"
        >
          <span className="h-2 w-2 shrink-0 rounded-full bg-[#b45309]" />
          <span>The plan changed, so the previous approval was cleared. Review and approve again when ready.</span>
        </div>
      ) : null}

      {activeOverrides.length > 0 ? (
        <section
          role="alert"
          className="rounded-xl border border-[#c9cccf] bg-white p-4 text-[13px] dark:border-[#3f3f46] dark:bg-[#202024]"
        >
          <div className="flex items-center gap-2 font-semibold text-[#1a1a1a] dark:text-white">
            <span className="h-2 w-2 rounded-full bg-[#b45309]" />
            <span>
              {activeOverrides.length === 1
                ? "1 override active on this plan"
                : `${activeOverrides.length} overrides active on this plan`}
            </span>
          </div>
          <div className="mt-2 space-y-2">
            {activeOverrides.map((ov) => (
              <div
                key={ov.creator_id}
                className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] px-3 py-2.5 dark:border-[#2e2e34] dark:bg-[#18181b]"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-semibold text-[#1a1a1a] dark:text-white">
                      {ov.creator_id}
                    </span>
                    {ov.blocking_rules.map((r) => (
                      <span
                        key={r.code}
                        className="inline-flex items-center gap-1 rounded bg-[#f1f2f4] px-2 py-0.5 text-[11.5px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]"
                      >
                        <span className="h-1.5 w-1.5 rounded-full bg-[#b45309]" />
                        {r.label}
                      </span>
                    ))}
                  </div>
                  <p className="mt-1 text-[12px] text-[#616161] dark:text-[#a1a1aa]">
                    {ov.blocking_rules.map((r) => r.reason).join(" ")}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onUndoOverride(ov.creator_id)}
                  className="sir-transition inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#c9cccf] bg-white px-3 py-1.5 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
                >
                  <Undo2 className="h-3.5 w-3.5" />
                  <span>Undo</span>
                </button>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </>
  );
}

export function KpiSummaryRow({
  plan,
  monteCarlo,
  planSummary,
  budgetAssumed,
}: {
  plan?: CampaignPlan;
  monteCarlo?: MonteCarloResult;
  planSummary?: PlanSummary;
  budgetAssumed: boolean;
}) {
  if (!plan) {
    return (
      <div className="rounded-xl border border-[#e3e3e3] bg-white p-6 text-center text-[13px] text-[#616161] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#a1a1aa]">
        Enter a campaign goal and click Generate Plan to compute your allocation KPIs.
      </div>
    );
  }
  const usedPct = plan.budget_inr > 0 ? (plan.spent_inr / plan.budget_inr) * 100 : 0;
  const avgCost = plan.creators_backed > 0 ? Math.round(plan.spent_inr / plan.creators_backed) : 0;
  const hasUserTarget = Boolean(
    planSummary?.has_user_target && monteCarlo?.target_views && monteCarlo.target_views > 0
  );
  const flaggedPicks = plan.picks.filter(
    (p) => p.pilot_capped || p.audit_status !== "clean" || parsePipeList(p.audit_flags).length > 0
  );
  const conflictPicks = plan.picks.filter((p) => p.pilot_capped);

  return (
    <section
      aria-label="KPI summary"
      className="grid grid-cols-1 items-stretch gap-4 sm:grid-cols-2 lg:grid-cols-4"
    >
      <article className="flex flex-col justify-between gap-2 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[12px] font-medium text-[#616161] dark:text-[#a1a1aa]">
            Planned Budget (₹)
          </span>
          <span className="rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[12px] text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
            {usedPct.toFixed(1)}% used
          </span>
        </div>
        <p className="text-[24px] font-bold tracking-tight text-[#1a1a1a] tabular-nums dark:text-white">
          {fmtINRExact(plan.spent_inr)}
        </p>
        <span className="border-t border-[#ebebeb] pt-2 text-[12px] text-[#616161] tabular-nums dark:border-[#2e2e34] dark:text-[#a1a1aa]">
          Simulated fees{budgetAssumed ? " (assumed)" : ""} · {fmtINRExact(plan.unspent_inr)} left
        </span>
      </article>

      <article className="flex flex-col justify-between gap-2 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[12px] font-medium text-[#616161] dark:text-[#a1a1aa]">
            Expected Views
          </span>
          <span className="rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[12px] text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
            ₹{plan.effective_cpm_inr_simulated.toFixed(0)} CPM
          </span>
        </div>
        <p className="text-[18px] font-bold tracking-tight text-[#1a1a1a] tabular-nums dark:text-white">
          {fmtViews(plan.expected_views_low80)} – {fmtViews(plan.expected_views_q50)} –{" "}
          {fmtViews(plan.expected_views_high80)}
        </p>
        <span className="border-t border-[#ebebeb] pt-2 text-[12px] text-[#616161] dark:border-[#2e2e34] dark:text-[#a1a1aa]">
          Low – Likely – High (not validated for whole plan)
        </span>
      </article>

      <article className="flex flex-col justify-between gap-2 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[12px] font-medium text-[#616161] dark:text-[#a1a1aa]">
            Selected Creators
          </span>
          <span className="rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[12px] text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
            {plan.total_posts} posts
          </span>
        </div>
        <p className="text-[24px] font-bold tracking-tight text-[#1a1a1a] tabular-nums dark:text-white">
          {plan.creators_backed} Creators
        </p>
        <span className="border-t border-[#ebebeb] pt-2 text-[12px] text-[#616161] tabular-nums dark:border-[#2e2e34] dark:text-[#a1a1aa]">
          Avg {fmtINRExact(avgCost)} / creator
        </span>
      </article>

      <article className="flex flex-col justify-between gap-2 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[12px] font-medium text-[#616161] dark:text-[#a1a1aa]">
            Audit &amp; Holdout
          </span>
          <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2 py-0.5 text-[12px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                flaggedPicks.length > 0 ? "bg-[#b45309]" : "bg-[#008060]"
              }`}
            />
            {flaggedPicks.length} flags
          </span>
        </div>
        <p className="text-[18px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
          {conflictPicks.length > 0
            ? `${conflictPicks.length} Pilot Cap${conflictPicks.length > 1 ? "s" : ""}`
            : hasUserTarget
              ? `${(monteCarlo?.target_hit_prob_pct ?? 0).toFixed(1)}% hit`
              : "Agents Aligned"}
        </p>
        <span className="border-t border-[#ebebeb] pt-2 text-[12px] text-[#616161] dark:border-[#2e2e34] dark:text-[#a1a1aa]">
          {hasUserTarget
            ? `Target: ${fmtViews(monteCarlo?.target_views)} views`
            : "56d blind holdout ready"}
        </span>
      </article>
    </section>
  );
}

export function CreatorAllocationTableCard({
  plan,
  planSummary,
  onInspect,
  onRemoveCreator,
}: {
  plan?: CampaignPlan;
  planSummary?: PlanSummary;
  onInspect: (creatorId: string) => void;
  onRemoveCreator: (creatorId: string) => void;
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  if (!plan) {
    return (
      <section className="rounded-xl border border-[#e3e3e3] bg-white p-8 text-center text-[13px] text-[#616161] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#a1a1aa]">
        No active plan yet. Go to Goal &amp; Risk to generate your allocation.
      </section>
    );
  }
  const categoriesUsed = planSummary?.categories_used ?? ["All 7 categories"];
  const lowEffWarnings = planSummary?.low_efficiency_warnings ?? [];

  return (
    <section className="overflow-hidden rounded-xl border border-[#e3e3e3] bg-white dark:border-[#2e2e34] dark:bg-[#202024]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ebebeb] px-4 py-3.5 dark:border-[#2e2e34]">
        <div>
          <h2 className="text-[15px] font-semibold text-[#1a1a1a] dark:text-white">
            Recommended Creators &amp; Budget Allocation
          </h2>
          <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
            Categories: {categoriesUsed.join(" + ")}
            {planSummary && planSummary.excluded_by_brand_fit_count > 0
              ? ` (${planSummary.excluded_by_brand_fit_count} off-category excluded)`
              : ""}
            . Click any row to inspect assumptions.
          </p>
        </div>
        <span className="rounded bg-[#f1f2f4] px-2.5 py-1 font-mono text-[12px] text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
          Zero-Title IDs
        </span>
      </div>

      {lowEffWarnings.length > 0 ? (
        <div className="border-b border-[#ebebeb] bg-[#f7f7f7] px-4 py-2 text-[12px] text-[#303030] dark:border-[#2e2e34] dark:bg-[#18181b] dark:text-[#d4d4d8]">
          <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-[#b45309] align-middle" />
          <span className="font-semibold">Low views-to-spend share:</span>{" "}
          {lowEffWarnings.join(" ")}
        </div>
      ) : null}

      <div className="w-full overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead className="border-b border-[#ebebeb] bg-[#f7f7f7] dark:border-[#2e2e34] dark:bg-[#1a1a1e]">
            <tr>
              <th className="px-3 py-2.5 text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">
                Creator ID
              </th>
              <th className="px-3 py-2.5 text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">
                Niche
              </th>
              <th className="px-3 py-2.5 text-right text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">
                Posts
              </th>
              <th className="px-3 py-2.5 text-right text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">
                Cost (₹)
              </th>
              <th className="px-3 py-2.5 text-right text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">
                Predicted Views
              </th>
              <th className="px-3 py-2.5 text-center text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">
                Status
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#ebebeb] dark:divide-[#2e2e34]">
            {plan.picks.map((pick) => {
              const isFlagged =
                pick.pilot_capped ||
                pick.audit_status !== "clean" ||
                parsePipeList(pick.audit_flags).length > 0;
              const isExpanded = expandedId === pick.creator_id;
              return (
                <Fragment key={pick.creator_id}>
                  <tr
                    tabIndex={0}
                    onClick={() =>
                      setExpandedId((prev) =>
                        prev === pick.creator_id ? null : pick.creator_id
                      )
                    }
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setExpandedId((prev) =>
                          prev === pick.creator_id ? null : pick.creator_id
                        );
                      }
                    }}
                    className="sir-transition cursor-pointer hover:bg-[#f7f7f7] dark:hover:bg-[#26262b]"
                  >
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-[13px] font-medium text-[#1a1a1a] tabular-nums dark:text-white">
                      {pick.creator_id}
                    </td>
                    <td className="px-3 py-3 text-[13px] text-[#4a4a4a] dark:text-[#b4b4be]">
                      {formatNiche(pick.primary_niche)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right text-[13px] text-[#1a1a1a] tabular-nums dark:text-[#f4f4f5]">
                      {pick.posts} {pick.posts === 1 ? "post" : "posts"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right text-[13px] font-semibold text-[#1a1a1a] tabular-nums dark:text-white">
                      {fmtINRExact(pick.total_cost_inr)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right text-[13px] text-[#1a1a1a] tabular-nums dark:text-[#f4f4f5]">
                      {fmtViews(pick.pred_views_low80)} – {fmtViews(pick.pred_views_q50)} –{" "}
                      {fmtViews(pick.pred_views_high80)}
                    </td>
                    <td className="px-3 py-3 text-center">
                      <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2 py-0.5 text-[12px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            isFlagged ? "bg-[#b45309]" : "bg-[#008060]"
                          }`}
                        />
                        {pick.pilot_capped ? "Pilot cap" : isFlagged ? "Watch" : "Clear"}
                      </span>
                    </td>
                  </tr>
                  {isExpanded ? (
                    <tr className="bg-[#f7f7f7] dark:bg-[#18181b]">
                      <td colSpan={6} className="px-4 py-3 text-[13px] text-[#303030] dark:text-[#d4d4d8]">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="max-w-2xl space-y-1">
                            <p>
                              <span className="font-semibold text-[#1a1a1a] dark:text-white">
                                Why {pick.creator_id} is picked:
                              </span>{" "}
                              {pick.simple_reason ??
                                `Booked ${pick.posts} post(s) at ${fmtINRExact(pick.total_cost_inr)} simulated fee.`}
                            </p>
                            {pick.confidence_reason ? (
                              <p className="text-[12px] text-[#616161] dark:text-[#a1a1aa]">
                                Confidence ({pick.confidence_level ?? "Low"}): {pick.confidence_reason}
                              </p>
                            ) : null}
                            {pick.conflict_resolution ? (
                              <p className="text-[12px] text-[#616161] dark:text-[#a1a1aa]">
                                Agent resolution: {pick.conflict_resolution}
                              </p>
                            ) : null}
                          </div>
                          <div className="flex shrink-0 items-center gap-2">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onInspect(pick.creator_id);
                              }}
                              className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
                            >
                              Inspect
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onRemoveCreator(pick.creator_id);
                              }}
                              className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
                            >
                              Remove
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function AgentSignalsView({
  plan,
  onInspect,
}: {
  plan?: CampaignPlan;
  onInspect: (creatorId: string) => void;
}) {
  if (!plan) {
    return (
      <section className="rounded-xl border border-[#e3e3e3] bg-white p-8 text-center text-[13px] text-[#616161] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#a1a1aa]">
        No active plan yet. Generate a plan under Goal &amp; Risk to inspect agent signals.
      </section>
    );
  }
  const flaggedPicks = plan.picks.filter(
    (p) => p.pilot_capped || p.audit_status !== "clean" || parsePipeList(p.audit_flags).length > 0
  );
  const trendGrowing = plan.picks.filter(
    (p) => p.trend_stage === "emerging" || p.trend_stage === "peaking"
  );
  const conflictPicks = plan.picks.filter((p) => p.pilot_capped);

  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <section className="flex flex-col gap-2 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-2 text-[14px] font-semibold text-[#1a1a1a] dark:text-white">
              <span className="h-2.5 w-2.5 rounded-full bg-[#008060]" />
              Trend Scout
            </span>
            <span className="rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[12px] text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
              {trendGrowing.length}/{plan.picks.length} growing
            </span>
          </div>
          <p className="text-[13px] leading-relaxed text-[#303030] dark:text-[#d4d4d8]">
            {trendGrowing.length > 0
              ? `Momentum favors ${trendGrowing.map((p) => p.creator_id).join(", ")} (emerging or peaking topic velocity based strictly on pre-cutoff signals).`
              : "No picked creator sits in an emerging/peaking topic; neutral multipliers applied."}
          </p>
        </section>

        <section className="flex flex-col gap-2 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-2 text-[14px] font-semibold text-[#1a1a1a] dark:text-white">
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  flaggedPicks.length > 0 ? "bg-[#b45309]" : "bg-[#008060]"
                }`}
              />
              Campaign Auditor
            </span>
            <span className="rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[12px] text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
              {conflictPicks.length} pilot cap{conflictPicks.length === 1 ? "" : "s"}
            </span>
          </div>
          <p className="text-[13px] leading-relaxed text-[#303030] dark:text-[#d4d4d8]">
            {flaggedPicks.length > 0
              ? `Flagged ${flaggedPicks.map((p) => p.creator_id).join(", ")} for engagement, volatility, or ad-fatigue caution (${conflictPicks.length} capped to 1-post pilot).`
              : "All picked creators pass engagement, volatility, and ad-fatigue checks."}
          </p>
        </section>

        <section className="flex flex-col gap-2 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-2 text-[14px] font-semibold text-[#1a1a1a] dark:text-white">
              <span className="h-2.5 w-2.5 rounded-full bg-[#1a1a1a] dark:bg-[#f4f4f5]" />
              Planner / MILP Agent
            </span>
            <span className="rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[12px] text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
              {plan.creators_backed}c · {plan.total_posts}p
            </span>
          </div>
          <p className="text-[13px] leading-relaxed text-[#303030] dark:text-[#d4d4d8]">
            Combines Trend Scout multipliers and Auditor trust/pilot caps under budget &amp; {plan.max_creator_budget_share_pct}% cap constraints; resolves conflicts deterministically in the matrix below.
          </p>
        </section>
      </div>

      <section className="overflow-hidden rounded-xl border border-[#e3e3e3] bg-white dark:border-[#2e2e34] dark:bg-[#202024]">
        <div className="border-b border-[#ebebeb] px-4 py-3.5 dark:border-[#2e2e34]">
          <h2 className="text-[15px] font-semibold text-[#1a1a1a] dark:text-white">
            Creator-by-Creator Agent Resolution Matrix
          </h2>
          <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
            Disagreements between Trend Scout and Campaign Auditor are capped deterministically to 1-post pilots.
          </p>
        </div>
        <div className="w-full overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead className="border-b border-[#ebebeb] bg-[#f7f7f7] dark:border-[#2e2e34] dark:bg-[#1a1a1e]">
              <tr>
                <th className="px-3 py-2.5 text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">Creator</th>
                <th className="px-3 py-2.5 text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">Trend Stage</th>
                <th className="px-3 py-2.5 text-right text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">Mult</th>
                <th className="px-3 py-2.5 text-right text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">Trust</th>
                <th className="px-3 py-2.5 text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">Audit Flags</th>
                <th className="px-3 py-2.5 text-[12px] font-semibold text-[#616161] dark:text-[#a1a1aa]">Resolution</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#ebebeb] dark:divide-[#2e2e34]">
              {plan.picks.map((p) => {
                const flags = parsePipeList(p.audit_flags);
                return (
                  <tr
                    key={p.creator_id}
                    onClick={() => onInspect(p.creator_id)}
                    className="sir-transition cursor-pointer hover:bg-[#f7f7f7] dark:hover:bg-[#26262b]"
                  >
                    <td className="px-3 py-3 font-mono font-semibold text-[#1a1a1a] dark:text-white">
                      {p.creator_id}
                    </td>
                    <td className="px-3 py-3 text-[#303030] dark:text-[#d4d4d8]">
                      {formatToken(p.trend_stage)}
                    </td>
                    <td className="px-3 py-3 text-right font-mono tabular-nums text-[#1a1a1a] dark:text-white">
                      {p.trend_multiplier.toFixed(2)}x
                    </td>
                    <td className="px-3 py-3 text-right font-mono tabular-nums text-[#1a1a1a] dark:text-white">
                      {p.trust_factor.toFixed(2)}
                    </td>
                    <td className="px-3 py-3">
                      <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2 py-0.5 text-[12px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            flags.length > 0 ? "bg-[#b45309]" : "bg-[#008060]"
                          }`}
                        />
                        {flags.length > 0 ? flags.map(formatToken).join(", ") : "Clean"}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-[12.5px] text-[#4a4a4a] dark:text-[#b4b4be]">
                      {p.conflict_resolution}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export function FalsifiabilityCards({
  planSummary,
  plan,
}: {
  planSummary?: PlanSummary;
  plan?: CampaignPlan;
}) {
  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <section className="flex flex-col gap-2.5 rounded-xl border border-[#e3e3e3] bg-white p-5 dark:border-[#2e2e34] dark:bg-[#202024]">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-[15px] font-semibold text-[#1a1a1a] dark:text-white">
              <Scale className="h-[17px] w-[17px] text-[#b45309] dark:text-[#fbbf24]" aria-hidden="true" />
              <span>What would prove this plan wrong</span>
            </h2>
            <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2 py-0.5 text-[12px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#b45309]" />
              Falsifiability
            </span>
          </div>
          <ul className="space-y-2 text-[13px] leading-relaxed text-[#303030] dark:text-[#d4d4d8]">
            {(planSummary?.what_could_prove_wrong ?? ["Generate a plan to inspect falsifiability criteria."]).map(
              (item, idx) => (
                <li
                  key={idx}
                  className="border-b border-[#ebebeb] pb-2 last:border-0 last:pb-0 dark:border-[#2e2e34]"
                >
                  {item}
                </li>
              )
            )}
          </ul>
          <p className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 text-[12px] text-[#4a4a4a] dark:border-[#2e2e34] dark:bg-[#18181b] dark:text-[#b4b4be]">
            Non-posting &amp; uncertainty context: silent creators score 0 views during a 56-day holdout window (31 of 402 creators were silent in the locked holdout), and 3×+ viral spikes cannot be predicted pre-publish.
          </p>
        </section>

        <section className="flex flex-col gap-2.5 rounded-xl border border-[#e3e3e3] bg-white p-5 dark:border-[#2e2e34] dark:bg-[#202024]">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[15px] font-semibold text-[#1a1a1a] dark:text-white">
              What was given up
            </h2>
            {planSummary?.niche_weight_note ? (
              <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2 py-0.5 text-[11px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#b45309]" />
                Weight note
              </span>
            ) : null}
          </div>
          <ul className="space-y-2 text-[13px] leading-relaxed text-[#303030] dark:text-[#d4d4d8]">
            {(planSummary?.what_was_given_up ?? ["Generate a plan to inspect opportunity costs."]).map(
              (item, idx) => (
                <li
                  key={idx}
                  className="border-b border-[#ebebeb] pb-2 last:border-0 last:pb-0 dark:border-[#2e2e34]"
                >
                  {item}
                </li>
              )
            )}
          </ul>
          {planSummary?.niche_weight_note ? (
            <p className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 text-[12px] text-[#4a4a4a] dark:border-[#2e2e34] dark:bg-[#18181b] dark:text-[#b4b4be]">
              {planSummary.niche_weight_note}
            </p>
          ) : null}
        </section>
      </div>

      {plan ? (
        <section className="overflow-hidden rounded-xl border border-[#e3e3e3] bg-white dark:border-[#2e2e34] dark:bg-[#202024]">
          <div className="border-b border-[#ebebeb] px-4 py-3.5 dark:border-[#2e2e34]">
            <h3 className="text-[14px] font-semibold text-[#1a1a1a] dark:text-white">
              Per-Creator Confidence &amp; Uncertainty Breakdown
            </h3>
          </div>
          <div className="divide-y divide-[#ebebeb] dark:divide-[#2e2e34]">
            {plan.picks.map((p) => (
              <div
                key={p.creator_id}
                className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-[13px]"
              >
                <div className="min-w-0 flex-1">
                  <span className="font-mono font-semibold text-[#1a1a1a] dark:text-white">
                    {p.creator_id}
                  </span>
                  <span className="ml-2 text-[#4a4a4a] dark:text-[#b4b4be]">
                    {p.confidence_reason ?? p.simple_reason}
                  </span>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1.5 rounded bg-[#f1f2f4] px-2 py-0.5 text-[12px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      p.confidence_level === "Higher" ? "bg-[#008060]" : "bg-[#b45309]"
                    }`}
                  />
                  {p.confidence_level ?? "Low"} confidence
                </span>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}

export function ApproveHoldoutCard({
  plan,
  approvedAt,
  goalText,
  busy,
  onApprove,
  onDownloadApproval,
  onRevealHoldout,
}: {
  plan?: CampaignPlan;
  approvedAt: string | null;
  goalText: string;
  busy: boolean;
  onApprove: () => void;
  onDownloadApproval: () => void;
  onRevealHoldout: () => void;
}) {
  if (!plan) {
    return (
      <section className="rounded-xl border border-[#e3e3e3] bg-white p-8 text-center text-[13px] text-[#616161] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#a1a1aa]">
        Generate a plan first to approve or run the blind holdout verification.
      </section>
    );
  }
  return (
    <section className="flex flex-col gap-3 rounded-xl border border-[#e3e3e3] bg-white p-5 dark:border-[#2e2e34] dark:bg-[#202024]">
      <h2 className="text-[15px] font-semibold text-[#1a1a1a] dark:text-white">
        Approve &amp; Holdout Controls
      </h2>
      <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
        Approving freezes a downloadable summary including any active rule overrides. Any edit clears the approval.
      </p>

      <div className="flex flex-col gap-2.5 sm:flex-row">
        {approvedAt ? (
          <button
            type="button"
            onClick={onDownloadApproval}
            className="sir-transition inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] bg-[#008060] px-4 py-2.5 text-[13px] font-semibold text-white hover:bg-[#006e52]"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            <span>Download Approved Summary</span>
          </button>
        ) : (
          <button
            type="button"
            disabled={busy}
            onClick={onApprove}
            className="sir-transition inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] bg-[#008060] px-4 py-2.5 text-[13px] font-semibold text-white hover:bg-[#006e52] active:scale-[0.98] disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            <span>Approve Allocation ({fmtINRExact(plan.spent_inr)})</span>
          </button>
        )}

        <button
          type="button"
          disabled={busy}
          onClick={onRevealHoldout}
          className="sir-transition inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-[#c9cccf] bg-white px-4 py-2.5 text-[13px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] active:scale-[0.98] disabled:opacity-50 dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5] dark:hover:bg-[#2e2e34]"
        >
          <FlaskConical className="h-4 w-4" aria-hidden="true" />
          <span>Reveal 56d Blind Holdout Check</span>
        </button>
      </div>

      {approvedAt ? (
        <div className="flex items-start gap-2 rounded-lg bg-[#f1f2f4] px-3 py-2.5 text-[12.5px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
          <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[#008060]" />
          <span>
            Approved {approvedAt}
            {goalText ? ` · ${goalText}` : ""}. Summary downloaded automatically.
          </span>
        </div>
      ) : null}
    </section>
  );
}
