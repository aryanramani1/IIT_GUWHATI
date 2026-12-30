"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import gsap from "gsap";
import { X } from "lucide-react";
import type { CreatorRecord, EngineState, PlanPick } from "@/lib/types";
import {
  auditToneClass,
  fmtINRExact,
  fmtPct,
  fmtViews,
  fmtViewsExact,
  formatNiche,
  formatToken,
  getCreatorBlockingRulesClient,
  parsePipeList,
  pickHigh80,
  trendToneClass,
} from "@/lib/format";

interface CreatorDrawerProps {
  creatorId: string | null;
  pick?: PlanPick;
  baseCreator?: CreatorRecord;
  engineState: EngineState;
  minPoolPrice: number;
  isForced: boolean;
  isExcluded: boolean;
  onClose: () => void;
  onWhyNot: (msg: string) => void;
  onToggleForce: (id: string) => void;
  onToggleExclude: (id: string) => void;
}

export function CreatorDrawer({
  creatorId,
  pick,
  baseCreator,
  engineState,
  minPoolPrice,
  isForced,
  isExcluded,
  onClose,
  onWhyNot,
  onToggleForce,
  onToggleExclude,
}: CreatorDrawerProps) {
  const [confirmingForce, setConfirmingForce] = useState(false);
  const scrimRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLElement>(null);

  useEffect(() => {
    setConfirmingForce(false);
  }, [creatorId]);

  useEffect(() => {
    if (!creatorId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [creatorId, onClose]);

  useLayoutEffect(() => {
    if (!creatorId || !panelRef.current || !scrimRef.current) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(scrimRef.current, { opacity: 0 }, { opacity: 1, duration: 0.24, ease: "power2.out" });
        gsap.fromTo(
          panelRef.current,
          { xPercent: 100 },
          { xPercent: 0, duration: 0.36, ease: "power3.out" }
        );
      });
    });
    return () => ctx.revert();
  }, [creatorId]);

  if (!creatorId) return null;

  const merged = { ...(baseCreator ?? {}), ...(pick ?? {}) };
  const inPlan = Boolean(pick);
  const flags = parsePipeList(merged.audit_flags);
  const topics = parsePipeList(merged.top_topics);
  const unitPrice = pick?.unit_price_inr ?? baseCreator?.simulated_price_inr ?? baseCreator?.unit_price_inr;
  const low80 = Number(merged.pred_views_low80 ?? 0);
  const q50 = Number(merged.pred_views_q50 ?? 0);
  const high80 = pick ? pickHigh80(pick) : Number(baseCreator?.pred_views_high80 ?? 0);
  const axisMax = Math.max(1, high80 * 1.12);
  const blockingRules = getCreatorBlockingRulesClient(baseCreator, engineState, minPoolPrice);

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={`Inspector for ${creatorId}`}>
      <div
        ref={scrimRef}
        onClick={onClose}
        className="absolute inset-0 bg-[#03060d]/70 backdrop-blur-sm"
      />
      <aside
        ref={panelRef}
        className="relative z-10 flex h-full w-full max-w-[490px] flex-col border-l border-slate-400/20 bg-[#0c1322] shadow-[-28px_0_64px_-24px_rgba(0,0,0,0.92)]"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-400/12 bg-[#090d16]/75 px-5 py-4">
          <div>
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
              {inPlan ? "Recommended Creator" : "Other Creator"}
            </div>
            <h2 className="mt-0.5 text-[19px] font-bold tracking-tight text-white">
              <span className="font-mono">{creatorId}</span>{" "}
              <span className="font-normal text-slate-400">· {formatNiche(merged.primary_niche)}</span>
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close inspector"
            className="cursor-pointer rounded-lg border border-slate-400/15 bg-[#101726] p-1.5 text-slate-300 hover:border-slate-400/35 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
          <div className="flex flex-wrap gap-1.5">
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                inPlan
                  ? "border-emerald-400/40 bg-emerald-400/12 text-emerald-200"
                  : "border-slate-400/20 bg-slate-800/70 text-slate-300"
              }`}
            >
              {inPlan ? "In Active Plan" : "Not Selected"}
            </span>
            {isForced ? (
              <span className="rounded-full border border-emerald-400/40 bg-emerald-400/12 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-200">
                Force Included
              </span>
            ) : null}
            {isExcluded ? (
              <span className="rounded-full border border-rose-400/40 bg-rose-400/12 px-2.5 py-0.5 text-[11px] font-semibold text-rose-200">
                Excluded
              </span>
            ) : null}
            {pick?.pilot_capped ? (
              <span className="rounded-full border border-amber-400/40 bg-amber-400/12 px-2.5 py-0.5 text-[11px] font-semibold text-amber-200">
                Pilot Capped (Max 1 Post)
              </span>
            ) : null}
            {merged.subscriber_tier ? (
              <span className="rounded-full border border-slate-400/15 bg-slate-800/60 px-2.5 py-0.5 text-[11px] capitalize text-slate-200">
                {merged.subscriber_tier}
              </span>
            ) : null}
          </div>

          {/* Plain-language reason & confidence when in plan */}
          {pick?.simple_reason ? (
            <div className="space-y-1.5 rounded-xl border border-cyan-400/25 bg-cyan-500/8 p-3.5 text-[12.5px]">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-300">
                  Why picked
                </span>
                <span className="rounded-full border border-slate-400/25 bg-[#090d16]/70 px-2 py-0.5 text-[11px] font-semibold text-slate-100">
                  Confidence: {pick.confidence_level ?? "Low"}
                </span>
              </div>
              <p className="leading-relaxed text-slate-100">{pick.simple_reason}</p>
              {pick.confidence_reason ? (
                <p className="text-[11.5px] text-slate-300">{pick.confidence_reason}</p>
              ) : null}
            </div>
          ) : null}

          {/* Financials */}
          <div className="grid grid-cols-2 gap-2.5">
            <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Fee / Post ({merged.price_label || "Simulated"})</div>
              <div className="mt-1 font-mono text-[14px] font-bold text-white tabular-nums">
                {fmtINRExact(unitPrice)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Planned Cost</div>
              <div className="mt-1 font-mono text-[14px] font-bold text-white tabular-nums">
                {pick ? `${fmtINRExact(pick.total_cost_inr)} (${pick.posts}p)` : "0 posts"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Budget Share</div>
              <div className="mt-1 font-mono text-[14px] font-bold text-slate-100 tabular-nums">
                {pick ? fmtPct(pick.budget_share_pct, 1) : "0.0%"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Reliability</div>
              <div className="mt-1 font-mono text-[14px] font-bold text-emerald-300 tabular-nums">
                {Number(merged.trust_factor ?? 0).toFixed(2)}
              </div>
            </div>
          </div>

          {/* Expected views forecast */}
          <div className="space-y-2.5 rounded-xl border border-slate-400/12 bg-[#090d16] p-3.5">
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-slate-400">
              Expected Views {inPlan ? "(Planned Posts)" : "(Per Post)"}
            </div>
            <div className="flex items-baseline justify-between">
              <span className="font-mono text-[24px] font-bold text-cyan-100 tabular-nums">
                {fmtViews(q50)}
              </span>
              <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                {fmtViewsExact(q50)} views
              </span>
            </div>
            <div className="relative h-2.5 rounded-full bg-slate-400/15">
              <div
                className="absolute inset-y-0 rounded-full bg-gradient-to-r from-cyan-400/45 to-emerald-400/70"
                style={{
                  left: `${Math.max(0, (low80 / axisMax) * 100).toFixed(1)}%`,
                  width: `${Math.max(2, ((high80 - low80) / axisMax) * 100).toFixed(1)}%`,
                }}
              />
              <div
                className="absolute -inset-y-0.5 w-0.5 rounded bg-white shadow-[0_0_8px_#22d3ee]"
                style={{ left: `${Math.max(0, Math.min(99, (q50 / axisMax) * 100)).toFixed(1)}%` }}
              />
            </div>
            <div className="flex justify-between font-mono text-[10.5px] text-slate-400 tabular-nums">
              <span>Low: {fmtViewsExact(low80)}</span>
              <span>High: {fmtViewsExact(high80)}</span>
            </div>
          </div>

          {/* Trend, Trust & Audit */}
          <div className="space-y-3 rounded-xl border border-slate-400/12 bg-[#090d16] p-3.5">
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-slate-400">
              Trend, Trust &amp; Auditor Signals
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <div className="text-[10px] uppercase text-slate-500">Trend Stage</div>
                <span className={`mt-1 inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${trendToneClass(merged.trend_stage)}`}>
                  {formatToken(String(merged.trend_stage ?? "neutral"))}
                </span>
              </div>
              <div>
                <div className="text-[10px] uppercase text-slate-500">Trend Multiplier</div>
                <div className="mt-1 font-mono text-[13.5px] font-bold text-white tabular-nums">
                  {Number(merged.trend_multiplier ?? 1).toFixed(3)}×
                </div>
              </div>
              <div>
                <div className="text-[10px] uppercase text-slate-500">Trust Factor</div>
                <div className="mt-1 font-mono text-[13.5px] font-bold text-emerald-300 tabular-nums">
                  {Number(merged.trust_factor ?? 0).toFixed(2)}
                </div>
              </div>
              <div>
                <div className="text-[10px] uppercase text-slate-500">Audit Status</div>
                <span className={`mt-1 inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${auditToneClass(merged.audit_status, flags)}`}>
                  {formatToken(String(merged.audit_status ?? "clean"))}
                </span>
              </div>
            </div>

            {flags.length ? (
              <div className="flex flex-wrap gap-1.5">
                {flags.map((f) => (
                  <span key={f} className="rounded-full border border-rose-500/35 bg-rose-500/12 px-2 py-0.5 text-[11px] font-medium text-rose-200">
                    {formatToken(f)}
                  </span>
                ))}
              </div>
            ) : (
              <p className="text-[12px] text-emerald-300">No active audit flags.</p>
            )}

            {pick?.conflict_resolution ? (
              <div className="rounded-lg border border-indigo-400/25 bg-indigo-400/10 p-2.5 text-[12px] text-indigo-100">
                <strong className="font-semibold text-indigo-200">Conflict Resolution: </strong>
                {pick.conflict_resolution}
              </div>
            ) : null}

            {baseCreator?.audit_note ? (
              <p className="text-[11.5px] leading-relaxed text-slate-400">{baseCreator.audit_note}</p>
            ) : null}
          </div>

          {/* Topics */}
          <div className="space-y-2 rounded-xl border border-slate-400/12 bg-[#090d16] p-3.5">
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-slate-400">
              Top Topics
            </div>
            <div className="flex flex-wrap gap-1.5">
              {topics.length ? (
                topics.map((t) => (
                  <span key={t} className="rounded-md border border-slate-400/15 bg-slate-800/70 px-2 py-0.5 text-[11px] text-slate-200">
                    {formatToken(t)}
                  </span>
                ))
              ) : (
                <span className="text-[12px] text-slate-500">No topic metadata.</span>
              )}
            </div>
          </div>

          {/* Technical details collapsed inside creator drawer */}
          <details className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3 text-[11.5px]">
            <summary className="cursor-pointer font-semibold text-slate-300">
              Technical details
            </summary>
            <div className="mt-2.5 space-y-1.5 border-t border-slate-400/10 pt-2">
              {pick ? (
                <div className="flex justify-between border-b border-dashed border-slate-400/10 pb-1">
                  <span className="text-slate-400">Utility score</span>
                  <span className="font-mono font-semibold text-cyan-200 tabular-nums">
                    {pick.utility_score.toFixed(1)}
                  </span>
                </div>
              ) : null}
              <div className="flex justify-between border-b border-dashed border-slate-400/10 pb-1">
                <span className="text-slate-400">Exact Q50 / 80% CQR</span>
                <span className="font-mono font-semibold text-slate-100 tabular-nums">
                  {fmtViewsExact(q50)} ({fmtViewsExact(low80)}–{fmtViewsExact(high80)})
                </span>
              </div>
              {baseCreator ? (
                <>
                  {[
                    ["Snapshot Subscribers", baseCreator.subscriber_count_snapshot?.toLocaleString("en-IN")],
                    ["Pre-Cutoff Posts", baseCreator.pre_cutoff_posts],
                    ["Pre-Cutoff Median Views", baseCreator.pre_cutoff_median_views ? fmtViewsExact(baseCreator.pre_cutoff_median_views) : undefined],
                    ["Sponsored (30d / 90d)", baseCreator.sponsored_last_30d_pre !== undefined ? `${baseCreator.sponsored_last_30d_pre} / ${baseCreator.sponsored_last_90d_pre ?? 0}` : undefined],
                    ["Like Rate Median", baseCreator.median_like_rate !== undefined ? `${(baseCreator.median_like_rate * 100).toFixed(2)}%` : undefined],
                    ["View Volatility (log σ)", baseCreator.view_volatility_log_std?.toFixed(3)],
                  ]
                    .filter(([, v]) => v !== undefined)
                    .map(([k, v]) => (
                      <div key={String(k)} className="flex justify-between border-b border-dashed border-slate-400/10 pb-1 last:border-0 last:pb-0">
                        <span className="text-slate-400">{k}</span>
                        <span className="font-mono font-semibold text-slate-100 tabular-nums">{String(v)}</span>
                      </div>
                    ))}
                </>
              ) : null}
            </div>
          </details>
        </div>

        {confirmingForce && !isForced && blockingRules.length > 0 ? (
          <div className="border-t border-amber-400/35 bg-amber-500/12 px-5 py-3 text-[12px] text-amber-100">
            <div className="font-semibold text-amber-200">
              Confirm including {creatorId}
            </div>
            <p className="mt-1 text-amber-100/90">
              This creator breaks these active rules:
            </p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11.5px]">
              {blockingRules.map((r) => (
                <li key={r.code}>{r.reason}</li>
              ))}
            </ul>
            <div className="mt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmingForce(false)}
                className="cursor-pointer rounded-lg border border-slate-400/25 px-2.5 py-1 text-[11.5px] font-medium text-slate-200 hover:text-white"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  setConfirmingForce(false);
                  onToggleForce(creatorId);
                }}
                className="cursor-pointer rounded-lg bg-amber-400 px-3 py-1 text-[11.5px] font-semibold text-[#1b1204] hover:bg-amber-300"
              >
                Confirm include {creatorId}
              </button>
            </div>
          </div>
        ) : null}

        <div className="flex flex-wrap gap-2 border-t border-slate-400/12 bg-[#090d16]/75 px-5 py-3.5">
          <button
            type="button"
            onClick={() => {
              onClose();
              onWhyNot(inPlan ? `Drop ${creatorId}` : `Why not ${creatorId}?`);
            }}
            className="cursor-pointer rounded-xl bg-cyan-400 px-3.5 py-1.5 text-[12px] font-semibold text-[#04141b] hover:bg-cyan-300"
          >
            {inPlan ? `Try dropping ${creatorId}` : `Ask "Why not ${creatorId}?"`}
          </button>
          <button
            type="button"
            onClick={() => {
              if (!isForced && blockingRules.length > 0) {
                setConfirmingForce(true);
              } else {
                onToggleForce(creatorId);
              }
            }}
            className={`cursor-pointer rounded-xl border px-3 py-1.5 text-[12px] font-semibold ${
              isForced
                ? "border-slate-400/20 text-slate-300 hover:text-white"
                : "border-emerald-400/40 bg-emerald-500/12 text-emerald-200 hover:bg-emerald-500/22"
            }`}
          >
            {isForced ? "Remove Force" : `Include ${creatorId}`}
          </button>
          <button
            type="button"
            onClick={() => onToggleExclude(creatorId)}
            className={`cursor-pointer rounded-xl border px-3 py-1.5 text-[12px] font-semibold ${
              isExcluded
                ? "border-slate-400/20 text-slate-300 hover:text-white"
                : "border-rose-400/40 bg-rose-500/12 text-rose-200 hover:bg-rose-500/22"
            }`}
          >
            {isExcluded ? "Un-exclude" : "Exclude"}
          </button>
        </div>
      </aside>
    </div>
  );
}
