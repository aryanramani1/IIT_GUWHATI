"use client";

import { FormEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import gsap from "gsap";
import {
  ArrowRight,
  CornerDownLeft,
  Moon,
  Pause,
  Play,
  Search,
  Sun,
  Volume2,
  VolumeX,
  Wallet,
  X,
} from "lucide-react";

import type { WorkbenchViewId } from "./LeftNavRail";

const HEADLINE = "Spend It Right v4";
const SUBLINE = "Quant Creator Campaign Engine — Zero-Title · CQR · MILP";
const AUTO_REDIRECT_MS = 2400;
const TICK_MS = 40;

const SAMPLE_PROMPTS = [
  "Skincare ₹10L",
  "Why not C302?",
  "budget 6 lakh kar do",
];

const QUICK_VIEWS: Array<{ id: WorkbenchViewId; label: string }> = [
  { id: "goal-section", label: "Goal & Risk" },
  { id: "kpi-section", label: "KPI & Pareto" },
  { id: "pushback-section", label: "Pushback Diff" },
  { id: "approve-section", label: "Holdout Audit" },
];

function classifyRouteLabel(query: string): string {
  const q = query.trim().toLowerCase();
  if (!q) return "Opens Goal & Risk view";
  if (q.includes("why not") || q.includes("kyun nahi") || q.includes("kyu nahi")) {
    return "Routes to Pushback Diff (Counterfactual)";
  }
  if (
    /budget\s+\d|cut\s+budget|drop\s+c\d+|include\s+c\d+|risky|no\s+ad\s+fatigue|avoid\s+fading|safe\s+mode|hata\s+do|kar\s+do/.test(
      q
    )
  ) {
    return "Routes to Pushback Diff (Re-optimize)";
  }
  return "Routes to Goal & Risk (Compile brief)";
}

interface LandingIntroProps {
  theme: "light" | "dark";
  soundEnabled: boolean;
  connected: boolean;
  loading: boolean;
  cachedMode: boolean;
  onToggleTheme: () => void;
  onToggleSound: () => void;
  onEnter: (query?: string, targetView?: WorkbenchViewId) => void;
}

export function LandingIntro({
  theme,
  soundEnabled,
  connected,
  loading,
  cachedMode,
  onToggleTheme,
  onToggleSound,
  onEnter,
}: LandingIntroProps) {
  const overlayRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const progressBarRef = useRef<HTMLDivElement>(null);
  const modalCardRef = useRef<HTMLDivElement>(null);
  const modalOpenBtnRef = useRef<HTMLButtonElement>(null);
  const closingRef = useRef(false);
  const failsafeRef = useRef<number | null>(null);
  const exitCtxRef = useRef<gsap.Context | null>(null);

  const [headLen, setHeadLen] = useState(0);
  const [subLen, setSubLen] = useState(0);
  const [typingDone, setTypingDone] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [paused, setPaused] = useState(false);
  const [remainingMs, setRemainingMs] = useState(AUTO_REDIRECT_MS);

  const [searchQuery, setSearchQuery] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [modalQuery, setModalQuery] = useState("");

  const handleExit = (queryToPass?: string, targetView?: WorkbenchViewId) => {
    if (closingRef.current) return;
    closingRef.current = true;
    setModalOpen(false);

    const cleaned = queryToPass?.trim() ? queryToPass.trim() : undefined;
    const el = overlayRef.current;
    if (reducedMotion || !el) {
      onEnter(cleaned, targetView);
      return;
    }

    const ctx = gsap.context(() => {
      gsap.to(contentRef.current, {
        y: -18,
        opacity: 0,
        duration: 0.24,
        ease: "power2.in",
      });
      gsap.to(el, {
        opacity: 0,
        duration: 0.34,
        delay: 0.08,
        ease: "power2.inOut",
        onComplete: () => {
          if (failsafeRef.current !== null) {
            window.clearTimeout(failsafeRef.current);
            failsafeRef.current = null;
          }
          onEnter(cleaned, targetView);
        },
      });
    }, overlayRef);
    exitCtxRef.current = ctx;

    // Failsafe in case animation callback is suppressed in background tab
    failsafeRef.current = window.setTimeout(() => {
      failsafeRef.current = null;
      ctx.revert();
      onEnter(cleaned, targetView);
    }, 520);
  };

  useEffect(() => {
    return () => {
      if (failsafeRef.current !== null) window.clearTimeout(failsafeRef.current);
      exitCtxRef.current?.revert();
    };
  }, []);

  // Detect prefers-reduced-motion cleanly
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReducedMotion(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  // GSAP entrance choreography — gentle vertical lift, never leaves buttons stuck at opacity: 0
  useLayoutEffect(() => {
    const el = overlayRef.current;
    if (!el) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(
          "[data-intro-reveal]",
          { y: 10 },
          {
            y: 0,
            duration: 0.36,
            stagger: 0.05,
            ease: "power3.out",
            clearProps: "transform",
          }
        );
      });
    }, el);
    return () => ctx.revert();
  }, []);

  // Smooth GSAP popup entrance when modal opens
  useLayoutEffect(() => {
    if (!modalOpen || !modalCardRef.current) return;
    modalOpenBtnRef.current?.focus();
    const card = modalCardRef.current;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(
          card,
          { y: 10, scale: 0.98 },
          {
            y: 0,
            scale: 1,
            duration: 0.2,
            ease: "power3.out",
            clearProps: "transform",
          }
        );
      });
    }, card);
    return () => ctx.revert();
  }, [modalOpen]);

  // Crisp typewriter effect for headline then subline
  useEffect(() => {
    if (reducedMotion) {
      setHeadLen(HEADLINE.length);
      setSubLen(SUBLINE.length);
      setTypingDone(true);
      return;
    }

    let cancelled = false;
    let h = 0;
    let s = 0;
    let timerId = 0;

    const tickSub = () => {
      if (cancelled) return;
      s += 1;
      setSubLen(s);
      if (s < SUBLINE.length) {
        timerId = window.setTimeout(tickSub, 18);
      } else {
        setTypingDone(true);
      }
    };

    const tickHead = () => {
      if (cancelled) return;
      h += 1;
      setHeadLen(h);
      if (h < HEADLINE.length) {
        timerId = window.setTimeout(tickHead, 48);
      } else {
        timerId = window.setTimeout(tickSub, 160);
      }
    };

    timerId = window.setTimeout(tickHead, 120);
    return () => {
      cancelled = true;
      window.clearTimeout(timerId);
    };
  }, [reducedMotion]);

  // Cancellable auto-redirect countdown (~2.4s after typing finishes)
  useEffect(() => {
    if (!typingDone || paused || modalOpen || closingRef.current) return;

    const iv = window.setInterval(() => {
      setRemainingMs((prev) => {
        const next = Math.max(0, prev - TICK_MS);
        if (next === 0) {
          window.clearInterval(iv);
        }
        return next;
      });
    }, TICK_MS);

    return () => window.clearInterval(iv);
  }, [typingDone, paused, modalOpen]);

  useEffect(() => {
    if (typingDone && !paused && !modalOpen && remainingMs === 0 && !closingRef.current) {
      handleExit();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typingDone, paused, modalOpen, remainingMs]);

  // Animate hairline countdown bar smoothly via transform scaleX
  useEffect(() => {
    const bar = progressBarRef.current;
    if (!bar) return;
    const ratio = typingDone ? remainingMs / AUTO_REDIRECT_MS : 1;
    bar.style.transform = `scaleX(${Math.max(0, Math.min(1, ratio))})`;
  }, [remainingMs, typingDone]);

  // Keyboard shortcuts respecting modal & input focus
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (modalOpen) {
        if (e.key === "Escape") {
          e.preventDefault();
          setModalOpen(false);
        }
        return;
      }

      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      const isInteractive = tag === "input" || tag === "textarea" || tag === "button";
      if (isInteractive) {
        if (e.key === "Escape") {
          target?.blur();
        }
        return;
      }

      if (e.key === "Escape" || e.key === "Enter") {
        e.preventDefault();
        handleExit();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modalOpen, reducedMotion]);

  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    setPaused(true);
    setModalQuery(searchQuery.trim());
    setModalOpen(true);
  };

  const handlePickSample = (sample: string) => {
    setPaused(true);
    setSearchQuery(sample);
    setModalQuery(sample);
  };

  const headShown = HEADLINE.slice(0, headLen);
  const subShown = SUBLINE.slice(0, subLen);
  const showHeadCursor = !reducedMotion && headLen < HEADLINE.length;
  const showSubCursor = !reducedMotion && headLen >= HEADLINE.length && !typingDone;

  const statusLabel = cachedMode
    ? "Cached v4 Demo ready"
    : connected
      ? "Live API ready · v4"
      : loading
        ? "Warming live API in background..."
        : "Offline · Cached v4 Demo available";

  const statusDot = cachedMode
    ? "bg-[#b45309]"
    : connected
      ? "bg-[#008060]"
      : loading
        ? "bg-[#b45309]"
        : "bg-[#dc2626]";

  return (
    <section
      ref={overlayRef}
      aria-label="Spend It Right v4 Introduction"
      className="sir-native-ui fixed inset-0 z-50 flex flex-col justify-between overflow-y-auto bg-[#f1f1f1] text-[#1a1a1a] dark:bg-[#141417] dark:text-[#f4f4f5]"
    >
      {/* Subtle architectural hairline grid (neutral, light/dark matched) */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 opacity-[0.045] dark:opacity-[0.06]"
        style={{
          backgroundImage:
            "linear-gradient(to right, currentColor 1px, transparent 1px), linear-gradient(to bottom, currentColor 1px, transparent 1px)",
          backgroundSize: "56px 56px",
        }}
      />

      {/* Balanced top header matching Shopify-inspired workbench */}
      <header className="relative z-10 flex h-14 shrink-0 items-center justify-between gap-3 border-b border-[#2e2e34] bg-[#1a1a1a] px-4 text-[#f4f4f5] sm:px-6 dark:bg-[#0b0b0d]">
        <div className="flex shrink-0 items-center gap-2.5">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#008060] text-white">
            <Wallet className="h-4 w-4 text-white" aria-hidden="true" />
          </div>
          <div className="flex shrink-0 items-baseline gap-1.5 whitespace-nowrap">
            <span className="text-[15px] font-semibold tracking-tight text-white">
              Spend It Right
            </span>
            <span className="font-mono text-[12px] font-medium text-[#d4d4d8]">v4</span>
          </div>
        </div>

        {/* Center quick-jump links directly into workbench views */}
        <nav aria-label="Quick view links" className="hidden items-center gap-1 md:flex">
          {QUICK_VIEWS.map((view) => (
            <button
              key={view.id}
              type="button"
              onClick={() => handleExit(undefined, view.id)}
              className="sir-transition cursor-pointer whitespace-nowrap rounded-[8px] px-2.5 py-1.5 text-[12px] font-medium text-[#d4d4d8] hover:bg-[#27272a] hover:text-white"
            >
              {view.label}
            </button>
          ))}
        </nav>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => handleExit()}
            className="sir-transition hidden cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-[10px] bg-[#008060] px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-[#006e52] sm:inline-flex"
          >
            <span>Workbench</span>
            <ArrowRight className="h-3.5 w-3.5 text-white" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            className="sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#3f3f46] bg-[#27272a] px-3 py-1.5 text-[12px] font-medium text-[#f4f4f5] hover:bg-[#323236]"
          >
            {theme === "dark" ? (
              <>
                <Sun className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden lg:inline">Light mode</span>
              </>
            ) : (
              <>
                <Moon className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden lg:inline">Dark mode</span>
              </>
            )}
          </button>

          <button
            type="button"
            role="switch"
            aria-checked={soundEnabled}
            aria-label="Toggle switch sound"
            onClick={onToggleSound}
            className="sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#3f3f46] bg-[#27272a] px-3 py-1.5 text-[12px] font-medium text-[#f4f4f5] hover:bg-[#323236]"
          >
            {soundEnabled ? (
              <Volume2 className="h-3.5 w-3.5 text-[#34d399]" aria-hidden="true" />
            ) : (
              <VolumeX className="h-3.5 w-3.5 text-[#a1a1aa]" aria-hidden="true" />
            )}
            <span className="hidden lg:inline">{soundEnabled ? "Sound on" : "Muted"}</span>
          </button>
        </div>
      </header>

      {/* Main full-screen centered typewriter stage */}
      <div
        ref={contentRef}
        className="relative z-10 mx-auto flex w-full max-w-5xl flex-1 flex-col items-start justify-center px-6 py-10 sm:px-10"
      >
        <div
          data-intro-reveal
          className="mb-5 inline-flex items-center gap-2 rounded-full border border-[#d4d4d8] bg-white px-3 py-1 text-[12px] font-medium text-[#4a4a4a] dark:border-[#323238] dark:bg-[#202024] dark:text-[#d4d4d8]"
        >
          <span className="h-2 w-2 rounded-full bg-[#008060]" aria-hidden="true" />
          <span className="tabular-nums">402 Creators · 7 Niches · 66,920 Zero-Title Posts</span>
        </div>

        <h1
          data-intro-reveal
          aria-label={HEADLINE}
          className="min-h-[1.12em] font-bold tracking-[-0.035em] text-[#1a1a1a] dark:text-white"
          style={{ fontSize: "clamp(2.5rem, 6.4vw, 5.25rem)", lineHeight: 1.06 }}
        >
          <span aria-hidden="true">{headShown}</span>
          {showHeadCursor ? (
            <span
              aria-hidden="true"
              className="ml-1 inline-block h-[0.86em] w-[3px] animate-pulse bg-[#008060] align-middle"
            />
          ) : null}
          <span className="sr-only">{HEADLINE}</span>
        </h1>

        <p
          data-intro-reveal
          aria-label={SUBLINE}
          className="mt-3.5 min-h-[1.5em] max-w-3xl font-medium tracking-[-0.01em] text-[#4a4a4a] dark:text-[#b4b4be]"
          style={{ fontSize: "clamp(1.02rem, 2.1vw, 1.45rem)", lineHeight: 1.4 }}
        >
          <span aria-hidden="true">{subShown}</span>
          {showSubCursor ? (
            <span
              aria-hidden="true"
              className="ml-0.5 inline-block h-[0.95em] w-[2px] animate-pulse bg-[#008060] align-middle"
            />
          ) : null}
          <span className="sr-only">{SUBLINE}</span>
        </p>

        {/* Interactive search box (Enter opens preview modal, no page reload) */}
        <form
          data-intro-reveal
          onSubmit={handleSearchSubmit}
          role="search"
          aria-label="Preview a campaign brief or pushback"
          className="mt-7 w-full max-w-3xl"
        >
          <div className="flex flex-col gap-2 rounded-[12px] border border-[#c9cccf] bg-white p-1.5 shadow-sm focus-within:border-[#1a1a1a] sm:flex-row sm:items-center dark:border-[#323238] dark:bg-[#202024] dark:focus-within:border-[#e4e4e7]">
            <div className="flex flex-1 items-center gap-2.5 px-2.5">
              <Search className="h-4 w-4 shrink-0 text-[#616161] dark:text-[#8e8e98]" aria-hidden="true" />
              <input
                type="text"
                value={searchQuery}
                onFocus={() => setPaused(true)}
                onChange={(e) => {
                  setPaused(true);
                  setSearchQuery(e.target.value);
                }}
                placeholder="Ask or plan a brief (e.g., Skincare ₹10L, budget 6 lakh kar do, Why not C302?)"
                aria-label="Campaign brief or pushback search"
                className="w-full bg-transparent py-2 text-[14px] text-[#1a1a1a] placeholder-[#71717a] focus:outline-none dark:text-white dark:placeholder-[#8e8e98]"
              />
            </div>
            <button
              type="submit"
              className="sir-transition inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[9px] bg-[#008060] px-4 py-2.5 text-[13px] font-semibold text-white hover:bg-[#006e52] active:scale-[0.985]"
            >
              <span>Search</span>
              <CornerDownLeft className="h-3.5 w-3.5 text-white" aria-hidden="true" />
            </button>
          </div>
          <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[12px] text-[#616161] dark:text-[#8e8e98]">
            <span>Try:</span>
            {SAMPLE_PROMPTS.map((sample) => (
              <button
                key={sample}
                type="button"
                onClick={() => {
                  handlePickSample(sample);
                  setModalOpen(true);
                }}
                className="sir-transition cursor-pointer rounded-md border border-[#d4d4d8] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#323238] dark:bg-[#202024] dark:text-[#f4f4f5] dark:hover:bg-[#2a2a30]"
              >
                {sample}
              </button>
            ))}
          </div>
        </form>

        {/* Minimal hairline benchmark specs (no pastel boxes) */}
        <div
          data-intro-reveal
          className="mt-8 grid w-full max-w-3xl grid-cols-1 gap-4 border-y border-[#dcdcdc] py-4 sm:grid-cols-3 sm:gap-6 dark:border-[#2a2a30]"
        >
          <div>
            <div className="font-mono text-[20px] font-bold tabular-nums text-[#1a1a1a] dark:text-white">
              0.8632
            </div>
            <div className="mt-0.5 text-[12px] text-[#616161] dark:text-[#8e8e98]">
              Blind holdout Log-MAE (7/7 niches)
            </div>
          </div>
          <div>
            <div className="font-mono text-[20px] font-bold tabular-nums text-[#1a1a1a] dark:text-white">
              12,073
            </div>
            <div className="mt-0.5 text-[12px] text-[#616161] dark:text-[#8e8e98]">
              SHA-256 locked holdout posts
            </div>
          </div>
          <div>
            <div className="font-mono text-[20px] font-bold tabular-nums text-[#1a1a1a] dark:text-white">
              0 Leaks
            </div>
            <div className="mt-0.5 text-[12px] text-[#616161] dark:text-[#8e8e98]">
              Zero-title privacy &amp; 0 LLM-invented
            </div>
          </div>
        </div>

        {/* CTA + cancellable auto-redirect progress */}
        <div data-intro-reveal className="mt-7 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => handleExit()}
            className="sir-transition inline-flex cursor-pointer items-center gap-2 rounded-[10px] bg-[#008060] px-5 py-2.5 text-[14px] font-semibold text-white hover:bg-[#006e52] active:scale-[0.985]"
          >
            <span>Open Workbench</span>
            <ArrowRight className="h-4 w-4 text-white" aria-hidden="true" />
          </button>

          {typingDone ? (
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              className="sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#c9cccf] bg-white px-4 py-2.5 text-[13px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#323238] dark:bg-[#202024] dark:text-[#f4f4f5] dark:hover:bg-[#2a2a30]"
            >
              {paused ? (
                <>
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Resume auto-open</span>
                </>
              ) : (
                <>
                  <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="tabular-nums">
                    Auto-opening in {(remainingMs / 1000).toFixed(1)}s
                  </span>
                </>
              )}
            </button>
          ) : (
            <button
              type="button"
              onClick={() => handleExit()}
              className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-4 py-2.5 text-[13px] font-medium text-[#4a4a4a] hover:bg-[#f6f6f7] hover:text-[#1a1a1a] dark:border-[#323238] dark:bg-[#202024] dark:text-[#b4b4be] dark:hover:bg-[#2a2a30] dark:hover:text-white"
            >
              Skip intro
            </button>
          )}
        </div>

        {/* Hairline countdown progress bar */}
        <div
          aria-hidden="true"
          className="mt-3.5 h-[2px] w-full max-w-xs overflow-hidden rounded-full bg-[#dcdcdc] dark:bg-[#2a2a30]"
        >
          <div
            ref={progressBarRef}
            className="h-full w-full origin-left bg-[#008060] transition-transform duration-75 ease-linear"
            style={{ transform: "scaleX(1)" }}
          />
        </div>
      </div>

      {/* Bottom honest warmup status bar */}
      <div className="relative z-10 flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-[#dcdcdc] bg-white/80 px-4 py-2.5 text-[12px] text-[#616161] backdrop-blur-sm sm:px-6 dark:border-[#2a2a30] dark:bg-[#1a1a1e]/90 dark:text-[#8e8e98]">
        <span className="flex items-center gap-2">
          <span className={`h-2 w-2 rounded-full ${statusDot}`} aria-hidden="true" />
          <span>{statusLabel}</span>
        </span>
        <span className="hidden sm:inline">Press Enter in search for preview · Esc to dismiss</span>
      </div>

      {/* Enter-triggered Search Preview Popup / Modal */}
      {modalOpen ? (
        <div
          role="presentation"
          onClick={() => setModalOpen(false)}
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
        >
          <div
            ref={modalCardRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="intro-search-modal-title"
            onClick={(e) => e.stopPropagation()}
            className="sir-native-ui w-full max-w-lg rounded-xl border border-[#d4d4d8] bg-white p-5 text-[#1a1a1a] shadow-xl dark:border-[#323238] dark:bg-[#202024] dark:text-[#f4f4f5]"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2
                  id="intro-search-modal-title"
                  className="text-[16px] font-bold tracking-tight text-[#1a1a1a] dark:text-white"
                >
                  Ready to open in Workbench
                </h2>
                <p className="mt-0.5 text-[12px] text-[#616161] dark:text-[#8e8e98]">
                  {classifyRouteLabel(modalQuery)}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                aria-label="Close popup"
                className="sir-transition cursor-pointer rounded-md p-1.5 text-[#616161] hover:bg-[#f1f2f4] hover:text-[#1a1a1a] dark:text-[#a1a1aa] dark:hover:bg-[#2a2a30] dark:hover:text-white"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>

            <div className="mt-4 rounded-lg border border-[#d4d4d8] bg-[#f8f9fa] p-3.5 dark:border-[#323238] dark:bg-[#17171b]">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#8e8e98]">
                Entered query
              </div>
              {modalQuery ? (
                <p className="mt-1 break-words text-[15px] font-semibold text-[#1a1a1a] dark:text-white">
                  &ldquo;{modalQuery}&rdquo;
                </p>
              ) : (
                <p className="mt-1 text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                  No brief typed yet — pick a quick prompt below or open the default workbench.
                </p>
              )}
            </div>

            <div className="mt-4">
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#8e8e98]">
                Quick sample prompts
              </div>
              <div className="flex flex-wrap gap-2">
                {SAMPLE_PROMPTS.map((sample) => {
                  const selected = modalQuery === sample;
                  return (
                    <button
                      key={sample}
                      type="button"
                      onClick={() => handlePickSample(sample)}
                      className={`sir-transition cursor-pointer rounded-md border px-3 py-1.5 text-[12px] font-medium ${
                        selected
                          ? "border-[#1a1a1a] bg-[#1a1a1a] text-white dark:border-white dark:bg-white dark:text-[#141417]"
                          : "border-[#d4d4d8] bg-white text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#323238] dark:bg-[#27272d] dark:text-[#f4f4f5] dark:hover:bg-[#323238]"
                      }`}
                    >
                      {sample}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="mt-5 flex flex-wrap items-center justify-end gap-2 border-t border-[#e5e7eb] pt-4 dark:border-[#2e2e34]">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-4 py-2 text-[13px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#323238] dark:bg-[#27272d] dark:text-[#f4f4f5] dark:hover:bg-[#323238]"
              >
                Close
              </button>
              <button
                ref={modalOpenBtnRef}
                type="button"
                onClick={() => handleExit(modalQuery)}
                className="sir-transition inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] bg-[#008060] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#006e52] active:scale-[0.985]"
              >
                <span>Open in Workbench</span>
                <ArrowRight className="h-4 w-4 text-white" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
