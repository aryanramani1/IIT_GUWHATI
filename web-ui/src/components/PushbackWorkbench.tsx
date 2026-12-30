"use client";

import { useState, useRef, useLayoutEffect, useEffect } from "react";
import gsap from "gsap";
import { Send, Trash2 } from "lucide-react";
import type { BlockingRule, CreatorRecord, EngineState, PlanRequest, PushbackThreadItem } from "@/lib/types";
import {
  fmtINRExact,
  fmtPct,
  fmtSignedViews,
  fmtViews,
  formatToken,
  getCreatorBlockingRulesClient,
  parsePipeList,
  trendToneClass,
} from "@/lib/format";

interface PushbackWorkbenchProps {
  suggestedPrompts: string[];
  entries: PushbackThreadItem[];
  busy: boolean;
  engineState: EngineState;
  creatorsMap: Map<string, CreatorRecord>;
  minPoolPrice: number;
  onSend: (message: string) => void;
  onClear: () => void;
  onInspect: (creatorId: string) => void;
  onForceInclude: (creatorId: string) => void;
  onConfirmOverride: (entryId: string, message: string, creatorId: string) => void;
  onCancelOverride: (entryId: string) => void;
  onAnswerClarification: (patch: Partial<PlanRequest>) => void;
}

const DEFAULT_PROMPTS = [
  "budget 6 lakh kar do",
  "risky creators hata do",
  "sirf cooking creators chahiye",
  "No ad fatigue",
  "Avoid fading",
  "Switch to safe mode",
];

