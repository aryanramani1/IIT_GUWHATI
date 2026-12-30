"use client";

import { useState, useRef, useLayoutEffect } from "react";
import gsap from "gsap";
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  HelpCircle,
  RotateCcw,
  Sparkles,
  Terminal,
  X,
} from "lucide-react";
import type { ClarifyingQuestion, EngineState, ParserMeta, PlanRequest } from "@/lib/types";
import { fmtINRExact, fmtViews, formatNiche, NICHE_OPTIONS } from "@/lib/format";

interface GoalCompilerBarProps {
  state: EngineState;
  goalDraft: string;
  onGoalDraftChange: (v: string) => void;
  activeLabel?: string;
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
  { label: "10L Skincare Clean", text: "10L skincare launch, balanced risk, no ad fatigue" },
  { label: "8L Tech Cap 2L", text: "8L tech launch, max 2L per creator, balanced risk" },
  { label: "Safe Fitness 12L", text: "12L fitness campaign, safe floor, avoid fading" },
];

export function GoalCompilerBar({
  state,
  goalDraft,
  onGoalDraftChange,
  activeLabel,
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
  // First screen: one goal box; all other controls stay collapsed under "Details"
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
            { opacity: 0, y: -8 },
            { opacity: 1, y: 0, duration: 0.28, ease: "power3.out" }
          );
        }
      });
    }, el);
    return () => ctx.revert();
  }, [detailsOpen]);

  const activeChips: Array<{ key: string; label: string; tone: string; onRemove?: () => void }> = [
    {
      key: "budget",
      label: `Budget ${fmtINRExact(state.budget_inr)}${state.budget_assumed ? " (assumed)" : ""}`,
      tone: state.budget_assumed
        ? "border-amber-400/40 bg-amber-400/12 text-amber-200"
        : "border-cyan-400/35 bg-cyan-400/10 text-cyan-100",
    },
    {
      key: "risk",
      label: `Risk ${Math.round(state.risk_aversion * 100)}%${activeLabel ? ` (${activeLabel})` : ""}`,
      tone: "border-cyan-400/35 bg-cyan-400/10 text-cyan-100",
    },
    {
      key: "cap",
      label: `Cap ${Math.round(state.max_budget_share * 100)}%`,
      tone: "border-slate-400/20 bg-slate-800/70 text-slate-200",
    },
  ];

  if (state.target_niche && state.target_niche !== "all") {
    activeChips.push({
      key: "niche",
      label: formatNiche(state.target_niche),
      tone: "border-cyan-400/35 bg-cyan-400/10 text-cyan-100",
      onRemove: () => onApplyManual({ target_niche: "all" }),
    });
  }
  if (state.min_trust > 0) {
    activeChips.push({
      key: "trust",
      label: `Reliability ≥ ${state.min_trust.toFixed(2)}`,
      tone: "border-emerald-400/35 bg-emerald-400/10 text-emerald-200",
      onRemove: () => onApplyManual({ min_trust: 0 }),
    });
  }
  if (state.target_views && state.target_views > 0) {
    activeChips.push({
      key: "target",
      label: `Target ${fmtViews(state.target_views)}`,
      tone: "border-indigo-400/35 bg-indigo-400/10 text-indigo-200",
      onRemove: () => onApplyManual({ target_views: null }),
    });
  }
  if (state.exclude_ad_fatigue) {
    activeChips.push({
      key: "fatigue",
      label: "No ad fatigue",
      tone: "border-amber-400/40 bg-amber-400/12 text-amber-200",
      onRemove: () => onApplyManual({ exclude_ad_fatigue: false }),
    });
  }
  if (state.avoid_fading) {
    activeChips.push({
      key: "fading",
      label: "Avoid fading",
      tone: "border-amber-400/40 bg-amber-400/12 text-amber-200",
      onRemove: () => onApplyManual({ avoid_fading: false }),
    });
  }
  state.force_include.forEach((id) => {
    activeChips.push({
      key: `force-${id}`,
      label: `Force ${id}`,
      tone: "border-emerald-400/40 bg-emerald-400/12 text-emerald-200",
      onRemove: () =>
        onApplyManual({ force_include: state.force_include.filter((x) => x !== id) }),
    });
  });
  (state.manual_exclude ?? []).forEach((id) => {
    activeChips.push({
      key: `excl-${id}`,
      label: `Exclude ${id}`,
      tone: "border-rose-400/40 bg-rose-400/12 text-rose-200",
      onRemove: () => {
        const next = (state.manual_exclude ?? []).filter((x) => x !== id);
        onApplyManual({ exclude: next, manual_exclude: next });
      },
    });
  });

  const removableCount = activeChips.filter((c) => c.onRemove).length;

  return (
    <section
      id="overview"
      data-gsap-reveal
      className="rounded-2xl border border-slate-400/15 bg-gradient-to-b from-[#101726]/95 to-[#0c1220]/95 p-3 shadow-[0_20px_50px_-30px_rgba(0,0,0,0.9)]"
    >
      {/* Inline error / infeasibility recovery */}
      {errorMsg ? (
        <div
          role="alert"
          className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-[12.5px] text-rose-100"
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span className="font-medium">{errorMsg}</span>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {hasLastGood ? (
              <button
                type="button"
                onClick={onUndoError}
                className="cursor-pointer rounded-lg border border-slate-400/25 bg-[#090d16]/70 px-2.5 py-1 text-[11.5px] font-medium text-slate-200 hover:bg-slate-800"
              >
                Restore Last Valid
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => onApplyManual({ override_cap: true, max_budget_share: 1.0 })}
              className="cursor-pointer rounded-lg border border-amber-400/40 bg-amber-500/15 px-2.5 py-1 text-[11.5px] font-medium text-amber-200 hover:bg-amber-500/25"
            >
              Override Cap
            </button>
            <button
              type="button"
              onClick={onReset}
              className="cursor-pointer rounded-lg border border-rose-400/40 bg-rose-500/20 px-2.5 py-1 text-[11.5px] font-semibold text-rose-100 hover:bg-rose-500/30"
            >
              Reset
            </button>
            <button
              type="button"
              onClick={onDismissError}
              aria-label="Dismiss error"
              className="cursor-pointer rounded-lg p-1 text-rose-300 hover:bg-rose-500/20"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ) : null}

      {/* Single Goal Box on First Screen */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onCompileGoal(goalDraft.trim());
        }}
        className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-400/15 bg-[#090d16] p-1.5 pl-3 focus-within:border-cyan-400/50 focus-within:ring-2 focus-within:ring-cyan-400/15"
      >
        <Terminal className="h-4 w-4 shrink-0 text-cyan-400" />
        <input
          aria-label="Campaign goal"
          value={goalDraft}
          onChange={(e) => onGoalDraftChange(e.target.value)}
          placeholder='Describe your campaign goal… e.g. "10L skincare launch, balanced risk, no ad fatigue"'
          className="min-w-[200px] flex-1 bg-transparent py-2 text-[14px] text-slate-100 placeholder:text-slate-500 focus:outline-none"
        />
        <div className="flex w-full items-center justify-end gap-1.5 sm:w-auto">
          <button
            type="submit"
            disabled={busy}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-gradient-to-r from-cyan-400 to-cyan-500 px-4 py-2 text-[12.5px] font-semibold text-[#04141b] shadow-[0_8px_20px_-10px_rgba(34,211,238,0.75)] transition-transform hover:brightness-105 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>{busy ? "Building…" : "Build plan"}</span>
          </button>
          <button
            type="button"
            aria-expanded={detailsOpen}
            onClick={toggleDetails}
            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3 py-2 text-[12.5px] font-medium transition-colors ${
              detailsOpen
                ? "border-cyan-400/45 bg-cyan-400/12 text-cyan-100"
                : "border-slate-400/20 bg-[#101726] text-slate-200 hover:border-slate-400/35"
            }`}
          >
            <span>Details</span>
            {removableCount > 0 ? (
              <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-cyan-400 px-1 font-mono text-[10px] font-bold text-[#04141b]">
                {removableCount}
              </span>
            ) : null}
            {detailsOpen ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </form>

      {/* Visible assumed-default notice (shown whenever default budget is assumed) */}
      {state.budget_assumed ? (
        <div
          role="status"
          className="mt-2.5 flex flex-wrap items-center gap-2 rounded-xl border border-amber-400/35 bg-amber-500/10 px-3 py-1.5 text-[12px] text-amber-100"
        >
          <span className="rounded-full border border-amber-400/45 bg-amber-500/20 px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider text-amber-200">
            assumed
          </span>
          <span>
            No budget was specified — using default{" "}
            <strong className="font-mono">{fmtINRExact(state.budget_inr)}</strong> (assumed).
          </span>
        </div>
      ) : null}

      {/* Visible LLM fallback notice (never fail silently) */}
      {parserMeta?.fallback_used ? (
        <div
          role="status"
          className="mt-2.5 flex flex-wrap items-center gap-2 rounded-xl border border-amber-400/35 bg-amber-500/10 px-3 py-2 text-[12px] text-amber-100"
        >
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" />
          <span>
            <strong>Using backup rules:</strong> The AI reader is unavailable right now
            {parserMeta.fallback_reason ? ` (${parserMeta.fallback_reason})` : ""}. Your goal was
            read with built-in rules; every number comes from our calculator.
          </span>
        </div>
      ) : null}

      {/* Single clarifying question (only shown when the answer would change the plan) */}
      {clarifyingQuestion ? (
        <div
          role="status"
          className="mt-2.5 flex flex-col gap-2.5 rounded-xl border border-cyan-400/40 bg-cyan-500/10 px-3.5 py-3 text-[12.5px] text-cyan-50"
        >
          <div className="flex items-start gap-2.5">
            <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
            <span className="font-medium leading-relaxed">{clarifyingQuestion.question}</span>
          </div>
          <div className="flex flex-wrap gap-1.5 pl-6">
            {clarifyingQuestion.options.map((opt) => (
              <button
                key={opt.label}
                type="button"
                disabled={busy}
                onClick={() => onAnswerClarification(opt.patch)}
                className="cursor-pointer rounded-full border border-cyan-400/45 bg-[#090d16]/80 px-3 py-1 text-[11.5px] font-medium text-cyan-100 transition-colors hover:bg-cyan-400/20 disabled:opacity-50"
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {/* All other controls live under "Details" */}
      {detailsOpen ? (
        <div ref={drawerRef} className="mt-3 space-y-3 border-t border-slate-400/12 pt-3">
          {/* Active Chips, Presets, and Reset */}
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <div className="flex flex-wrap items-center gap-1.5" aria-label="Active constraints">
              {activeChips.map((chip) => (
                <span
                  key={chip.key}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium tabular-nums ${chip.tone}`}
                >
                  <span>{chip.label}</span>
                  {chip.onRemove ? (
                    <button
                      type="button"
                      onClick={chip.onRemove}
                      aria-label={`Remove ${chip.label}`}
                      className="flex h-3.5 w-3.5 cursor-pointer items-center justify-center rounded-full bg-white/10 hover:bg-white/25"
                    >
                      <X className="h-2.5 w-2.5" />
                    </button>
                  ) : null}
                </span>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                Presets
              </span>
              {GOAL_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => {
                    onGoalDraftChange(p.text);
                    onCompileGoal(p.text);
                  }}
                  className="cursor-pointer rounded-full border border-slate-400/15 bg-slate-800/40 px-2.5 py-0.5 text-[11px] font-medium text-slate-300 transition-colors hover:border-cyan-400/40 hover:text-cyan-200"
                >
                  {p.label}
                </button>
              ))}
              <button
                type="button"
                onClick={onReset}
                disabled={busy}
                className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-slate-400/20 px-2.5 py-0.5 text-[11px] font-medium text-slate-300 hover:border-slate-400/35 hover:text-white disabled:opacity-50"
              >
                <RotateCcw className="h-3 w-3" />
                <span>Reset</span>
              </button>
            </div>
          </div>

          {/* Manual Constraint Grid */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/70 p-3">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Budget (INR)
                </label>
                <span className="font-mono text-[12px] font-semibold text-cyan-300 tabular-nums">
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
                className="mt-2 w-full rounded-lg border border-slate-400/20 bg-[#101726] px-2.5 py-1 font-mono text-[12px] text-slate-100 tabular-nums focus:border-cyan-400/50 focus:outline-none"
                min={50000}
                max={5000000}
                step={25000}
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value) || 1000000)}
              />
            </div>

            <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/70 p-3">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Category
                </label>
                <span className="font-mono text-[11px] text-slate-300">{formatNiche(niche)}</span>
              </div>
              <select
                value={niche}
                onChange={(e) => setNiche(e.target.value)}
                className="w-full rounded-lg border border-slate-400/20 bg-[#101726] px-2.5 py-1.5 text-[12.5px] text-slate-100 focus:border-cyan-400/50 focus:outline-none"
              >
                {NICHE_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
              <p className="mt-2 text-[11px] text-slate-500">
                Keeps only creators in this category (reset clears extra audience category).
              </p>
            </div>

            <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/70 p-3">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Risk preference
                </label>
                <span className="font-mono text-[12px] font-semibold text-cyan-300 tabular-nums">
                  {Math.round(risk * 100)}%
                </span>
              </div>
              <input
                type="range"
                className="quant-range"
                min={0}
                max={1}
                step={0.05}
                value={risk}
                onChange={(e) => setRisk(Number(e.target.value))}
              />
              <div className="mt-2 flex justify-between text-[10px] text-slate-500">
                <span>More upside</span>
                <span>Balanced</span>
                <span>Safer</span>
              </div>
            </div>

            <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/70 p-3">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Max per creator
                </label>
                <span className="font-mono text-[12px] font-semibold text-cyan-300 tabular-nums">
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
              <p className="mt-2 text-[11px] text-slate-500">
                No single creator above {fmtINRExact((budget * capPct) / 100)}.
              </p>
            </div>

            <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/70 p-3">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Minimum reliability
                </label>
                <span className="font-mono text-[12px] font-semibold text-emerald-300 tabular-nums">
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
              <p className="mt-2 text-[11px] text-slate-500">
                Set to 0.90+ to keep only clean histories.
              </p>
            </div>

            <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/70 p-3">
              <div className="mb-2 flex items-center justify-between">
                <label className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Target views
                </label>
                <span className="font-mono text-[11px] text-slate-300">
                  {Number(targetViews) > 0 ? fmtViews(Number(targetViews)) : "Auto"}
                </span>
              </div>
              <input
                type="number"
                placeholder="Auto (85% of expected)"
                min={0}
                step={100000}
                value={targetViews}
                onChange={(e) => setTargetViews(e.target.value)}
                className="w-full rounded-lg border border-slate-400/20 bg-[#101726] px-2.5 py-1.5 font-mono text-[12px] text-slate-100 tabular-nums placeholder:text-slate-500 focus:border-cyan-400/50 focus:outline-none"
              />
              <p className="mt-2 text-[11px] text-slate-500">
                Leave blank to use 85% of expected views (rounded to 100K).
              </p>
            </div>

            <div className="flex flex-col justify-between gap-2 rounded-xl border border-slate-400/12 bg-[#090d16]/70 p-3 sm:col-span-2 lg:col-span-2">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-400/12 bg-[#101726]/70 px-2.5 py-2 text-[12px] text-slate-200">
                  <input
                    type="checkbox"
                    checked={noFatigue}
                    onChange={(e) => setNoFatigue(e.target.checked)}
                    className="h-3.5 w-3.5 accent-cyan-400"
                  />
                  <span>No ad fatigue</span>
                </label>
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-400/12 bg-[#101726]/70 px-2.5 py-2 text-[12px] text-slate-200">
                  <input
                    type="checkbox"
                    checked={noFading}
                    onChange={(e) => setNoFading(e.target.checked)}
                    className="h-3.5 w-3.5 accent-cyan-400"
                  />
                  <span>Avoid fading</span>
                </label>
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-400/12 bg-[#101726]/70 px-2.5 py-2 text-[12px] text-slate-200">
                  <input
                    type="checkbox"
                    checked={overrideCap}
                    onChange={(e) => setOverrideCap(e.target.checked)}
                    className="h-3.5 w-3.5 accent-amber-400"
                  />
                  <span>Override cap</span>
                </label>
              </div>
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setDetailsOpen(false)}
                  className="cursor-pointer rounded-lg border border-slate-400/15 px-3 py-1.5 text-[12px] font-medium text-slate-300 hover:text-white"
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
                  className="cursor-pointer rounded-lg bg-cyan-400 px-3.5 py-1.5 text-[12px] font-semibold text-[#04141b] hover:bg-cyan-300 disabled:opacity-50"
                >
                  Apply changes
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
