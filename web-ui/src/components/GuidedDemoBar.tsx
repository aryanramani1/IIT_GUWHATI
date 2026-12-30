"use client";

import { Check, Play } from "lucide-react";

interface GuidedDemoBarProps {
  topExcludedId: string | null;
  activeStep: number;
  busy: boolean;
  cachedMode: boolean;
  hasPlan: boolean;
  onStep1: () => void;
  onStep2: (creatorId: string) => void;
  onStep3: () => void;
  onStep4: () => void;
  onStep5: () => void;
}

export function GuidedDemoBar({
  topExcludedId,
  activeStep,
  busy,
  cachedMode,
  hasPlan,
  onStep1,
  onStep2,
  onStep3,
  onStep4,
  onStep5,
}: GuidedDemoBarProps) {
  const step2Label = topExcludedId ? `Why not ${topExcludedId}?` : "Why not top excluded?";

  const steps = [
    {
      num: 1,
      label: "Skincare ₹10L Goal",
      onClick: onStep1,
      disabled: busy,
    },
    {
      num: 2,
      label: step2Label,
      onClick: () => {
        if (topExcludedId) onStep2(topExcludedId);
      },
      disabled: busy || !hasPlan || !topExcludedId,
    },
    {
      num: 3,
      label: "Budget 6 lakh kar do",
      onClick: onStep3,
      disabled: busy || !hasPlan,
    },
    {
      num: 4,
      label: "Approve Plan",
      onClick: onStep4,
      disabled: busy || !hasPlan,
    },
    {
      num: 5,
      label: "Reveal Blind Holdout",
      onClick: onStep5,
      disabled: busy || !hasPlan,
    },
  ];

  return (
    <section
      aria-label="Guided demo"
      data-gsap-reveal
      className="flex flex-wrap items-center gap-2 rounded-2xl border border-cyan-400/25 bg-[#0c1322]/95 px-3.5 py-2.5 shadow-[0_12px_30px_-20px_rgba(0,0,0,0.9)]"
    >
      <div className="mr-1 inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-cyan-300">
        <Play className="h-3.5 w-3.5 fill-cyan-300/25" />
        <span>Guided Demo</span>
        {cachedMode ? (
          <span className="rounded border border-cyan-400/35 bg-cyan-400/12 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold normal-case text-cyan-100">
            Cached v4
          </span>
        ) : null}
      </div>

      <div className="flex flex-1 flex-wrap items-center gap-1.5">
        {steps.map((s) => {
          const isCurrent = activeStep === s.num;
          const isDone = activeStep > s.num;
          return (
            <button
              key={s.num}
              type="button"
              disabled={s.disabled}
              onClick={s.onClick}
              className={`sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-[11.5px] font-medium active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-45 ${
                isCurrent
                  ? "border-cyan-400/65 bg-cyan-400/20 text-cyan-50 shadow-sm"
                  : isDone
                    ? "border-emerald-400/40 bg-emerald-500/12 text-emerald-100"
                    : "border-slate-400/20 bg-[#090d16] text-slate-200 hover:border-cyan-400/45 hover:text-white"
              }`}
            >
              <span
                className={`inline-flex h-4 w-4 items-center justify-center rounded-full font-mono text-[10px] font-bold ${
                  isDone
                    ? "bg-emerald-400/25 text-emerald-200"
                    : isCurrent
                      ? "bg-cyan-400 text-[#04141b]"
                      : "bg-slate-800 text-slate-300"
                }`}
              >
                {isDone ? <Check className="h-2.5 w-2.5" /> : s.num}
              </span>
              <span>{s.label}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
