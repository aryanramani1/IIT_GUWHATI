"use client";

import { useState, useRef, useLayoutEffect } from "react";
import gsap from "gsap";
import { ChevronDown, ChevronUp, RotateCcw, Search, SlidersHorizontal, X, Zap } from "lucide-react";
import type { ClarifyingQuestion, EngineState, ParserMeta, PlanRequest } from "@/lib/types";
import { fmtINRExact, fmtViews, formatNiche, NICHE_OPTIONS } from "@/lib/format";

interface GoalCompilerBarProps {
  state: EngineState;
  goalDraft: string;
  onGoalDraftChange: (v: string) => void;
  busy: boolean;
  errorMsg: string | null;
  hasLastGood: boolean;
  parserMeta?: ParserMeta | null;
  clarifyingQuestion?: ClarifyingQuestion | null;
  onCompileGoal: (goalText: string) => void;
  onApplyManual: (overrides: Partial<PlanRequest>) => void;
  onAnswerClarification: (patch: Partial<PlanRequest>) => void;
  onReset: () => void;
  onUndoError: () => void;
  onDismissError: () => void;
}

const GOAL_PRESETS = [
  { label: "Sunscreen launch • ₹10L", text: "10L skincare launch, balanced risk, no ad fatigue" },
  { label: "Tech drop • ₹8L", text: "8L tech launch, max 2L per creator, balanced risk" },
  { label: "Fitness push • ₹12L", text: "12L fitness campaign, safe floor, avoid fading" },
];

const RISK_SEGMENTS = [
  { label: "Conservative", value: 0.65 },
  { label: "Balanced", value: 0.35 },
  { label: "Aggressive", value: 0.15 },
];

