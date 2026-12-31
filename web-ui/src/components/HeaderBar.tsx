"use client";

import { Moon, RotateCcw, Sun, Volume2, VolumeX, Wallet } from "lucide-react";
import type { NumericVerification } from "@/lib/types";

interface HeaderBarProps {
  connected: boolean;
  loading: boolean;
  cachedMode?: boolean;
  fallbackUsed?: boolean;
  numericVerification?: NumericVerification | null;
  hasPicks: boolean;
  topExcludedId: string | null;
  activeStep: number;
  busy: boolean;
  theme: "light" | "dark";
  soundEnabled: boolean;
  onToggleTheme: () => void;
  onToggleSound: () => void;
  onReplayIntro?: () => void;
  onStep1: () => void;
  onStep2: (creatorId: string) => void;
  onStep3: () => void;
  onStep4: () => void;
  onStep5: () => void;
}

export function HeaderBar({
  connected,
  loading,
  cachedMode,
  fallbackUsed,
  numericVerification,
  hasPicks,
  topExcludedId,
  activeStep,
  busy,
  theme,
  soundEnabled,
  onToggleTheme,
  onToggleSound,
  onReplayIntro,
  onStep1,
  onStep2,
  onStep3,
  onStep4,
  onStep5,
}: HeaderBarProps) {
  const verifiedZero =
    numericVerification?.verified && numericVerification.llm_invented_numbers === 0;

  const statusText = cachedMode
    ? "Cached v4 Demo"
    : numericVerification
      ? verifiedZero
        ? "Verified: 0 LLM-invented"
        : `Blocked ${numericVerification.llm_invented_numbers} unverified`
      : connected
        ? "Zero-Title Privacy Active"
        : loading
          ? "Waking API..."
          : "Offline";

  const dotClass =
    cachedMode
      ? "bg-[#fbbf24]"
      : numericVerification && !verifiedZero
        ? "bg-[#fbbf24]"
        : connected || verifiedZero
          ? "bg-[#34d399]"
          : loading
            ? "bg-[#fbbf24]"
            : "bg-[#f87171]";

  const steps = [
    { num: 1, label: "1. Goal", onClick: onStep1, disabled: busy },
    {
      num: 2,
      label: topExcludedId ? `2. Why not ${topExcludedId}?` : "2. Counterfactual",
      onClick: () => {
        if (topExcludedId) onStep2(topExcludedId);
      },
      disabled: busy || !hasPicks || !topExcludedId,
    },
    { num: 3, label: "3. Pushback", onClick: onStep3, disabled: busy || !hasPicks },
    { num: 4, label: "4. Approve", onClick: onStep4, disabled: busy || !hasPicks },
    { num: 5, label: "5. Holdout", onClick: onStep5, disabled: busy || !hasPicks },
  ];

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-[#2e2e34] bg-[#1a1a1a] px-4 text-[#f4f4f5] dark:bg-[#0b0b0d]">
      {/* Left: Brand + Inline Workflow Step Breadcrumbs (exact Stitch Shopify Admin header) */}
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#008060] text-white">
          <Wallet className="h-4 w-4" aria-hidden="true" />
        </div>
        <div className="flex shrink-0 items-baseline gap-1.5 whitespace-nowrap">
          <span className="text-[15px] font-semibold tracking-tight text-white">
            Spend It Right
          </span>
          <span className="font-mono text-[12px] font-medium text-[#d4d4d8]">v4</span>
        </div>
        <span className="mx-1 hidden h-4 w-px bg-[#323236] lg:inline-block" aria-hidden="true" />
        <nav aria-label="Workflow steps" className="hidden items-center gap-0.5 lg:flex">
          {steps.map((s, idx) => {
            const isActive = activeStep === s.num;
            return (
              <div key={s.num} className="flex items-center gap-1">
                {idx > 0 ? <span className="text-[12px] text-[#616161]">/</span> : null}
                <button
                  type="button"
                  disabled={s.disabled}
                  onClick={s.onClick}
                  aria-current={isActive ? "step" : undefined}
                  className={`sir-transition cursor-pointer whitespace-nowrap rounded-[10px] px-2.5 py-1 text-[12px] disabled:cursor-not-allowed disabled:opacity-40 ${
                    isActive
                      ? "bg-[#2e2e34] font-semibold text-white"
                      : "font-medium text-[#a1a1aa] hover:text-white"
                  }`}
                >
                  {s.label}
                </button>
              </div>
            );
          })}
        </nav>
      </div>

      {/* Right: Neutral Polaris Dark Topbar Controls */}
      <div className="flex shrink-0 items-center gap-2">
        {fallbackUsed ? (
          <div className="hidden items-center gap-1.5 rounded bg-[#27272a] px-2.5 py-1.5 text-[12px] font-medium text-[#f4f4f5] sm:flex">
            <span className="h-2 w-2 rounded-full bg-[#fbbf24]" />
            <span>Backup rules</span>
          </div>
        ) : null}

        {onReplayIntro ? (
          <button
            type="button"
            onClick={onReplayIntro}
            className="sir-transition hidden cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-[10px] border border-[#3f3f46] bg-[#27272a] px-2.5 py-1.5 text-[12px] font-medium text-[#f4f4f5] hover:bg-[#323236] sm:inline-flex"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden xl:inline">Replay Intro</span>
          </button>
        ) : null}

        <button
          type="button"
          onClick={onToggleTheme}
          aria-pressed={theme === "dark"}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          className="sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#3f3f46] bg-[#27272a] px-3 py-1.5 text-[12px] font-medium text-[#f4f4f5] hover:bg-[#323236]"
        >
          {theme === "dark" ? (
            <>
              <Sun className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Light mode</span>
            </>
          ) : (
            <>
              <Moon className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Dark mode</span>
            </>
          )}
        </button>

        <button
          type="button"
          role="switch"
          aria-checked={soundEnabled}
          aria-label="Toggle ASMR switch sound"
          onClick={onToggleSound}
          className="sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#3f3f46] bg-[#27272a] px-3 py-1.5 text-[12px] font-medium text-[#f4f4f5] hover:bg-[#323236]"
        >
          {soundEnabled ? (
            <Volume2 className="h-3.5 w-3.5 text-[#34d399]" aria-hidden="true" />
          ) : (
            <VolumeX className="h-3.5 w-3.5 text-[#a1a1aa]" aria-hidden="true" />
          )}
          <span className="hidden sm:inline">{soundEnabled ? "Sound on" : "Muted"}</span>
        </button>

        <div
          title={
            numericVerification
              ? `Checked ${numericVerification.checked_tokens} numeric tokens`
              : "402 creators · 7 niches · zero raw titles"
          }
          className="hidden items-center gap-1.5 rounded bg-[#27272a] px-2.5 py-1.5 text-[12px] font-medium text-[#f4f4f5] md:flex"
        >
          <span className={`h-2 w-2 rounded-full ${dotClass}`} />
          <span>{statusText}</span>
        </div>
      </div>
    </header>
  );
}
