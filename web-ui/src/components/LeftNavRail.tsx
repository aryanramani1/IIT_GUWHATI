"use client";

import {
  BarChart3,
  Flag,
  Gavel,
  GitCompareArrows as DifferenceIcon,
  LineChart,
  RotateCcw,
  Scale,
  ShieldCheck,
  Users,
} from "lucide-react";

export type WorkbenchViewId =
  | "goal-section"
  | "kpi-section"
  | "creators-section"
  | "signals-section"
  | "pushback-section"
  | "falsify-section"
  | "approve-section"
  | "technical";

interface LeftNavRailProps {
  activeSection: WorkbenchViewId;
  creatorCount: number;
  conflictCount: number;
  onNavigate: (id: WorkbenchViewId) => void;
  onReplayIntro?: () => void;
}

export function LeftNavRail({
  activeSection,
  creatorCount,
  conflictCount,
  onNavigate,
  onReplayIntro,
}: LeftNavRailProps) {
  const navItems: Array<{
    id: WorkbenchViewId;
    label: string;
    Icon: typeof Flag;
    count?: string;
    countTone?: "neutral" | "amber";
  }> = [
    { id: "goal-section", label: "Goal & Risk", Icon: Flag },
    { id: "kpi-section", label: "Budget & Views KPI", Icon: BarChart3 },
    {
      id: "creators-section",
      label: "Creator Allocation",
      Icon: Users,
      count: creatorCount > 0 ? String(creatorCount) : undefined,
      countTone: "neutral",
    },
    {
      id: "signals-section",
      label: "Agent Signals",
      Icon: Gavel,
      count: conflictCount > 0 ? String(conflictCount) : undefined,
      countTone: "amber",
    },
    { id: "pushback-section", label: "Pushback Diff", Icon: DifferenceIcon },
    { id: "falsify-section", label: "Falsifiability", Icon: Scale },
    { id: "approve-section", label: "Approve & Holdout", Icon: ShieldCheck },
    { id: "technical", label: "Technical Analytics", Icon: LineChart },
  ];

  return (
    <aside
      aria-label="Workbench navigation"
      className="flex w-full shrink-0 flex-col justify-between gap-4 border-b border-[#dcdcdc] bg-[#ebebeb] p-3 md:sticky md:top-14 md:h-[calc(100dvh-3.5rem)] md:w-60 md:self-start md:overflow-y-auto md:overscroll-contain md:border-b-0 md:border-r dark:border-[#2a2a30] dark:bg-[#1a1a1e]"
    >
      <div className="flex flex-col gap-1">
        <div className="px-2.5 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#616161] dark:text-[#8e8e98]">
          Campaign Workbench
        </div>
        <nav aria-label="Workspace views" className="flex flex-row gap-1 overflow-x-auto md:flex-col md:overflow-visible">
          {navItems.map(({ id, label, Icon, count, countTone }) => {
            const isActive = activeSection === id;
            return (
              <button
                key={id}
                type="button"
                aria-current={isActive ? "page" : undefined}
                onClick={() => onNavigate(id)}
                className={`sir-transition flex w-auto shrink-0 cursor-pointer items-center justify-between gap-2 rounded-md px-2.5 py-2 text-left text-[13px] active:scale-[0.99] md:w-full ${
                  isActive
                    ? "bg-white font-semibold text-[#1a1a1a] shadow-sm dark:bg-[#27272d] dark:text-white"
                    : "font-medium text-[#4a4a4a] hover:bg-[#e2e2e2] dark:text-[#b4b4be] dark:hover:bg-[#242429]"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon
                    className={`h-[17px] w-[17px] shrink-0 ${
                      isActive ? "text-[#1a1a1a] dark:text-white" : ""
                    }`}
                  />
                  <span>{label}</span>
                </span>
                {count ? (
                  <span
                    className={`font-mono text-[12px] tabular-nums ${
                      countTone === "amber"
                        ? "font-semibold text-[#92400e] dark:text-[#fbbf24]"
                        : "text-[#616161] dark:text-[#a1a1aa]"
                    }`}
                  >
                    {count}
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>
      </div>

      <div className="flex flex-col gap-2 border-t border-[#dcdcdc] px-2.5 pt-3 dark:border-[#2a2a30]">
        {onReplayIntro ? (
          <button
            type="button"
            onClick={onReplayIntro}
            className="sir-transition inline-flex w-fit cursor-pointer items-center gap-1.5 rounded-md border border-[#c9cccf] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] active:scale-[0.985] md:w-full md:justify-center dark:border-[#323238] dark:bg-[#242429] dark:text-[#f4f4f5] dark:hover:bg-[#2e2e35]"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Replay Intro</span>
          </button>
        ) : null}
        <div className="hidden flex-col gap-0.5 md:flex">
          <span className="text-[12px] font-medium text-[#1a1a1a] dark:text-[#f4f4f5]">
            D2C Finance Verifier
          </span>
          <span className="text-[12px] text-[#616161] dark:text-[#8e8e98]">
            402 creators · 7 niches · INR (₹)
          </span>
        </div>
      </div>
    </aside>
  );
}