export function GoalCompilerBar({
  state,
  goalDraft,
  onGoalDraftChange,
  busy,
  errorMsg,
  hasLastGood,
  parserMeta,
  clarifyingQuestion,
  onCompileGoal,
  onApplyManual,
  onAnswerClarification,
  onReset,
  onUndoError,
  onDismissError,
}: GoalCompilerBarProps) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const drawerRef = useRef<HTMLDivElement>(null);

  const [budget, setBudget] = useState(state.budget_inr);
  const [niche, setNiche] = useState(state.target_niche);
  const [risk, setRisk] = useState(state.risk_aversion);
  const [capPct, setCapPct] = useState(Math.round(state.max_budget_share * 100));
  const [minTrust, setMinTrust] = useState(state.min_trust);
  const [targetViews, setTargetViews] = useState(state.target_views ? String(state.target_views) : "");
  const [noFatigue, setNoFatigue] = useState(state.exclude_ad_fatigue);
  const [noFading, setNoFading] = useState(state.avoid_fading);
  const [overrideCap, setOverrideCap] = useState(false);

  const toggleDetails = () => {
    if (!detailsOpen) {
      setBudget(state.budget_inr);
      setNiche(state.target_niche);
      setRisk(state.risk_aversion);
      setCapPct(Math.round(state.max_budget_share * 100));
      setMinTrust(state.min_trust);
      setTargetViews(state.target_views ? String(state.target_views) : "");
      setNoFatigue(state.exclude_ad_fatigue);
      setNoFading(state.avoid_fading);
    }
    setDetailsOpen((prev) => !prev);
  };

  useLayoutEffect(() => {
    const el = drawerRef.current;
    if (!el) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        if (detailsOpen) {
          gsap.fromTo(
            el,
            { opacity: 0, y: -6 },
            { opacity: 1, y: 0, duration: 0.2, ease: "power2.out" }
          );
        }
      });
    }, el);
    return () => ctx.revert();
  }, [detailsOpen]);

  const activeConstraintLabels: Array<{ key: string; label: string; onRemove?: () => void }> = [];
  if (state.target_niche && state.target_niche !== "all") {
    activeConstraintLabels.push({
      key: "niche",
      label: formatNiche(state.target_niche),
      onRemove: () => onApplyManual({ target_niche: "all" }),
    });
  }
  if (state.min_trust > 0) {
    activeConstraintLabels.push({
      key: "trust",
      label: `Trust >= ${state.min_trust.toFixed(2)}`,
      onRemove: () => onApplyManual({ min_trust: 0 }),
    });
  }
  if (state.target_views && state.target_views > 0) {
    activeConstraintLabels.push({
      key: "target",
      label: `Target ${fmtViews(state.target_views)}`,
      onRemove: () => onApplyManual({ target_views: null }),
    });
  }
  if (state.exclude_ad_fatigue) {
    activeConstraintLabels.push({
      key: "fatigue",
      label: "No ad fatigue",
      onRemove: () => onApplyManual({ exclude_ad_fatigue: false }),
    });
  }
  if (state.avoid_fading) {
    activeConstraintLabels.push({
      key: "fading",
      label: "Avoid fading",
      onRemove: () => onApplyManual({ avoid_fading: false }),
    });
  }
  state.force_include.forEach((id) => {
    activeConstraintLabels.push({
      key: `force-${id}`,
      label: `Force ${id}`,
      onRemove: () =>
        onApplyManual({ force_include: state.force_include.filter((x) => x !== id) }),
    });
  });
  (state.manual_exclude ?? []).forEach((id) => {
    activeConstraintLabels.push({
      key: `excl-${id}`,
      label: `Exclude ${id}`,
      onRemove: () => {
        const next = (state.manual_exclude ?? []).filter((x) => x !== id);
        onApplyManual({ exclude: next, manual_exclude: next });
      },
    });
  });

  const activeRiskIdx = RISK_SEGMENTS.reduce(
    (bestIdx, seg, idx) =>
      Math.abs(seg.value - state.risk_aversion) <
      Math.abs(RISK_SEGMENTS[bestIdx].value - state.risk_aversion)
        ? idx
        : bestIdx,
    1
  );

  return (
    <section
      id="goal-section"
      data-gsap-reveal
      className="flex flex-col gap-3 rounded-xl border border-[#e3e3e3] bg-white p-4 dark:border-[#2e2e34] dark:bg-[#202024]"
    >
      {/* Neutral error banner (zero pastel fill) */}
      {errorMsg ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#c9cccf] bg-[#f7f7f7] px-3.5 py-2.5 text-[13px] text-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#18181b] dark:text-[#f4f4f5]"
        >
          <div className="flex min-w-0 items-center gap-2">
            <span className="h-2 w-2 shrink-0 rounded-full bg-[#b45309]" />
            <span className="font-medium">{errorMsg}</span>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {hasLastGood ? (
              <button
                type="button"
                onClick={onUndoError}
                className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
              >
                Restore Valid
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => onApplyManual({ override_cap: true, max_budget_share: 1.0 })}
              className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
            >
              Override Cap
            </button>
            <button
              type="button"
              onClick={onReset}
              className="sir-transition cursor-pointer rounded-[10px] bg-[#1f1f1f] px-2.5 py-1 text-[12px] font-medium text-white hover:bg-[#303030] dark:bg-[#f4f4f5] dark:text-[#111113]"
            >
              Reset
            </button>
            <button
              type="button"
              onClick={onDismissError}
              aria-label="Dismiss error"
              className="cursor-pointer rounded p-1 text-[#616161] hover:text-[#1a1a1a] dark:text-[#a1a1aa]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ) : null}

      {/* Top Row: Search Box + Cap + Risk Toggle + Generate Plan + Details */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onCompileGoal(goalDraft.trim());
        }}
        className="flex flex-col gap-3 lg:flex-row lg:items-center"
      >
        <div className="min-w-0 flex-1">
          <label htmlFor="goal-input" className="sr-only">
            Campaign goal
          </label>
          <div className="sir-transition flex items-center gap-2 rounded-lg border border-[#8a8a8a] bg-white px-3 py-2 focus-within:border-[#1a1a1a] focus-within:ring-1 focus-within:ring-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#18181b] dark:focus-within:border-[#f4f4f5] dark:focus-within:ring-[#f4f4f5]">
            <Search className="h-4 w-4 shrink-0 text-[#616161] dark:text-[#a1a1aa]" aria-hidden="true" />
            <input
              id="goal-input"
              value={goalDraft}
              onChange={(e) => onGoalDraftChange(e.target.value)}
              placeholder='Describe your goal… e.g. "10L skincare launch, balanced risk, no ad fatigue"'
              className="w-full border-0 bg-transparent p-0 text-[14px] text-[#1a1a1a] placeholder:text-[#616161] focus:outline-none focus:ring-0 dark:text-[#f4f4f5] dark:placeholder:text-[#8e8e98]"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-[#dcdcdc] bg-[#f7f7f7] px-3 py-2 dark:border-[#3f3f46] dark:bg-[#18181b]">
            <span className="text-[12px] font-medium text-[#616161] dark:text-[#a1a1aa]">Cap</span>
            <span className="font-mono text-[13px] font-semibold text-[#1a1a1a] tabular-nums dark:text-white">
              {fmtINRExact(state.budget_inr)}
            </span>
          </div>

          <div
            className="flex items-center rounded-[12px] border border-[#dcdcdc] bg-[#f1f1f1] p-0.5 dark:border-[#3f3f46] dark:bg-[#18181b]"
            role="group"
            aria-label="Risk posture"
          >
            {RISK_SEGMENTS.map((seg, idx) => {
              const active = idx === activeRiskIdx;
              return (
                <button
                  key={seg.label}
                  type="button"
                  disabled={busy}
                  aria-pressed={active}
                  onClick={() => onApplyManual({ risk_aversion: seg.value })}
                  className={`sir-transition cursor-pointer rounded-[10px] px-3 py-1.5 text-[12px] disabled:opacity-50 ${
                    active
                      ? "bg-white font-semibold text-[#1a1a1a] shadow-sm dark:bg-[#2e2e34] dark:text-white"
                      : "font-medium text-[#616161] hover:text-[#1a1a1a] dark:text-[#a1a1aa] dark:hover:text-white"
                  }`}
                >
                  {seg.label}
                </button>
              );
            })}
          </div>

          <button
            type="submit"
            disabled={busy}
            className="sir-transition inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-[10px] bg-[#1f1f1f] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#303030] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 dark:bg-[#f4f4f5] dark:text-[#111113] dark:hover:bg-[#e4e4e7]"
          >
            <Zap className="h-4 w-4" aria-hidden="true" />
            <span>{busy ? "Solving…" : "Generate Plan"}</span>
          </button>

          <button
            type="button"
            aria-expanded={detailsOpen}
            onClick={toggleDetails}
            className="sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#c9cccf] bg-white px-3 py-2 text-[12.5px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5] dark:hover:bg-[#2e2e34]"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Filters</span>
            {activeConstraintLabels.length > 0 ? (
              <span className="rounded bg-[#f1f2f4] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
                {activeConstraintLabels.length}
              </span>
            ) : null}
            {detailsOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        </div>
      </form>

      {/* Presets Row (exact Stitch monochrome active / bordered white inactive) */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[12px] font-medium text-[#616161] dark:text-[#a1a1aa]">Presets:</span>
        {GOAL_PRESETS.map((p) => {
          const isActive = goalDraft.trim().toLowerCase() === p.text.toLowerCase();
          return (
            <button
              key={p.label}
              type="button"
              disabled={busy}
              onClick={() => {
                onGoalDraftChange(p.text);
                onCompileGoal(p.text);
              }}
              className={`sir-transition cursor-pointer rounded-[10px] px-3 py-1.5 text-[12px] font-medium disabled:opacity-50 ${
                isActive
                  ? "bg-[#1f1f1f] text-white dark:bg-[#f4f4f5] dark:text-[#111113]"
                  : "border border-[#c9cccf] bg-white text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5] dark:hover:bg-[#2e2e34]"
              }`}
            >
              {p.label}
            </button>
          );
        })}

        {state.budget_assumed ? (
          <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
            <span className="h-1.5 w-1.5 rounded-full bg-[#b45309]" />
            Budget assumed ({fmtINRExact(state.budget_inr)})
          </span>
        ) : null}

        {parserMeta?.fallback_used ? (
          <span className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] dark:bg-[#2a2a30] dark:text-[#f4f4f5]">
            <span className="h-1.5 w-1.5 rounded-full bg-[#b45309]" />
            Parsed with backup rules
          </span>
        ) : null}
      </div>

      {/* Neutral Clarifying Question */}
      {clarifyingQuestion ? (
        <div
          role="status"
          className="flex flex-col gap-2.5 rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] px-3.5 py-3 text-[13px] text-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#18181b] dark:text-[#f4f4f5]"
        >
          <div className="flex items-start gap-2">
            <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-[#b45309]" />
            <span className="font-medium leading-relaxed">{clarifyingQuestion.question}</span>
          </div>
          <div className="flex flex-wrap gap-1.5 pl-4">
            {clarifyingQuestion.options.map((opt) => (
              <button
                key={opt.label}
                type="button"
                disabled={busy}
                onClick={() => onAnswerClarification(opt.patch)}
                className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-3 py-1 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] disabled:opacity-50 dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5] dark:hover:bg-[#2e2e34]"
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {/* Collapsible Advanced Filters */}
      {detailsOpen ? (
        <div ref={drawerRef} className="space-y-3 border-t border-[#ebebeb] pt-3 dark:border-[#2e2e34]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {activeConstraintLabels.map((chip) => (
                <span
                  key={chip.key}
                  className="inline-flex items-center gap-1.5 rounded bg-[#f1f2f4] px-2.5 py-1 font-mono text-[11.5px] font-medium text-[#1a1a1a] tabular-nums dark:bg-[#2a2a30] dark:text-[#f4f4f5]"
                >
                  <span>{chip.label}</span>
                  {chip.onRemove ? (
                    <button
                      type="button"
                      onClick={chip.onRemove}
                      aria-label={`Remove ${chip.label}`}
                      className="cursor-pointer rounded p-0.5 text-[#616161] hover:text-[#1a1a1a] dark:text-[#a1a1aa] dark:hover:text-white"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  ) : null}
                </span>
              ))}
            </div>

            <button
              type="button"
              onClick={onReset}
              disabled={busy}
              className="sir-transition inline-flex cursor-pointer items-center gap-1 rounded-[10px] border border-[#c9cccf] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] disabled:opacity-50 dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
            >
              <RotateCcw className="h-3 w-3" />
              <span>Reset filters</span>
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 dark:border-[#2e2e34] dark:bg-[#18181b]">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#a1a1aa]">
                  Budget (₹)
                </label>
                <span className="font-mono text-[12px] font-semibold text-[#1a1a1a] tabular-nums dark:text-white">
                  {fmtINRExact(budget)}
                </span>
              </div>
              <input
                type="range"
                className="quant-range"
                min={50000}
                max={Math.max(2500000, budget)}
                step={50000}
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
              />
              <input
                type="number"
                className="mt-2 w-full rounded-lg border border-[#c9cccf] bg-white px-2.5 py-1 font-mono text-[12px] text-[#1a1a1a] tabular-nums focus:border-[#1a1a1a] focus:outline-none dark:border-[#3f3f46] dark:bg-[#202024] dark:text-white"
                min={50000}
                max={5000000}
                step={25000}
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value) || 1000000)}
              />
            </div>

            <div className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 dark:border-[#2e2e34] dark:bg-[#18181b]">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#a1a1aa]">
                  Category (7)
                </label>
              </div>
              <select
                value={niche}
                onChange={(e) => setNiche(e.target.value)}
                className="w-full rounded-lg border border-[#c9cccf] bg-white px-2.5 py-1.5 text-[12.5px] text-[#1a1a1a] focus:border-[#1a1a1a] focus:outline-none dark:border-[#3f3f46] dark:bg-[#202024] dark:text-white"
              >
                {NICHE_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
              <p className="mt-2 text-[11px] text-[#616161] dark:text-[#8e8e98]">
                Enforces brand-fit exclusions via optimizer.
              </p>
            </div>

            <div className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 dark:border-[#2e2e34] dark:bg-[#18181b]">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#a1a1aa]">
                  Max Per Creator
                </label>
                <span className="font-mono text-[12px] font-semibold text-[#1a1a1a] tabular-nums dark:text-white">
                  {capPct}%
                </span>
              </div>
              <input
                type="range"
                className="quant-range"
                min={15}
                max={100}
                step={5}
                value={capPct}
                onChange={(e) => setCapPct(Number(e.target.value))}
              />
              <p className="mt-2 text-[11px] text-[#616161] tabular-nums dark:text-[#8e8e98]">
                Cap: {fmtINRExact((budget * capPct) / 100)}
              </p>
            </div>

            <div className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 dark:border-[#2e2e34] dark:bg-[#18181b]">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#a1a1aa]">
                  Min Reliability
                </label>
                <span className="font-mono text-[12px] font-semibold text-[#1a1a1a] tabular-nums dark:text-white">
                  {minTrust.toFixed(2)}
                </span>
              </div>
              <input
                type="range"
                className="quant-range"
                min={0}
                max={1}
                step={0.05}
                value={minTrust}
                onChange={(e) => setMinTrust(Number(e.target.value))}
              />
              <p className="mt-2 text-[11px] text-[#616161] dark:text-[#8e8e98]">
                0.90+ keeps only clean histories.
              </p>
            </div>

            <div className="rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 dark:border-[#2e2e34] dark:bg-[#18181b]">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#a1a1aa]">
                  Target Views
                </label>
                <span className="font-mono text-[11px] text-[#616161] dark:text-[#a1a1aa]">
                  {Number(targetViews) > 0 ? fmtViews(Number(targetViews)) : "Optional"}
                </span>
              </div>
              <input
                type="number"
                placeholder="Optional view target"
                min={0}
                step={100000}
                value={targetViews}
                onChange={(e) => setTargetViews(e.target.value)}
                className="w-full rounded-lg border border-[#c9cccf] bg-white px-2.5 py-1.5 font-mono text-[12px] text-[#1a1a1a] tabular-nums placeholder:text-[#616161] focus:border-[#1a1a1a] focus:outline-none dark:border-[#3f3f46] dark:bg-[#202024] dark:text-white"
              />
            </div>

            <div className="flex flex-col justify-between gap-2 rounded-lg border border-[#e3e3e3] bg-[#f7f7f7] p-3 sm:col-span-2 lg:col-span-3 dark:border-[#2e2e34] dark:bg-[#18181b]">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#e3e3e3] bg-white px-2.5 py-2 text-[12.5px] text-[#1a1a1a] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#f4f4f5]">
                  <input
                    type="checkbox"
                    checked={noFatigue}
                    onChange={(e) => setNoFatigue(e.target.checked)}
                    className="h-3.5 w-3.5 accent-[#1f1f1f]"
                  />
                  <span>No ad fatigue</span>
                </label>
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#e3e3e3] bg-white px-2.5 py-2 text-[12.5px] text-[#1a1a1a] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#f4f4f5]">
                  <input
                    type="checkbox"
                    checked={noFading}
                    onChange={(e) => setNoFading(e.target.checked)}
                    className="h-3.5 w-3.5 accent-[#1f1f1f]"
                  />
                  <span>Avoid fading</span>
                </label>
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#e3e3e3] bg-white px-2.5 py-2 text-[12.5px] text-[#1a1a1a] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#f4f4f5]">
                  <input
                    type="checkbox"
                    checked={overrideCap}
                    onChange={(e) => setOverrideCap(e.target.checked)}
                    className="h-3.5 w-3.5 accent-[#1f1f1f]"
                  />
                  <span>Override cap</span>
                </label>
              </div>
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setDetailsOpen(false)}
                  className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-3 py-1.5 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
                >
                  Close
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    onApplyManual({
                      budget_inr: Math.round(budget),
                      target_niche: niche,
                      risk_aversion: risk,
                      max_budget_share: Number((capPct / 100).toFixed(2)),
                      min_trust: minTrust,
                      target_views: Number(targetViews) > 0 ? Math.round(Number(targetViews)) : null,
                      exclude_ad_fatigue: noFatigue,
                      avoid_fading: noFading,
                      override_cap: overrideCap,
                    });
                  }}
                  className="sir-transition cursor-pointer rounded-[10px] bg-[#1f1f1f] px-3.5 py-1.5 text-[12px] font-semibold text-white hover:bg-[#303030] disabled:opacity-50 dark:bg-[#f4f4f5] dark:text-[#111113]"
                >
                  Apply filters
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