export function PushbackWorkbench({
  suggestedPrompts,
  entries,
  busy,
  engineState,
  creatorsMap,
  minPoolPrice,
  onSend,
  onClear,
  onInspect,
  onForceInclude,
  onConfirmOverride,
  onCancelOverride,
  onAnswerClarification,
}: PushbackWorkbenchProps) {
  const [input, setInput] = useState("");
  const [confirmInclude, setConfirmInclude] = useState<{
    entryId: string;
    creatorId: string;
    rules: BlockingRule[];
  } | null>(null);
  const feedRef = useRef<HTMLDivElement>(null);

  const prompts = Array.from(
    new Map(
      [...suggestedPrompts, ...DEFAULT_PROMPTS]
        .map((s) => s.trim())
        .filter(Boolean)
        .map((s) => [s.toLowerCase(), s])
    ).values()
  ).slice(0, 9);

  useEffect(() => {
    if (feedRef.current) {
      feedRef.current.scrollTop = feedRef.current.scrollHeight;
    }
  }, [entries.length]);

  const lastEntryStatus = entries[entries.length - 1]?.status;

  useLayoutEffect(() => {
    const el = feedRef.current;
    if (!el || !entries.length) return;
    const latest = el.querySelector<HTMLElement>("[data-wb-entry]:last-child");
    if (!latest) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(
          latest,
          { opacity: 0, y: 12, scale: 0.985 },
          { opacity: 1, y: 0, scale: 1, duration: 0.34, ease: "power3.out" }
        );
      });
    }, el);
    return () => ctx.revert();
  }, [entries.length, lastEntryStatus]);

  const submit = (msg: string) => {
    const clean = msg.trim();
    if (!clean || busy) return;
    setInput("");
    onSend(clean);
  };

  return (
    <aside
      id="workbench"
      className="flex min-w-0 flex-col gap-3 rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)] xl:sticky xl:top-20 xl:max-h-[calc(100vh-100px)]"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
            What-If Helper
          </div>
          <h2 className="text-[16px] font-semibold tracking-tight text-slate-50">
            Test a change
          </h2>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onClear}
            title="Clear thread"
            className="cursor-pointer rounded-lg border border-slate-400/15 p-1 text-slate-400 hover:border-slate-400/35 hover:text-white"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Quick Prompt Chips */}
      <div className="flex flex-wrap gap-1.5">
        {prompts.map((text) => (
          <button
            key={text}
            type="button"
            disabled={busy}
            onClick={() => submit(text)}
            className="cursor-pointer rounded-full border border-slate-400/20 bg-[#090d16]/85 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition-all hover:-translate-y-0.5 hover:border-cyan-400/45 hover:bg-cyan-400/10 hover:text-cyan-200 disabled:opacity-50"
          >
            {text}
          </button>
        ))}
      </div>

      {/* Feed */}
      <div
        ref={feedRef}
        aria-live="polite"
        className="flex min-h-[260px] flex-1 flex-col gap-3 overflow-y-auto pr-0.5"
      >
        {!entries.length ? (
          <div className="rounded-xl border border-dashed border-slate-400/18 bg-[#090d16]/55 px-4 py-8 text-center">
            <p className="text-[13px] font-semibold text-slate-200">
              Question any pick or test a change
            </p>
            <p className="mt-1.5 text-[12px] leading-relaxed text-slate-400">
              Ask in English or Hinglish — e.g. <em>&ldquo;C302 ko kyun nahi liya&rdquo;</em> to inspect
              displacement &amp; target fee, <em>&ldquo;budget 6 lakh kar do&rdquo;</em> for a Before/After diff,
              or <em>&ldquo;risky creators hata do&rdquo;</em>.
            </p>
          </div>
        ) : (
          entries.map((entry) => (
            <div key={entry.id} data-wb-entry className="flex flex-col gap-2">
              <div className="max-w-[88%] self-end rounded-2xl rounded-br-sm border border-cyan-400/35 bg-cyan-400/14 px-3 py-1.5 text-[12.5px] font-medium text-cyan-50">
                {entry.message}
              </div>

              {entry.status === "pending" ? (
                <div className="rounded-xl border border-slate-400/15 bg-[#090d16] p-3 text-[12px] text-slate-400">
                  Checking that change…
                </div>
              ) : entry.status === "error" ? (
                <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-[12px] text-rose-200">
                  {entry.error}
                </div>
              ) : entry.response?.action === "clarification" ? (
                <div className="flex flex-col gap-2 rounded-xl border border-cyan-400/40 bg-cyan-500/10 p-3 text-[12px] text-cyan-50">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10.5px] font-bold uppercase tracking-wider text-cyan-300">
                      Clarification Needed
                    </span>
                    {entry.response.parser_meta?.fallback_used ? (
                      <span className="rounded-full border border-amber-400/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                        Using backup rules
                      </span>
                    ) : null}
                  </div>
                  <p className="leading-relaxed">{entry.response.clarifying_question.question}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {entry.response.clarifying_question.options.map((opt) => (
                      <button
                        key={opt.label}
                        type="button"
                        onClick={() => onAnswerClarification(opt.patch)}
                        className="cursor-pointer rounded-full border border-cyan-400/45 bg-[#090d16]/80 px-2.5 py-1 text-[11px] font-medium text-cyan-100 hover:bg-cyan-400/20"
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>
              ) : entry.response?.action === "confirm_override" ? (
                (() => {
                  const cr = entry.response;
                  return (
                    <div className="flex flex-col gap-2 rounded-xl border border-amber-400/45 bg-amber-500/12 p-3 text-[12px] text-amber-100">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-amber-200">
                          Confirm including {cr.creator_id}
                        </span>
                        {cr.parser_meta?.fallback_used ? (
                          <span className="rounded border border-amber-400/35 bg-amber-500/15 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-200">
                            Using backup rules
                          </span>
                        ) : null}
                      </div>
                      {entry.cancelled ? (
                        <p className="text-[11.5px] text-slate-300">
                          Cancelled — {cr.creator_id} was not included.
                        </p>
                      ) : entry.confirmed ? (
                        <p className="text-[11.5px] text-emerald-200">
                          Confirmed — override applied for {cr.creator_id}.
                        </p>
                      ) : (
                        <>
                          <p className="text-amber-100/90">This creator breaks:</p>
                          <div className="flex flex-wrap gap-1.5">
                            {cr.blocking_rules.map((r) => (
                              <span
                                key={r.code}
                                className="rounded-full border border-amber-400/40 bg-[#090d16]/70 px-2 py-0.5 text-[10px] font-semibold text-amber-100"
                              >
                                {r.label}
                              </span>
                            ))}
                          </div>
                          <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-amber-100/95">
                            {cr.blocking_rules.map((r) => (
                              <li key={r.code}>{r.reason}</li>
                            ))}
                          </ul>
                          <p className="text-[11px] text-amber-100/90">
                            Include {cr.creator_id} anyway and override these rules?
                          </p>
                          <div className="flex items-center justify-end gap-2 pt-0.5">
                            <button
                              type="button"
                              onClick={() => onCancelOverride(entry.id)}
                              className="cursor-pointer rounded-lg border border-slate-400/25 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:text-white"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => onConfirmOverride(entry.id, entry.message, cr.creator_id)}
                              className="cursor-pointer rounded-lg bg-amber-400 px-2.5 py-1 text-[11px] font-semibold text-[#1b1204] hover:bg-amber-300 disabled:opacity-50"
                            >
                              Confirm include {cr.creator_id}
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  );
                })()
              ) : entry.response?.action === "counterfactual" ? (
                (() => {
                  const cf = entry.response.counterfactual;
                  const neg = entry.response.negotiation;
                  const flags = parsePipeList(cf.creator_audit_flags);
                  const dropped = cf.dropped_creators ?? [];
                  const added = cf.newly_added_creators ?? [];
                  const ask = neg.current_price_inr ?? 0;
                  const be = neg.break_even_price_inr ?? 0;
                  const barPct = ask > 0 && be > 0 ? Math.max(0, Math.min(100, (be / ask) * 100)) : 0;
                  const snapshotBudget = entry.response.state?.budget_inr;
                  // Displayed rules stay frozen to when this "Why not" card was created
                  const blockingRules = cf.blocking_rules ?? [];
                  const isConfirming =
                    confirmInclude?.entryId === entry.id && confirmInclude.creatorId === cf.creator_id;

                  return (
                    <div className="flex flex-col gap-2.5 rounded-xl border border-cyan-400/30 bg-[#090d16] p-3">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-[13px] font-bold text-white">
                            {cf.creator_id}
                          </span>
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                              cf.error
                                ? "border-rose-500/40 bg-rose-500/15 text-rose-200"
                                : cf.already_in_plan
                                  ? "border-cyan-400/40 bg-cyan-400/15 text-cyan-200"
                                  : (cf.expected_views_delta ?? 0) >= 0
                                    ? "border-emerald-400/40 bg-emerald-400/15 text-emerald-200"
                                    : "border-rose-500/40 bg-rose-500/15 text-rose-200"
                            }`}
                          >
                            {cf.error ? "Not possible" : cf.already_in_plan ? "Already picked" : "Comparison"}
                          </span>
                          {cf.outside_brand_fit ? (
                            <span className="rounded-full border border-amber-400/40 bg-amber-500/12 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                              Outside brand fit
                            </span>
                          ) : null}
                        </div>
                        <div className="flex items-center gap-1.5">
                          {snapshotBudget !== undefined ? (
                            <span className="rounded border border-slate-400/20 bg-slate-800/70 px-1.5 py-0.5 font-mono text-[9.5px] text-slate-300">
                              At {fmtINRExact(snapshotBudget)}
                            </span>
                          ) : null}
                          {entry.response.parser_meta?.fallback_used ? (
                            <span className="rounded border border-amber-400/35 bg-amber-500/12 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-200">
                              Using backup rules
                            </span>
                          ) : null}
                        </div>
                      </div>

                      {blockingRules.length > 0 ? (
                        <div className="rounded-lg border border-amber-400/35 bg-amber-500/10 p-2.5 text-[11.5px] text-amber-100">
                          <div className="flex flex-wrap items-center gap-1.5 font-semibold text-amber-200">
                            <span>Already blocked by:</span>
                            {blockingRules.map((r) => (
                              <span
                                key={r.code}
                                className="rounded-full border border-amber-400/40 bg-[#090d16]/70 px-2 py-0.5 text-[10px]"
                              >
                                {r.label}
                              </span>
                            ))}
                          </div>
                          <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11px] text-amber-100/90">
                            {blockingRules.map((r) => (
                              <li key={r.code}>{r.reason}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}

                      {cf.creator_price_inr !== undefined ? (
                        <div className="flex flex-wrap gap-1.5 font-mono text-[10.5px]">
                          <span className="rounded-full border border-slate-400/15 bg-slate-800/70 px-2 py-0.5 text-slate-200">
                            {fmtINRExact(cf.creator_price_inr)}/post
                          </span>
                          {cf.creator_pred_views_q50 !== undefined ? (
                            <span className="rounded-full border border-slate-400/15 bg-slate-800/70 px-2 py-0.5 text-slate-200">
                              Expected {fmtViews(cf.creator_pred_views_q50)}
                            </span>
                          ) : null}
                          {cf.creator_trust_factor !== undefined ? (
                            <span className="rounded-full border border-slate-400/15 bg-slate-800/70 px-2 py-0.5 text-slate-200">
                              Reliability {cf.creator_trust_factor.toFixed(2)}
                            </span>
                          ) : null}
                          {cf.creator_trend_stage ? (
                            <span className={`rounded-full border px-2 py-0.5 font-sans ${trendToneClass(cf.creator_trend_stage)}`}>
                              {formatToken(cf.creator_trend_stage)}
                            </span>
                          ) : null}
                          {flags.map((fl) => (
                            <span key={fl} className="rounded-full border border-rose-500/35 bg-rose-500/12 px-2 py-0.5 font-sans text-rose-200">
                              {formatToken(fl)}
                            </span>
                          ))}
                        </div>
                      ) : null}

                      <p className="text-[12px] leading-relaxed text-slate-300">
                        {cf.error || cf.verdict || cf.message}
                      </p>

                      {!cf.error && !cf.already_in_plan ? (
                        <div className="grid grid-cols-2 gap-1.5">
                          <div className="rounded-lg border border-slate-400/12 bg-[#101726]/80 p-2">
                            <div className="text-[9.5px] uppercase tracking-wider text-slate-500">
                              Views change
                            </div>
                            <div
                              className={`font-mono text-[12px] font-bold tabular-nums ${
                                (cf.expected_views_delta ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                              }`}
                            >
                              {fmtSignedViews(cf.expected_views_delta)}
                            </div>
                            <div className="font-mono text-[10px] text-slate-400 tabular-nums">
                              {fmtPct(cf.expected_views_delta_pct, 1, true)}
                            </div>
                          </div>
                          <div className="rounded-lg border border-slate-400/12 bg-[#101726]/80 p-2">
                            <div className="text-[9.5px] uppercase tracking-wider text-slate-500">
                              Low end
                            </div>
                            <div
                              className={`font-mono text-[12px] font-bold tabular-nums ${
                                (cf.downside_floor_delta_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                              }`}
                            >
                              {fmtPct(cf.downside_floor_delta_pct, 1, true)}
                            </div>
                          </div>
                        </div>
                      ) : null}

                      {dropped.length || added.length ? (
                        <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-400/12 bg-[#101726]/60 px-2.5 py-1.5 text-[11px]">
                          {dropped.length ? (
                            <>
                              <span className="text-[10px] uppercase tracking-wider text-slate-500">Drops</span>
                              {dropped.map((id) => (
                                <button
                                  key={id}
                                  type="button"
                                  onClick={() => onInspect(id)}
                                  className="cursor-pointer rounded border border-rose-500/40 bg-rose-500/12 px-1.5 py-0.5 font-mono font-semibold text-rose-200 hover:bg-rose-500/25"
                                >
                                  −{id}
                                </button>
                              ))}
                            </>
                          ) : null}
                          {added.length ? (
                            <>
                              <span className="ml-1 text-[10px] uppercase tracking-wider text-slate-500">Adds</span>
                              {added.map((id) => (
                                <button
                                  key={id}
                                  type="button"
                                  onClick={() => onInspect(id)}
                                  className="cursor-pointer rounded border border-emerald-500/40 bg-emerald-500/12 px-1.5 py-0.5 font-mono font-semibold text-emerald-200 hover:bg-emerald-500/25"
                                >
                                  +{id}
                                </button>
                              ))}
                            </>
                          ) : null}
                        </div>
                      ) : null}

                      {/* Fee Target Box */}
                      <div
                        className={`rounded-xl border p-2.5 ${
                          neg.already_optimal
                            ? "border-emerald-400/35 bg-emerald-500/10"
                            : neg.reachable
                              ? "border-amber-400/35 bg-amber-500/10"
                              : "border-rose-400/35 bg-rose-500/10"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span
                            className={`text-[10.5px] font-bold uppercase tracking-wider ${
                              neg.already_optimal
                                ? "text-emerald-200"
                                : neg.reachable
                                  ? "text-amber-200"
                                  : "text-rose-200"
                            }`}
                          >
                            Fee target · {neg.creator_id}
                          </span>
                          <span className="font-mono text-[10px] font-semibold text-slate-200">
                            {neg.already_optimal
                              ? "Already picked"
                              : neg.reachable
                                ? "Possible with lower fee"
                                : "Not reachable"}
                          </span>
                        </div>
                        {neg.reachable && neg.break_even_price_inr ? (
                          <div className="mt-1.5 space-y-1.5">
                            <div className="flex justify-between font-mono text-[11.5px] tabular-nums">
                              <span className="text-slate-300">
                                Simulated fee <strong className="text-white">{fmtINRExact(neg.current_price_inr)}</strong>
                              </span>
                              <span className="text-amber-200">
                                Target fee <strong>{fmtINRExact(neg.break_even_price_inr)}</strong>
                              </span>
                            </div>
                            <div className="h-1.5 overflow-hidden rounded-full bg-slate-900/70">
                              <div
                                className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-amber-400"
                                style={{ width: `${barPct}%` }}
                              />
                            </div>
                            {neg.discount_needed_inr && neg.discount_needed_inr > 0 ? (
                              <div className="font-mono text-[10.5px] text-amber-100 tabular-nums">
                                Discount needed: <strong>{fmtINRExact(neg.discount_needed_inr)}</strong> (
                                {fmtPct(neg.discount_needed_pct, 1)} off)
                              </div>
                            ) : null}
                          </div>
                        ) : null}
                        <p className="mt-1.5 text-[11px] leading-snug text-slate-200/90">
                          {neg.note}
                        </p>
                      </div>

                      {isConfirming ? (
                        <div className="rounded-xl border border-amber-400/45 bg-amber-500/12 p-2.5 text-[11.5px] text-amber-100">
                          <div className="font-semibold text-amber-200">
                            Confirm including {cf.creator_id}
                          </div>
                          <p className="mt-1 text-amber-100/90">
                            This creator breaks:
                          </p>
                          <div className="mt-1 flex flex-wrap gap-1.5">
                            {confirmInclude.rules.map((r) => (
                              <span
                                key={r.code}
                                className="rounded-full border border-amber-400/40 bg-[#090d16]/70 px-2 py-0.5 text-[10px] font-semibold text-amber-100"
                              >
                                {r.label}
                              </span>
                            ))}
                          </div>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px]">
                            {confirmInclude.rules.map((r) => (
                              <li key={r.code}>{r.reason}</li>
                            ))}
                          </ul>
                          <p className="mt-1.5 text-[11px] text-amber-100/90">
                            Include {cf.creator_id} anyway and override these rules?
                          </p>
                          <div className="mt-2 flex items-center justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setConfirmInclude(null)}
                              className="cursor-pointer rounded-lg border border-slate-400/25 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:text-white"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                const id = cf.creator_id;
                                setConfirmInclude(null);
                                onForceInclude(id);
                              }}
                              className="cursor-pointer rounded-lg bg-amber-400 px-2.5 py-1 text-[11px] font-semibold text-[#1b1204] hover:bg-amber-300"
                            >
                              Confirm include {cf.creator_id}
                            </button>
                          </div>
                        </div>
                      ) : null}

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                        <button
                          type="button"
                          onClick={() => onInspect(cf.creator_id)}
                          className="cursor-pointer rounded-lg border border-slate-400/18 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:border-cyan-400/40"
                        >
                          View details
                        </button>
                        {!cf.already_in_plan && !cf.error ? (
                          <button
                            type="button"
                            onClick={() => {
                              // Check live plan rules before confirming inclusion without altering this card's snapshot
                              const liveRules = getCreatorBlockingRulesClient(
                                creatorsMap.get(cf.creator_id),
                                engineState,
                                minPoolPrice
                              );
                              if (liveRules.length > 0) {
                                setConfirmInclude({
                                  entryId: entry.id,
                                  creatorId: cf.creator_id,
                                  rules: liveRules,
                                });
                              } else {
                                onForceInclude(cf.creator_id);
                              }
                            }}
                            className="cursor-pointer rounded-lg border border-emerald-400/35 bg-emerald-500/12 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/22"
                          >
                            Include {cf.creator_id}
                          </button>
                        ) : null}
                      </div>
                    </div>
                  );
                })()
              ) : entry.response?.action === "reoptimized" ? (
                (() => {
                  const d = entry.response.diff;
                  const viewsDelta = d.views_after - d.views_before;
                  const floorDelta = d.downside_floor_delta_pct;
                  const trustDelta = d.trust_delta;
                  return (
                    <div
                      data-before-after-diff
                      className="flex flex-col gap-2.5 rounded-xl border border-emerald-400/40 bg-gradient-to-b from-[#0b1820] to-[#090d16] p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span className="text-[12.5px] font-bold text-white">Before vs. After Diff</span>
                          <span className="rounded-full border border-emerald-400/40 bg-emerald-400/12 px-2 py-0.5 text-[10px] font-semibold text-emerald-200">
                            Updated
                          </span>
                        </div>
                        {entry.response.parser_meta?.fallback_used ? (
                          <span className="rounded border border-amber-400/35 bg-amber-500/12 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-200">
                            Using backup rules
                          </span>
                        ) : null}
                      </div>
                      <p className="text-[12px] text-slate-200">{d.note}</p>
                      <div className="grid grid-cols-2 gap-1.5 font-mono tabular-nums">
                        <div className="rounded-lg border border-slate-400/12 bg-[#101726]/85 p-2">
                          <div className="font-sans text-[9.5px] uppercase tracking-wider text-slate-400">
                            Budget (Before → After)
                          </div>
                          <div className="text-[11px] font-bold text-slate-100">
                            {fmtINRExact(d.budget_before)} → {fmtINRExact(d.budget_after)}
                          </div>
                        </div>
                        <div className="rounded-lg border border-slate-400/12 bg-[#101726]/85 p-2">
                          <div className="font-sans text-[9.5px] uppercase tracking-wider text-slate-400">
                            Expected Views Delta
                          </div>
                          <div
                            className={`text-[11px] font-bold ${
                              viewsDelta >= 0 ? "text-emerald-300" : "text-rose-300"
                            }`}
                          >
                            {fmtSignedViews(viewsDelta)} ({fmtPct(d.reach_retained_pct, 1)} kept)
                          </div>
                          <div className="text-[10px] text-slate-400">
                            {fmtViews(d.views_before)} → {fmtViews(d.views_after)}
                          </div>
                        </div>
                        <div className="rounded-lg border border-slate-400/12 bg-[#101726]/85 p-2">
                          <div className="font-sans text-[9.5px] uppercase tracking-wider text-slate-400">
                            Downside Floor (Low80)
                          </div>
                          <div
                            className={`text-[11px] font-bold ${
                              (floorDelta ?? 0) >= 0 ? "text-emerald-300" : "text-amber-200"
                            }`}
                          >
                            {floorDelta !== undefined ? fmtPct(floorDelta, 1, true) : "—"}
                          </div>
                          {d.low80_before !== undefined && d.low80_after !== undefined ? (
                            <div className="text-[10px] text-slate-400">
                              {fmtViews(d.low80_before)} → {fmtViews(d.low80_after)}
                            </div>
                          ) : null}
                        </div>
                        <div className="rounded-lg border border-slate-400/12 bg-[#101726]/85 p-2">
                          <div className="font-sans text-[9.5px] uppercase tracking-wider text-slate-400">
                            Avg Reliability
                          </div>
                          <div
                            className={`text-[11px] font-bold ${
                              (trustDelta ?? 0) >= 0 ? "text-emerald-300" : "text-amber-200"
                            }`}
                          >
                            {d.avg_trust_before !== undefined && d.avg_trust_after !== undefined
                              ? `${d.avg_trust_before.toFixed(2)} → ${d.avg_trust_after.toFixed(2)}`
                              : "—"}
                          </div>
                          {d.creators_before !== undefined && d.creators_after !== undefined ? (
                            <div className="text-[10px] text-slate-400">
                              {d.creators_before} → {d.creators_after} creators
                            </div>
                          ) : null}
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                        <span className="text-[10px] uppercase tracking-wider text-slate-400">Added:</span>
                        {d.added.length ? (
                          d.added.map((id) => (
                            <button
                              key={`a-${id}`}
                              type="button"
                              onClick={() => onInspect(id)}
                              className="cursor-pointer rounded border border-emerald-500/40 bg-emerald-500/12 px-1.5 py-0.5 font-mono font-semibold text-emerald-200"
                            >
                              +{id}
                            </button>
                          ))
                        ) : (
                          <span className="text-slate-500">None</span>
                        )}
                        <span className="ml-2 text-[10px] uppercase tracking-wider text-slate-400">Removed:</span>
                        {d.dropped.length ? (
                          d.dropped.map((id) => (
                            <button
                              key={`d-${id}`}
                              type="button"
                              onClick={() => onInspect(id)}
                              className="cursor-pointer rounded border border-rose-500/40 bg-rose-500/12 px-1.5 py-0.5 font-mono font-semibold text-rose-200"
                            >
                              −{id}
                            </button>
                          ))
                        ) : (
                          <span className="text-slate-500">None</span>
                        )}
                      </div>
                    </div>
                  );
                })()
              ) : null}
            </div>
          ))
        )}
      </div>

      {/* Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(input);
        }}
        className="flex gap-2 border-t border-slate-400/12 pt-2.5"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder='Try "budget 6 lakh kar do", "C302 ko kyun nahi liya", or "risky creators hata do"…'
          className="min-w-0 flex-1 rounded-xl border border-slate-400/20 bg-[#090d16] px-3 py-2 text-[12.5px] text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/50 focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="inline-flex cursor-pointer items-center gap-1 rounded-xl bg-cyan-400 px-3 py-2 text-[12px] font-semibold text-[#04141b] hover:bg-cyan-300 disabled:cursor-not-allowed disabled:opacity-45"
        >
          <Send className="h-3.5 w-3.5" />
          <span>Run</span>
        </button>
      </form>
    </aside>
  );
}
