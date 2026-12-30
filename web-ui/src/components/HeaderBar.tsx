"use client";

import { Clock, Database, Radio, ShieldCheck } from "lucide-react";
import type { NumericVerification } from "@/lib/types";

interface HeaderBarProps {
  connected: boolean;
  loading: boolean;
  cachedMode?: boolean;
  fallbackUsed?: boolean;
  numericVerification?: NumericVerification | null;
  hasPicks: boolean;
  onRevealFuture: () => void;
}

export function HeaderBar({
  connected,
  loading,
  cachedMode,
  fallbackUsed,
  numericVerification,
  hasPicks,
  onRevealFuture,
}: HeaderBarProps) {
  const verifiedZero = numericVerification?.verified && numericVerification.llm_invented_numbers === 0;

  return (
    <header className="sticky top-0 z-40 border-b border-slate-400/12 bg-[#090d16]/85 backdrop-blur-xl">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-cyan-400/35 bg-[#101726]">
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" aria-hidden="true">
              <path
                d="M4.5 16.8L9.5 11.2L13.5 14.5L19.5 7.2"
                stroke="#22d3ee"
                strokeWidth="2.1"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="9.5" cy="11.2" r="1.7" fill="#090d16" stroke="#22d3ee" strokeWidth="1.4" />
              <circle cx="19.5" cy="7.2" r="2.1" fill="#10b981" />
            </svg>
          </div>
          <div>
            <h1 className="text-[15px] font-semibold tracking-tight text-slate-50">
              Spend It Right <span className="font-mono text-[11px] font-normal text-cyan-300">v4</span>
            </h1>
            <p className="text-[11px] text-slate-400">402 creators · 7 niches · Zero-title privacy</p>
          </div>
        </div>

        <nav
          aria-label="Sections"
          className="hidden items-center gap-1 rounded-full border border-slate-400/12 bg-[#101726]/80 p-1 lg:flex"
        >
          {[
            { href: "#overview", label: "Goal" },
            { href: "#summary", label: "Plan" },
            { href: "#creators", label: "Creators" },
            { href: "#workbench", label: "Test a change" },
            { href: "#technical", label: "Technical details" },
          ].map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="rounded-full px-3 py-1 text-[12px] font-medium text-slate-300 transition-colors hover:bg-slate-400/10 hover:text-white"
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="flex flex-wrap items-center gap-2">
          {numericVerification ? (
            <span
              title={`Checked ${numericVerification.checked_tokens} numeric tokens`}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                verifiedZero
                  ? "border-emerald-400/40 bg-emerald-500/12 text-emerald-200"
                  : "border-rose-400/45 bg-rose-500/15 text-rose-200"
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>
                {verifiedZero
                  ? "Verified: 0 LLM-invented numbers"
                  : `Blocked ${numericVerification.llm_invented_numbers} unverified number(s)`}
              </span>
            </span>
          ) : null}

          {fallbackUsed ? (
            <span className="rounded-full border border-amber-400/40 bg-amber-500/12 px-2.5 py-1 text-[11px] font-medium text-amber-200">
              Using backup rules
            </span>
          ) : null}

          {cachedMode ? (
            <div className="inline-flex items-center gap-1.5 rounded-full border border-cyan-400/40 bg-cyan-500/12 px-2.5 py-1 text-[11px] font-semibold text-cyan-200">
              <Database className="h-3 w-3" />
              <span>Instant Cached v4 Demo</span>
            </div>
          ) : (
            <div
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                connected
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-200"
                  : loading
                    ? "border-amber-500/35 bg-amber-500/10 text-amber-200"
                    : "border-rose-500/35 bg-rose-500/10 text-rose-200"
              }`}
            >
              <Radio className="h-3 w-3" />
              <span>{connected ? "Connected" : loading ? "Waking API" : "Offline"}</span>
            </div>
          )}

          <button
            type="button"
            onClick={onRevealFuture}
            disabled={!hasPicks}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-emerald-400/40 bg-emerald-500/15 px-3 py-1.5 text-[12px] font-semibold text-emerald-100 transition-colors hover:bg-emerald-500/25 disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Clock className="h-3.5 w-3.5 text-emerald-300" />
            <span>Reveal blind holdout</span>
          </button>
        </div>
      </div>
    </header>
  );
}
