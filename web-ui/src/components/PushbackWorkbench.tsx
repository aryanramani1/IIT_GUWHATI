"use client";

import { useState, useRef, useLayoutEffect, useEffect } from "react";
import gsap from "gsap";
import { Scissors, Send, Trash2 } from "lucide-react";
import type { BlockingRule, CreatorRecord, EngineState, PlanRequest, PushbackThreadItem } from "@/lib/types";
import {
  fmtINRExact,
  fmtPct,
  fmtSignedViews,
  getCreatorBlockingRulesClient,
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
      [...suggestedPrompts.slice(0, 2), ...DEFAULT_PROMPTS]
        .map((s) => s.trim())
        .filter(Boolean)
        .map((s) => [s.toLowerCase(), s])
    ).values()
  ).slice(0, 6);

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
          { opacity: 0, y: 6 },
          { opacity: 1, y: 0, duration: 0.22, ease: "power2.out" }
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
    <section
      id="pushback-section"
      className="flex min-w-0 flex-col gap-3 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-[14px] font-semibold text-[#1a1a1a] dark:text-white">
            Why Not? / Budget Cut Diff
          </h2>
          <p className="text-[12px] text-[#616161] dark:text-[#a1a1aa]">
            Test English or Hinglish pushback in real time
          </p>
        </div>
        {entries.length > 0 ? (
          <button
            type="button"
            onClick={onClear}
            title="Clear pushback log"
            aria-label="Clear pushback log"
            className="sir-transition cursor-pointer rounded-lg border border-[#e3e3e3] p-1 text-[#616161] hover:text-[#1a1a1a] dark:border-[#2e2e34] dark:text-[#a1a1aa] dark:hover:text-white"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>

      {/* Quick Action Button matching Stitch */}
      <button
        type="button"
        disabled={busy}
        onClick={() => submit("budget 6 lakh kar do")}
        className="sir-transition inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-[#c9cccf] bg-white px-3.5 py-2 text-[12.5px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] active:scale-[0.98] disabled:opacity-50 dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5] dark:hover:bg-[#2e2e34]"
      >
        <Scissors className="h-3.5 w-3.5" aria-hidden="true" />
        <span>Apply ₹6L Hinglish Pushback Diff</span>
      </button>

      {/* Preset Chips (neutral monochrome bordered buttons) */}
      <div className="flex flex-wrap gap-1.5">
        {prompts.map((text) => (
          <button
            key={text}
            type="button"
            disabled={busy}
            onClick={() => submit(text)}
            className="sir-transition cursor-pointer rounded-[10px] border border-[#e3e3e3] bg-[#f7f7f7] px-2.5 py-1 text-[11.5px] font-medium text-[#303030] hover:border-[#c9cccf] hover:bg-white disabled:opacity-50 dark:border-[#2e2e34] dark:bg-[#18181b] dark:text-[#d4d4d8] dark:hover:bg-[#26262b]"
          >
            {text}
          </button>
        ))}
      </div>

      {/* Thread Feed */}
      <div
        ref={feedRef}
        aria-live="polite"
        className="flex max-h-[340px] flex-col gap-2.5 overflow-y-auto pr-0.5"
      >
        {!entries.length ? (
          <div className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 text-[12.5px] text-[#616161] dark:border-[#2e2e34] dark:bg-[#18181b] dark:text-[#a1a1aa]">
            Ask <span className="font-mono text-[#1a1a1a] dark:text-white">Why not C302?</span> to compute exact break-even negotiation fees, or type{" "}
            <span className="font-mono text-[#1a1a1a] dark:text-white">budget 6 lakh kar do</span> for a Before/After diff.
          </div>
        ) : (
          entries.map((entry) => (
            <div key={entry.id} data-wb-entry className="flex flex-col gap-1.5">
              <div className="max-w-[90%] self-end rounded-lg bg-[#1f1f1f] px-3 py-1.5 text-[12px] font-medium text-white dark:bg-[#f4f4f5] dark:text-[#111113]">
                {entry.message}
              </div>

              {entry.status === "pending" ? (
                <div className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-2.5 text-[12px] text-[#616161] dark:border-[#2e2e34] dark:bg-[#18181b] dark:text-[#a1a1aa]">
                  Computing counterfactual…
                </div>
              ) : entry.status === "error" ? (
                <div className="flex items-start gap-2 rounded-lg border border-[#c9cccf] bg-[#f7f7f7] p-2.5 text-[12px] text-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#18181b] dark:text-[#f4f4f5]">
                  <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[#b45309]" />
                  <span>{entry.error}</span>
                </div>
              ) : entry.response?.action === "clarification" ? (
                <div className="flex flex-col gap-2 rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 text-[12px] text-[#1a1a1a] dark:border-[#2e2e34] dark:bg-[#18181b] dark:text-[#f4f4f5]">
                  <p className="font-medium leading-relaxed">
                    {entry.response.clarifying_question.question}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {entry.response.clarifying_question.options.map((opt) => (
                      <button
                        key={opt.label}
                        type="button"
                        onClick={() => onAnswerClarification(opt.patch)}
                        className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[11px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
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
                    <div className="flex flex-col gap-2 rounded-lg border border-[#c9cccf] bg-[#f7f7f7] p-3 text-[12px] text-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#18181b] dark:text-[#f4f4f5]">
                      <div className="flex items-center gap-1.5 font-semibold">
                        <span className="h-1.5 w-1.5 rounded-full bg-[#b45309]" />
                        <span>Confirm including {cr.creator_id}</span>
                      </div>
                      {entry.cancelled ? (
                        <p className="text-[#616161] dark:text-[#a1a1aa]">Cancelled.</p>
                      ) : entry.confirmed ? (
                        <p className="text-[#008060] dark:text-[#34d399]">Override applied.</p>
                      ) : (
                        <>
                          <ul className="list-disc space-y-0.5 pl-4 text-[11.5px] text-[#303030] dark:text-[#d4d4d8]">
                            {cr.blocking_rules.map((r) => (
                              <li key={r.code}>{r.reason}</li>
                            ))}
                          </ul>
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => onCancelOverride(entry.id)}
                              className="cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[11px] font-medium text-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => onConfirmOverride(entry.id, entry.message, cr.creator_id)}
                              className="cursor-pointer rounded-[10px] bg-[#1f1f1f] px-2.5 py-1 text-[11px] font-semibold text-white dark:bg-[#f4f4f5] dark:text-[#111113]"
                            >
                              Confirm override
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
                  const blockingRules = cf.blocking_rules ?? [];
                  const isConfirming =
                    confirmInclude?.entryId === entry.id && confirmInclude.creatorId === cf.creator_id;
                  return (
                    <div className="flex flex-col gap-2 rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 text-[12px] dark:border-[#2e2e34] dark:bg-[#18181b]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-[#1a1a1a] dark:text-white">
                          {cf.creator_id}
                        </span>
                        <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2 py-0.5 text-[11px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${
                              blockingRules.length > 0 ? "bg-[#b45309]" : "bg-[#008060]"
                            }`}
                          />
                          {blockingRules.length > 0 ? "Rule blocked" : "Eligible"}
                        </span>
                      </div>
                      <p className="leading-relaxed text-[#303030] dark:text-[#d4d4d8]">
                        {cf.error || cf.verdict || cf.message}
                      </p>
                      {neg.reachable && neg.break_even_price_inr ? (
                        <div className="space-y-1 rounded-md border border-[#e3e3e3] bg-white p-2.5 font-mono text-[11.5px] tabular-nums dark:border-[#2e2e34] dark:bg-[#202024]">
                          <div className="flex justify-between">
                            <span className="font-sans text-[#616161] dark:text-[#a1a1aa]">Current fee</span>
                            <span className="font-semibold text-[#1a1a1a] dark:text-white">
                              {fmtINRExact(neg.current_price_inr)}
                            </span>
                          </div>
                          <div className="flex justify-between">
                            <span className="font-sans text-[#616161] dark:text-[#a1a1aa]">Break-even target</span>
                            <span className="font-semibold text-[#008060] dark:text-[#34d399]">
                              {fmtINRExact(neg.break_even_price_inr)} ({fmtPct(neg.discount_needed_pct, 1)} off)
                            </span>
                          </div>
                        </div>
                      ) : null}

                      {isConfirming ? (
                        <div className="rounded-md border border-[#c9cccf] bg-white p-2.5 text-[11.5px] dark:border-[#3f3f46] dark:bg-[#202024]">
                          <p className="font-semibold text-[#1a1a1a] dark:text-white">
                            Confirm override for {cf.creator_id}
                          </p>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[#303030] dark:text-[#d4d4d8]">
                            {confirmInclude.rules.map((r) => (
                              <li key={r.code}>{r.reason}</li>
                            ))}
                          </ul>
                          <div className="mt-2 flex justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setConfirmInclude(null)}
                              className="cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[11px] font-medium text-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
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
                              className="cursor-pointer rounded-[10px] bg-[#1f1f1f] px-2.5 py-1 text-[11px] font-semibold text-white dark:bg-[#f4f4f5] dark:text-[#111113]"
                            >
                              Confirm include
                            </button>
                          </div>
                        </div>
                      ) : null}

                      <div className="flex justify-between gap-2 pt-0.5">
                        <button
                          type="button"
                          onClick={() => onInspect(cf.creator_id)}
                          className="cursor-pointer text-[11.5px] font-medium text-[#4a4a4a] underline-offset-2 hover:underline dark:text-[#b4b4be]"
                        >
                          Inspect
                        </button>
                        {!cf.already_in_plan && !cf.error ? (
                          <button
                            type="button"
                            onClick={() => {
                              const liveRules = getCreatorBlockingRulesClient(
                                creatorsMap.get(cf.creator_id),
                                engineState,
                                minPoolPrice
                              );
                              if (liveRules.length > 0) {
                                setConfirmInclude({ entryId: entry.id, creatorId: cf.creator_id, rules: liveRules });
                              } else {
                                onForceInclude(cf.creator_id);
                              }
                            }}
                            className="cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[11px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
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
                  return (
                    <div
                      data-before-after-diff
                      className="flex flex-col gap-2 rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 text-[12.5px] dark:border-[#2e2e34] dark:bg-[#18181b]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-[#1a1a1a] dark:text-white">
                          Before vs. After Diff
                        </span>
                        <span className="inline-flex items-center gap-1 rounded bg-[#f1f2f4] px-2 py-0.5 text-[11px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#008060]" />
                          Updated
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-[#616161] dark:text-[#a1a1aa]">Budget (₹)</span>
                        <span className="font-mono font-semibold text-[#1a1a1a] tabular-nums dark:text-white">
                          {fmtINRExact(d.budget_before)} → {fmtINRExact(d.budget_after)}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-[#616161] dark:text-[#a1a1aa]">Likely views delta</span>
                        <span className="font-mono text-[#1a1a1a] tabular-nums dark:text-[#f4f4f5]">
                          {fmtSignedViews(viewsDelta)} ({fmtPct(d.reach_retained_pct, 1)} kept)
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-[#616161] dark:text-[#a1a1aa]">Downside floor</span>
                        <span className="font-mono font-semibold text-[#008060] tabular-nums dark:text-[#34d399]">
                          {d.downside_floor_delta_pct !== undefined
                            ? fmtPct(d.downside_floor_delta_pct, 1, true)
                            : "—"}
                        </span>
                      </div>
                      {d.avg_trust_before !== undefined && d.avg_trust_after !== undefined ? (
                        <div className="flex justify-between gap-2">
                          <span className="text-[#616161] dark:text-[#a1a1aa]">Avg reliability</span>
                          <span className="font-mono text-[#1a1a1a] tabular-nums dark:text-[#f4f4f5]">
                            {d.avg_trust_before.toFixed(3)} → {d.avg_trust_after.toFixed(3)}
                          </span>
                        </div>
                      ) : null}
                      {d.dropped.length || d.added.length ? (
                        <div className="flex flex-wrap gap-1.5 border-t border-[#ebebeb] pt-2 dark:border-[#2e2e34]">
                          {d.added.map((id) => (
                            <button
                              key={`a-${id}`}
                              type="button"
                              onClick={() => onInspect(id)}
                              className="cursor-pointer rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[11px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]"
                            >
                              +{id}
                            </button>
                          ))}
                          {d.dropped.map((id) => (
                            <button
                              key={`d-${id}`}
                              type="button"
                              onClick={() => onInspect(id)}
                              className="cursor-pointer rounded bg-[#f1f2f4] px-2 py-0.5 font-mono text-[11px] font-medium text-[#616161] dark:bg-[#2a2a30] dark:text-[#a1a1aa]"
                            >
                              −{id}
                            </button>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  );
                })()
              ) : null}
            </div>
          ))
        )}
      </div>

      {/* Input Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(input);
        }}
        className="flex gap-2 border-t border-[#ebebeb] pt-2.5 dark:border-[#2e2e34]"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder='e.g. "budget 6 lakh kar do"…'
          className="min-w-0 flex-1 rounded-lg border border-[#c9cccf] bg-white px-3 py-1.5 text-[12.5px] text-[#1a1a1a] placeholder:text-[#616161] focus:border-[#1a1a1a] focus:outline-none dark:border-[#3f3f46] dark:bg-[#18181b] dark:text-white dark:placeholder:text-[#8e8e98]"
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="sir-transition inline-flex cursor-pointer items-center gap-1 rounded-[10px] bg-[#1f1f1f] px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-[#303030] active:scale-[0.98] disabled:opacity-45 dark:bg-[#f4f4f5] dark:text-[#111113]"
        >
          <Send className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Run</span>
        </button>
      </form>
    </section>
  );
}
