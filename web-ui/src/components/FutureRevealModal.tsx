"use client";

import { useEffect, useLayoutEffect, useRef } from "react";
import gsap from "gsap";
import { RefreshCw, X } from "lucide-react";
import type { RevealFutureResponse } from "@/lib/types";
import { fmtPct, fmtViews } from "@/lib/format";

interface FutureRevealBannerProps {
  futureWindow?: string;
  data: RevealFutureResponse | null;
  stale: boolean;
  hasPicks: boolean;
  onOpen: () => void;
}

export function FutureRevealBanner({
  futureWindow,
  data,
  stale,
  hasPicks,
  onOpen,
}: FutureRevealBannerProps) {
  return (
    <section
      data-gsap-reveal
      className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-emerald-400/35 bg-gradient-to-r from-[#0d1628] via-[#0b1322] to-[#0c1d24] p-5 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]"
    >
      <div className="max-w-2xl">
        <div className="font-mono text-[10.5px] font-bold uppercase tracking-widest text-emerald-300">
          Locked Blind Holdout · {futureWindow ?? "2026-10-29 to 2026-12-23"}
        </div>
        <h2 className="mt-1 text-[19px] font-bold tracking-tight text-white">
          Time-Machine Future Reveal (v4)
        </h2>
        <p className="mt-1 text-[13px] text-slate-300">
          Inspect this portfolio&apos;s locked 56-day blind holdout outcome against 80% CQR bands and
          same-budget Most-Followed actuals (see <code className="font-mono text-emerald-200">eval/v4_part3_results.json</code> for the 21-run portfolio benchmark including Greedy).
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {data ? (
          <div className="flex gap-2">
            <div className="rounded-xl border border-slate-400/15 bg-[#090d16]/75 px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Actual</div>
              <div className="font-mono text-[15px] font-bold text-emerald-200 tabular-nums">
                {fmtViews(data.total_actual_unseen_views)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-400/15 bg-[#090d16]/75 px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">vs MF</div>
              <div className="font-mono text-[15px] font-bold text-cyan-200 tabular-nums">
                {data.advantage_vs_most_followed !== null
                  ? `${data.advantage_vs_most_followed.toFixed(2)}×`
                  : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-400/15 bg-[#090d16]/75 px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">CQR Hits</div>
              <div className="font-mono text-[15px] font-bold text-slate-100 tabular-nums">
                {stale ? "Stale" : `${data.cqr_hit_count}/${data.evaluated_creators}`}
              </div>
            </div>
          </div>
        ) : null}
        <button
          type="button"
          disabled={!hasPicks}
          onClick={onOpen}
          className="cursor-pointer rounded-xl border border-emerald-400/45 bg-gradient-to-r from-emerald-500/25 to-cyan-500/20 px-4 py-2.5 text-[13px] font-semibold text-emerald-50 hover:border-emerald-300/70 hover:from-emerald-500/35 hover:to-cyan-500/30 disabled:cursor-not-allowed disabled:opacity-45"
        >
          Reveal Unseen Window
        </button>
      </div>
    </section>
  );
}

interface FutureRevealDrawerProps {
  open: boolean;
  busy: boolean;
  data: RevealFutureResponse | null;
  error: string | null;
  stale: boolean;
  onClose: () => void;
  onRerun: () => void;
  onInspect: (creatorId: string) => void;
}

export function FutureRevealDrawer({
  open,
  busy,
  data,
  error,
  stale,
  onClose,
  onRerun,
  onInspect,
}: FutureRevealDrawerProps) {
  const scrimRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useLayoutEffect(() => {
    if (!open || !panelRef.current || !scrimRef.current) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(scrimRef.current, { opacity: 0 }, { opacity: 1, duration: 0.24, ease: "power2.out" });
        gsap.fromTo(
          panelRef.current,
          { xPercent: 100 },
          { xPercent: 0, duration: 0.38, ease: "power3.out" }
        );
      });
    });
    return () => ctx.revert();
  }, [open]);

  if (!open) return null;

  const pMax = data
    ? Math.max(
        1,
        data.total_pred_high80,
        data.total_actual_unseen_views,
        data.same_budget_most_followed_actual
      ) * 1.08
    : 1;
  const pX = (v: number) => Math.max(0, Math.min(100, (v / pMax) * 100));

  const maxCreatorX = data
    ? Math.max(
        1,
        ...data.creators.map((c) => Math.max(c.pred_high80, c.actual_unseen_views ?? 0))
      ) * 1.08
    : 1;

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Time-Machine Future Reveal">
      <div ref={scrimRef} onClick={onClose} className="absolute inset-0 bg-[#03060d]/70 backdrop-blur-sm" />
      <aside
        ref={panelRef}
        className="relative z-10 flex h-full w-full max-w-[800px] flex-col border-l border-slate-400/20 bg-[#0c1322] shadow-[-28px_0_64px_-24px_rgba(0,0,0,0.92)]"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-400/12 bg-[#090d16]/75 px-5 py-4">
          <div>
            <div className="text-[10.5px] font-bold uppercase tracking-widest text-emerald-300">
              Time-Machine Holdout Audit
            </div>
            <h2 className="mt-0.5 text-[18px] font-bold tracking-tight text-white">
              {data ? data.window : "Unseen Future Window Reveal"}
            </h2>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={onRerun}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-400/20 bg-[#101726] px-2.5 py-1.5 text-[12px] font-medium text-slate-200 hover:border-slate-400/40 disabled:opacity-45"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              <span>Re-evaluate</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close drawer"
              className="cursor-pointer rounded-lg border border-slate-400/15 bg-[#101726] p-1.5 text-slate-300 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
          {busy ? (
            <div className="flex h-48 items-center justify-center rounded-xl border border-slate-400/12 bg-[#090d16] text-[13px] text-slate-400">
              Evaluating portfolio against unseen holdout window…
            </div>
          ) : error ? (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-[13px] text-rose-200">
              {error}
            </div>
          ) : data ? (
            <>
              {stale ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/40 bg-amber-500/12 px-3.5 py-2.5 text-[12px] text-amber-100">
                  <span>Your portfolio changed since this reveal was computed. Re-evaluate to match current picks.</span>
                  <button
                    type="button"
                    onClick={onRerun}
                    className="cursor-pointer rounded-lg border border-amber-300/40 bg-amber-400/20 px-2.5 py-1 text-[11.5px] font-semibold"
                  >
                    Re-evaluate
                  </button>
                </div>
              ) : null}

              {/* KPI Grid */}
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">Actual Unseen</div>
                  <div className="mt-1 font-mono text-[19px] font-bold text-emerald-200 tabular-nums">
                    {fmtViews(data.total_actual_unseen_views)}
                  </div>
                  <div className="font-mono text-[10.5px] text-slate-400 tabular-nums">
                    Q50 {fmtViews(data.total_pred_q50)}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">Portfolio CQR 80%</div>
                  <span
                    className={`mt-1.5 inline-flex rounded-full border px-2 py-0.5 text-[10.5px] font-semibold ${
                      data.portfolio_within_80_band
                        ? "border-emerald-400/40 bg-emerald-400/12 text-emerald-200"
                        : data.portfolio_within_80_band === false
                          ? "border-amber-400/40 bg-amber-400/12 text-amber-200"
                          : "border-slate-400/20 text-slate-300"
                    }`}
                  >
                    {data.portfolio_within_80_band
                      ? "Inside 80% Band"
                      : data.portfolio_within_80_band === false
                        ? "Outside Band"
                        : "N/A"}
                  </span>
                  <div className="mt-1 font-mono text-[10px] text-slate-400 tabular-nums">
                    {fmtViews(data.total_pred_low80)}–{fmtViews(data.total_pred_high80)}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">Creator Hits</div>
                  <div className="mt-1 font-mono text-[19px] font-bold text-white tabular-nums">
                    {data.cqr_hit_count} / {data.evaluated_creators}
                  </div>
                  <div className="font-mono text-[10.5px] text-slate-400 tabular-nums">
                    {data.evaluated_creators
                      ? fmtPct((data.cqr_hit_count / data.evaluated_creators) * 100, 0)
                      : "—"}{" "}
                    of {data.total_creators} picks
                  </div>
                </div>
                <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">vs Most-Followed</div>
                  <div className="mt-1 font-mono text-[19px] font-bold text-cyan-200 tabular-nums">
                    {data.advantage_vs_most_followed !== null
                      ? `${data.advantage_vs_most_followed.toFixed(2)}×`
                      : "—"}
                  </div>
                  <div className="font-mono text-[10.5px] text-slate-400 tabular-nums">
                    MF: {fmtViews(data.same_budget_most_followed_actual)}
                  </div>
                </div>
              </div>

              {/* Portfolio Bullet SVG */}
              <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3.5">
                <div className="mb-2 text-[10.5px] font-bold uppercase tracking-widest text-slate-400">
                  Portfolio Reality vs Predicted 80% Interval
                </div>
                <svg viewBox="0 0 680 78" className="block h-auto w-full">
                  <rect x="10" y="34" width="660" height="12" rx="6" fill="rgba(148,163,184,0.12)" />
                  <rect
                    x={10 + pX(data.total_pred_low80) * 6.6}
                    y="30"
                    width={Math.max(4, (pX(data.total_pred_high80) - pX(data.total_pred_low80)) * 6.6)}
                    height="20"
                    rx="6"
                    fill="rgba(34,211,238,0.28)"
                    stroke="rgba(34,211,238,0.65)"
                  />
                  <line
                    x1={10 + pX(data.total_pred_q50) * 6.6}
                    y1="24"
                    x2={10 + pX(data.total_pred_q50) * 6.6}
                    y2="56"
                    stroke="#22d3ee"
                    strokeWidth="2.2"
                  />
                  {data.same_budget_most_followed_actual > 0 ? (
                    <>
                      <circle
                        cx={10 + pX(data.same_budget_most_followed_actual) * 6.6}
                        cy="40"
                        r="5"
                        fill="#94a3b8"
                        stroke="#090d16"
                        strokeWidth="1.5"
                      />
                      <text
                        x={Math.min(610, Math.max(60, 10 + pX(data.same_budget_most_followed_actual) * 6.6))}
                        y="70"
                        textAnchor="middle"
                        fill="#94a3b8"
                        fontSize="10"
                        className="svg-mono"
                      >
                        Most-Followed {fmtViews(data.same_budget_most_followed_actual)}
                      </text>
                    </>
                  ) : null}
                  <polygon
                    points={`${10 + pX(data.total_actual_unseen_views) * 6.6},26 ${18 + pX(data.total_actual_unseen_views) * 6.6},40 ${10 + pX(data.total_actual_unseen_views) * 6.6},54 ${2 + pX(data.total_actual_unseen_views) * 6.6},40`}
                    fill={data.portfolio_within_80_band ? "#10b981" : "#f59e0b"}
                    stroke="#090d16"
                    strokeWidth="1.6"
                  />
                  <text
                    x={Math.min(610, Math.max(55, 10 + pX(data.total_actual_unseen_views) * 6.6))}
                    y="16"
                    textAnchor="middle"
                    fill={data.portfolio_within_80_band ? "#6ee7b7" : "#fde68a"}
                    fontSize="10.5"
                    fontWeight="700"
                    className="svg-mono"
                  >
                    Actual {fmtViews(data.total_actual_unseen_views)}
                  </text>
                </svg>
              </div>

              {/* Per-Creator CQR Bullet Rows */}
              <div className="space-y-2 rounded-xl border border-slate-400/12 bg-[#090d16] p-3.5">
                <div className="text-[10.5px] font-bold uppercase tracking-widest text-slate-400">
                  Per-Creator Unseen Results ({data.creators.length})
                </div>
                <div className="flex flex-col gap-2">
                  {data.creators.map((c) => {
                    const hasAct = c.actual_unseen_views !== null;
                    const hit = c.within_80_cqr;
                    const pct = (v: number) => Math.max(0, Math.min(100, (v / maxCreatorX) * 100));
                    return (
                      <div key={c.creator_id} className="rounded-xl border border-slate-400/12 bg-[#0e1524] p-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => onInspect(c.creator_id)}
                              className="cursor-pointer rounded border border-slate-400/20 bg-[#090d16] px-2 py-0.5 font-mono text-[11.5px] font-bold text-white hover:border-cyan-400/50"
                            >
                              {c.creator_id}
                            </button>
                            <span className="font-mono text-[10.5px] text-slate-400">
                              {c.posts} booked · {c.future_posts_observed ?? 0} observed
                            </span>
                          </div>
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                              !hasAct
                                ? "border-slate-400/20 text-slate-400"
                                : hit
                                  ? "border-emerald-400/40 bg-emerald-400/12 text-emerald-200"
                                  : "border-rose-400/40 bg-rose-400/12 text-rose-200"
                            }`}
                          >
                            {!hasAct ? "No Unseen Post" : hit ? "CQR Hit" : "Outside Band"}
                          </span>
                        </div>
                        <div className="relative my-2 h-3.5 rounded-full bg-slate-400/12">
                          <div
                            className="absolute inset-y-0.5 rounded-full border border-cyan-400/55 bg-cyan-400/30"
                            style={{
                              left: `${pct(c.pred_low80).toFixed(1)}%`,
                              width: `${Math.max(2, pct(c.pred_high80) - pct(c.pred_low80)).toFixed(1)}%`,
                            }}
                          />
                          <div
                            className="absolute inset-y-0 w-0.5 bg-cyan-300"
                            style={{ left: `${pct(c.pred_q50).toFixed(1)}%` }}
                          />
                          {hasAct ? (
                            <div
                              title={`Actual unseen: ${fmtViews(c.actual_unseen_views)}`}
                              className={`absolute top-0.5 h-2.5 w-2.5 -translate-x-1/2 rotate-45 rounded-[2px] ${
                                hit
                                  ? "bg-emerald-400 shadow-[0_0_8px_rgba(16,185,129,0.8)]"
                                  : "bg-rose-400 shadow-[0_0_8px_rgba(244,63,94,0.8)]"
                              }`}
                              style={{ left: `${pct(c.actual_unseen_views!).toFixed(1)}%` }}
                            />
                          ) : null}
                        </div>
                        <div className="flex flex-wrap gap-4 font-mono text-[10.5px] text-slate-400 tabular-nums">
                          <span>L80 <strong className="text-slate-200">{fmtViews(c.pred_low80)}</strong></span>
                          <span>Q50 <strong className="text-slate-200">{fmtViews(c.pred_q50)}</strong></span>
                          <span>H80 <strong className="text-slate-200">{fmtViews(c.pred_high80)}</strong></span>
                          <span>
                            Actual{" "}
                            <strong className={!hasAct ? "text-slate-500" : hit ? "text-emerald-300" : "text-rose-300"}>
                              {hasAct ? fmtViews(c.actual_unseen_views) : "—"}
                            </strong>
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          ) : null}
        </div>
      </aside>
    </div>
  );
}
