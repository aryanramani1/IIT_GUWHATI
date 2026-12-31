"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import gsap from "gsap";
import type {
  BootstrapResponse,
  CachedDemoV4,
  ClarifyingQuestion,
  EngineState,
  NumericVerification,
  ParserMeta,
  PlanRequest,
  PlanResponse,
  PushbackThreadItem,
  RevealFutureResponse,
} from "@/lib/types";
import {
  fetchBootstrap,
  fetchHealth,
  loadCachedDemoV4,
  revealFutureWindow,
  sendPushback,
  solvePlan,
} from "@/lib/api";
import { fmtINRExact, fmtViews } from "@/lib/format";
import {
  loadSoundEnabled,
  playUiSound,
  saveSoundEnabled,
  unlockAudio,
} from "@/lib/sound";
import { HeaderBar } from "./HeaderBar";
import { LandingIntro } from "./LandingIntro";
import { LeftNavRail, type WorkbenchViewId } from "./LeftNavRail";
import { GoalCompilerBar } from "./GoalCompilerBar";
import {
  AgentSignalsView,
  ApproveHoldoutCard,
  CreatorAllocationTableCard,
  FalsifiabilityCards,
  KpiSummaryRow,
  PlanNotices,
} from "./ManagerPlanPanel";
import { KpiStrip } from "./KpiStrip";
import { ParetoChart } from "./ParetoChart";
import { MonteCarloChart } from "./MonteCarloChart";
import { PortfolioExplorer } from "./PortfolioExplorer";
import { PushbackWorkbench } from "./PushbackWorkbench";
import { CreatorDrawer } from "./CreatorDrawer";
import { FutureRevealBanner, FutureRevealDrawer } from "./FutureRevealModal";
import { AuditSection } from "./AuditSection";

const DEFAULT_GOAL = "10L skincare launch, balanced risk, no ad fatigue";

const DEFAULT_STATE: EngineState = {
  goal: DEFAULT_GOAL,
  budget_inr: 1_000_000,
  budget_assumed: false,
  target_niche: "skincare_beauty",
  audience_niche: null,
  allowed_niches: ["skincare_beauty"],
  brand_fit_excluded_count: 0,
  risk_aversion: 0.35,
  max_budget_share: 0.4,
  min_trust: 0.0,
  exclude_ad_fatigue: true,
  avoid_fading: false,
  target_views: null,
  force_include: [],
  exclude: [],
  manual_exclude: [],
  compiler_mode: "Initializing",
};

function computeSig(data: PlanResponse | null): string {
  if (!data?.plan) return "";
  const picksSig = data.plan.picks
    .map((p) => `${p.creator_id}:${p.posts}:${p.total_cost_inr}`)
    .sort()
    .join("|");
  const cats = (data.plan_summary?.allowed_niches ?? []).join(",");
  const forced = [...(data.state.force_include ?? [])].sort().join(",");
  return `${data.plan.budget_inr}:${data.plan.max_creator_budget_share_pct}:${cats}:${data.state.risk_aversion}:${forced}:${picksSig}`;
}

function buildApprovalMarkdown(data: PlanResponse, approvedAt: string): string {
  const plan = data.plan!;
  const summary = data.plan_summary;
  const mc = data.monte_carlo;
  const lines: string[] = [
    "# Approved Campaign Plan — Spend It Right",
    "",
    `- **Approved at:** ${approvedAt}`,
    `- **Brief:** ${data.state.goal || "(manual settings)"}`,
    `- **Categories used:** ${(summary?.categories_used ?? ["All 7 categories"]).join(" + ")}`,
    `- **Off-category creators excluded:** ${summary?.excluded_by_brand_fit_count ?? 0}`,
    `- **Budget spent (simulated fees):** ${fmtINRExact(plan.spent_inr)} of ${fmtINRExact(plan.budget_inr)}${data.state.budget_assumed ? " (assumed)" : ""} (${fmtINRExact(plan.unspent_inr)} left)`,
    `- **Expected views:** ${fmtViews(plan.expected_views_q50)}`,
    `- **Low-to-high range:** ${fmtViews(plan.expected_views_low80)} to ${fmtViews(plan.expected_views_high80)} (not validated for a whole plan)`,
    ...(summary?.has_user_target && mc?.target_views
      ? [`- **Target:** ${fmtViews(mc.target_views)} views (${mc.target_hit_prob_pct?.toFixed(1) ?? "0.0"}% chance) — ${summary.target_source ?? "Your target from goal or details"}`]
      : []),
    `- **Creators & posts:** ${plan.creators_backed} creators, ${plan.total_posts} posts`,
    "",
    "## Recommended Creators",
    "",
  ];
  for (const p of plan.picks) {
    lines.push(
      `- **${p.creator_id}** (${p.primary_niche}, ${p.posts} ${p.posts === 1 ? "post" : "posts"}, ${fmtINRExact(p.total_cost_inr)} simulated, expected ${fmtViews(p.pred_views_q50)} views, confidence: ${p.confidence_level ?? "Low"})`
    );
    if (p.simple_reason) lines.push(`  - Reason: ${p.simple_reason}`);
    if (p.confidence_reason) lines.push(`  - Why ${String(p.confidence_level ?? "low").toLowerCase()}: ${p.confidence_reason}`);
    if (p.low_view_share_warning && p.low_view_share_message) lines.push(`  - Warning: ${p.low_view_share_message}`);
  }
  if (summary?.active_overrides?.length) {
    lines.push("", "## Active Overrides", "");
    for (const ov of summary.active_overrides) {
      lines.push(`- **${ov.creator_id}** (included by overriding active rules):`);
      for (const r of ov.blocking_rules) {
        lines.push(`  - ${r.label}: ${r.reason}`);
      }
    }
  }
  if (summary?.low_efficiency_warnings?.length) {
    lines.push("", "## Low Views-to-Spend Share Warnings", "");
    for (const w of summary.low_efficiency_warnings) lines.push(`- ${w}`);
  }
  lines.push("", "## What Was Given Up", "");
  for (const item of summary?.what_was_given_up ?? []) lines.push(`- ${item}`);
  lines.push("", "## What Could Prove This Plan Wrong", "");
  for (const item of summary?.what_could_prove_wrong ?? []) lines.push(`- ${item}`);
  lines.push("");
  return lines.join("\n");
}

function triggerDownload(filename: string, content: string) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function DecisionEngineApp() {
  const rootRef = useRef<HTMLDivElement>(null);

  const [boot, setBoot] = useState<BootstrapResponse | null>(null);
  const [connected, setConnected] = useState(false);
  const [bootLoading, setBootLoading] = useState(true);
  const [coldStartStatus, setColdStartStatus] = useState<string | null>(null);
  const [cachedDemo, setCachedDemo] = useState<CachedDemoV4 | null>(null);
  const [cachedMode, setCachedMode] = useState(false);
  const [demoStep, setDemoStep] = useState(0);
  const [numericVerification, setNumericVerification] = useState<NumericVerification | null>(null);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [soundEnabled, setSoundEnabled] = useState(true);
  const [showIntro, setShowIntro] = useState(true);
  const [introKey, setIntroKey] = useState(0);
  const [pendingIntroQuery, setPendingIntroQuery] = useState<string | null>(null);
  const [activeNav, setActiveNav] = useState<WorkbenchViewId>("goal-section");
  const viewPanelRef = useRef<HTMLDivElement>(null);
  const planSectionRef = useRef<HTMLDivElement>(null);
  const prevPlanSigRef = useRef("");

  // Sync persisted theme & ASMR sound preference on client mount + safe AudioContext unlock
  useEffect(() => {
    try {
      const savedTheme = window.localStorage.getItem("sir-theme") === "dark" ? "dark" : "light";
      setTheme(savedTheme);
      document.documentElement.classList.toggle("dark", savedTheme === "dark");
    } catch {
      // Keep crisp light default
    }
    setSoundEnabled(loadSoundEnabled());

    const onFirstGesture = () => {
      unlockAudio();
      window.removeEventListener("pointerdown", onFirstGesture);
      window.removeEventListener("keydown", onFirstGesture);
    };
    window.addEventListener("pointerdown", onFirstGesture, { passive: true });
    window.addEventListener("keydown", onFirstGesture, { passive: true });
    return () => {
      window.removeEventListener("pointerdown", onFirstGesture);
      window.removeEventListener("keydown", onFirstGesture);
    };
  }, []);

  const handleToggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "dark" ? "light" : "dark";
      document.documentElement.classList.toggle("dark", next === "dark");
      try {
        window.localStorage.setItem("sir-theme", next);
      } catch {
        // Ignore storage errors
      }
      playUiSound("toggle", soundEnabled);
      return next;
    });
  }, [soundEnabled]);

  const handleToggleSound = useCallback(() => {
    setSoundEnabled((prev) => {
      const next = !prev;
      saveSoundEnabled(next);
      if (next) {
        playUiSound("toggle", true, true);
      }
      return next;
    });
  }, []);

  const [planData, setPlanData] = useState<PlanResponse | null>(null);
  const [engineState, setEngineState] = useState<EngineState>(DEFAULT_STATE);
  const [lastGoodState, setLastGoodState] = useState<EngineState | null>(null);
  const [goalDraft, setGoalDraft] = useState(DEFAULT_GOAL);
  const [planBusy, setPlanBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [newPickIds, setNewPickIds] = useState<Set<string>>(new Set());
  const [parserMeta, setParserMeta] = useState<ParserMeta | null>(null);
  const [clarifyingQuestion, setClarifyingQuestion] = useState<ClarifyingQuestion | null>(null);

  const [approvedSig, setApprovedSig] = useState<string | null>(null);
  const [approvedAt, setApprovedAt] = useState<string | null>(null);
  const [approvalClearedNotice, setApprovalClearedNotice] = useState(false);

  const [wbEntries, setWbEntries] = useState<PushbackThreadItem[]>([]);
  const [wbBusy, setWbBusy] = useState(false);

  const [inspectedId, setInspectedId] = useState<string | null>(null);

  const [futureOpen, setFutureOpen] = useState(false);
  const [futureBusy, setFutureBusy] = useState(false);
  const [futureData, setFutureData] = useState<RevealFutureResponse | null>(null);
  const [futureSig, setFutureSig] = useState("");
  const [futureError, setFutureError] = useState<string | null>(null);

  const creatorsMap = useMemo(() => {
    const m = new Map<string, BootstrapResponse["creators"][number]>();
    (boot?.creators ?? []).forEach((c) => m.set(c.creator_id, c));
    return m;
  }, [boot]);

  const minPoolPrice = useMemo(() => {
    const prices = (boot?.creators ?? [])
      .map((c) => Number(c.simulated_price_inr ?? c.unit_price_inr ?? 0))
      .filter((v) => v > 0);
    return prices.length ? Math.min(...prices) : 15000;
  }, [boot]);

  const planSig = useMemo(() => computeSig(planData), [planData]);
  const futureStale = Boolean(futureData && futureSig && futureSig !== planSig);

  // Any change to the plan automatically removes the approval
  useEffect(() => {
    if (approvedSig && planSig && approvedSig !== planSig) {
      setApprovedSig(null);
      setApprovedAt(null);
      setApprovalClearedNotice(true);
    }
  }, [approvedSig, planSig]);

  // Reset scroll to top & play restrained GSAP transition on internal view switch
  useLayoutEffect(() => {
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0, behavior: "auto" });
    }
    const el = viewPanelRef.current;
    if (!el) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(
          el,
          { opacity: 0.72, y: 8 },
          { opacity: 1, y: 0, duration: 0.22, ease: "power2.out", clearProps: "transform,opacity" }
        );
      });
    }, el);
    return () => ctx.revert();
  }, [activeNav]);

  // Restrained GSAP reveal when plan / budget changes (respects prefers-reduced-motion)
  useLayoutEffect(() => {
    if (!planSig || planSig === prevPlanSigRef.current) return;
    prevPlanSigRef.current = planSig;
    const el = planSectionRef.current;
    if (!el) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(
          el,
          { opacity: 0.86, y: 6 },
          { opacity: 1, y: 0, duration: 0.28, ease: "power2.out", clearProps: "transform,opacity" }
        );
      });
    }, el);
    return () => ctx.revert();
  }, [planSig]);

  const flashAddedPicks = useCallback((ids: string[]) => {
    if (!ids.length) return;
    setNewPickIds(new Set(ids));
    setTimeout(() => setNewPickIds(new Set()), 3800);
  }, []);

  const executePlan = useCallback(
    async (req: PlanRequest, highlightNew = false) => {
      setPlanBusy(true);
      setErrorMsg(null);
      const prevIds = new Set((planData?.plan?.picks ?? []).map((p) => p.creator_id));
      try {
        const res = await solvePlan(req);
        if (res.parser_meta) setParserMeta(res.parser_meta);
        if (res.numeric_verification) setNumericVerification(res.numeric_verification);
        setClarifyingQuestion(res.clarifying_question ?? null);
        if (res.needs_clarification || !res.plan) {
          setEngineState(res.state);
          if (typeof res.state.goal === "string") setGoalDraft(res.state.goal);
          return;
        }
        setPlanData(res);
        setEngineState(res.state);
        setLastGoodState(res.state);
        if (typeof res.state.goal === "string") setGoalDraft(res.state.goal);
        if (highlightNew && prevIds.size > 0) {
          const added = res.plan.picks
            .filter((p) => !prevIds.has(p.creator_id))
            .map((p) => p.creator_id);
          flashAddedPicks(added);
        }
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Could not build a plan.");
      } finally {
        setPlanBusy(false);
      }
    },
    [planData, flashAddedPicks]
  );

  const activateCachedDemo = useCallback(async () => {
    setBootLoading(true);
    setErrorMsg(null);
    setColdStartStatus(null);
    try {
      const demo = await loadCachedDemoV4();
      setCachedDemo(demo);
      setCachedMode(true);
      setConnected(false);
      setBoot(demo.bootstrap);
      setPlanData(demo.step1_plan_10L);
      setEngineState(demo.step1_plan_10L.state);
      setLastGoodState(demo.step1_plan_10L.state);
      setGoalDraft(demo.demo_goal);
      setParserMeta(demo.step1_plan_10L.parser_meta ?? null);
      setNumericVerification(demo.step1_plan_10L.numeric_verification ?? null);
      setClarifyingQuestion(demo.step1_plan_10L.clarifying_question ?? null);
      setWbEntries([]);
      setDemoStep(1);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not load cached v4 demo snapshot."
      );
    } finally {
      setBootLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      setBootLoading(true);
      setColdStartStatus(null);
      try {
        await fetchHealth((s) => {
          if (active) setColdStartStatus(s);
        });
        const bootRes = await fetchBootstrap((s) => {
          if (active) setColdStartStatus(s);
        });
        if (!active) return;
        setColdStartStatus(null);
        setBoot(bootRes);
        setConnected(true);
        setCachedMode(false);
        setErrorMsg(null);

        const firstPlan = await solvePlan({
          goal: DEFAULT_GOAL,
          use_goal_parser: true,
          budget_inr: 1_000_000,
          target_niche: "all",
          risk_aversion: 0.35,
          max_budget_share: 0.4,
          min_trust: 0.0,
          exclude_ad_fatigue: false,
          avoid_fading: false,
          target_views: null,
          force_include: [],
          exclude: [],
          override_cap: false,
        });
        if (!active) return;
        setParserMeta(firstPlan.parser_meta ?? null);
        setNumericVerification(firstPlan.numeric_verification ?? null);
        setClarifyingQuestion(firstPlan.clarifying_question ?? null);
        if (firstPlan.plan) {
          setPlanData(firstPlan);
          setLastGoodState(firstPlan.state);
          setDemoStep(1);
        }
        setEngineState(firstPlan.state);
        setGoalDraft(firstPlan.state.goal || DEFAULT_GOAL);
      } catch (err) {
        if (!active) return;
        setConnected(false);
        setColdStartStatus(null);
        setErrorMsg(
          err instanceof Error
            ? `Could not reach the planner service: ${err.message}`
            : "Could not reach the planner service."
        );
      } finally {
        if (active) setBootLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  useLayoutEffect(() => {
    const el = rootRef.current;
    if (!el) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.from("[data-gsap-reveal]", {
          y: 16,
          opacity: 0,
          duration: 0.5,
          stagger: 0.06,
          ease: "power3.out",
          clearProps: "transform,opacity",
        });
      });
    }, el);
    return () => ctx.revert();
  }, []);

  const buildReq = (overrides: Partial<PlanRequest> = {}): PlanRequest => {
    const hasNicheOverride = "target_niche" in overrides && !("allowed_niches" in overrides);
    return {
      goal: engineState.goal,
      use_goal_parser: false,
      budget_inr: engineState.budget_inr,
      target_niche: engineState.target_niche,
      audience_niche: hasNicheOverride ? null : engineState.audience_niche ?? null,
      allowed_niches: hasNicheOverride ? undefined : engineState.allowed_niches,
      risk_aversion: engineState.risk_aversion,
      max_budget_share: engineState.max_budget_share,
      min_trust: engineState.min_trust,
      exclude_ad_fatigue: engineState.exclude_ad_fatigue,
      avoid_fading: engineState.avoid_fading,
      target_views: engineState.target_views,
      force_include: engineState.force_include,
      exclude: engineState.manual_exclude ?? [],
      manual_exclude: engineState.manual_exclude ?? [],
      override_cap: false,
      ...overrides,
    };
  };

  const handleReset = () => {
    playUiSound("commit", soundEnabled);
    const resetGoal = "";
    setGoalDraft(resetGoal);
    executePlan(
      {
        goal: resetGoal,
        use_goal_parser: false,
        budget_inr: 1_000_000,
        target_niche: "all",
        audience_niche: null,
        allowed_niches: [
          "skincare_beauty",
          "tech_gadgets",
          "fitness_nutrition",
          "finance_student",
          "cooking_food",
          "college_education",
          "fashion_lifestyle",
        ],
        risk_aversion: 0.35,
        max_budget_share: 0.4,
        min_trust: 0.0,
        exclude_ad_fatigue: false,
        avoid_fading: false,
        target_views: null,
        force_include: [],
        exclude: [],
        manual_exclude: [],
        override_cap: false,
      },
      true
    );
  };

  const handleToggleForce = (id: string) => {
    const has = engineState.force_include.includes(id);
    const force_include = has
      ? engineState.force_include.filter((x) => x !== id)
      : [...engineState.force_include, id];
    const manual_exclude = (engineState.manual_exclude ?? []).filter((x) => x !== id);
    executePlan(buildReq({ force_include, exclude: manual_exclude, manual_exclude }), true);
  };

  const handleToggleExclude = (id: string) => {
    const cur = engineState.manual_exclude ?? [];
    const has = cur.includes(id);
    const manual_exclude = has ? cur.filter((x) => x !== id) : [...cur, id];
    const force_include = engineState.force_include.filter((x) => x !== id);
    executePlan(buildReq({ force_include, exclude: manual_exclude, manual_exclude }), true);
  };

  const handleUndoOverride = (id: string) => {
    playUiSound("commit", soundEnabled);
    const force_include = engineState.force_include.filter((x) => x !== id);
    executePlan(buildReq({ force_include, use_goal_parser: false }), true);
  };

  const handleConfirmOverride = async (entryId: string, message: string, creatorId: string) => {
    if (!planData || wbBusy) return;
    playUiSound("commit", soundEnabled);
    setWbEntries((prev) =>
      prev.map((item) => (item.id === entryId ? { ...item, confirmed: true } : item))
    );
    const id = `wb-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setWbBusy(true);
    setWbEntries((prev) => [...prev, { id, message: `Confirmed include ${creatorId}`, status: "pending" }]);
    try {
      const resp = await sendPushback(message, engineState, true);
      setWbEntries((prev) =>
        prev.map((item) => (item.id === id ? { ...item, status: "done", response: resp } : item))
      );
      if (resp.parser_meta) setParserMeta(resp.parser_meta);
      if (resp.numeric_verification) setNumericVerification(resp.numeric_verification);
      if (resp.action === "reoptimized") {
        setPlanData(resp);
        setEngineState(resp.state);
        setLastGoodState(resp.state);
        setClarifyingQuestion(null);
        flashAddedPicks(resp.diff.added);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not apply override.";
      setWbEntries((prev) =>
        prev.map((item) => (item.id === id ? { ...item, status: "error", error: msg } : item))
      );
    } finally {
      setWbBusy(false);
    }
  };

  const handleCancelOverride = (entryId: string) => {
    setWbEntries((prev) =>
      prev.map((item) => (item.id === entryId ? { ...item, cancelled: true } : item))
    );
  };

  const handlePushback = async (message: string) => {
    if (!planData || wbBusy) return;
    playUiSound("commit", soundEnabled);
    if (cachedMode && cachedDemo) {
      const m = message.toLowerCase();
      const id = `wb-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      if (m.includes("why not") || m.includes("kyun nahi") || m.includes("kyu nahi")) {
        setWbEntries((prev) => [...prev, { id, message, status: "done", response: cachedDemo.step2_why_not }]);
        setNumericVerification(cachedDemo.step2_why_not.numeric_verification ?? null);
        return;
      }
      if (m.includes("6 lakh") || m.includes("6l")) {
        setWbEntries((prev) => [...prev, { id, message, status: "done", response: cachedDemo.step3_plan_6L }]);
        setPlanData(cachedDemo.step3_plan_6L);
        setEngineState(cachedDemo.step3_plan_6L.state);
        setNumericVerification(cachedDemo.step3_plan_6L.numeric_verification ?? null);
        flashAddedPicks(cachedDemo.step3_plan_6L.diff.added);
        return;
      }
      setWbEntries((prev) => [
        ...prev,
        { id, message, status: "error", error: "Live API is offline. Cached v4 Demo supports the 5 Guided Demo steps." },
      ]);
      return;
    }
    const id = `wb-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setWbBusy(true);
    setWbEntries((prev) => [...prev, { id, message, status: "pending" }]);
    try {
      const resp = await sendPushback(message, engineState);
      setWbEntries((prev) =>
        prev.map((item) => (item.id === id ? { ...item, status: "done", response: resp } : item))
      );
      if (resp.parser_meta) setParserMeta(resp.parser_meta);
      if (resp.numeric_verification) setNumericVerification(resp.numeric_verification);
      if (resp.action === "reoptimized") {
        setPlanData(resp);
        setEngineState(resp.state);
        setLastGoodState(resp.state);
        setClarifyingQuestion(null);
        flashAddedPicks(resp.diff.added);
      } else if (resp.action === "clarification") {
        setClarifyingQuestion(resp.clarifying_question);
      } else if (resp.state) {
        setEngineState(resp.state);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not run that change.";
      setWbEntries((prev) =>
        prev.map((item) => (item.id === id ? { ...item, status: "error", error: msg } : item))
      );
    } finally {
      setWbBusy(false);
    }
  };

  const handleApprove = () => {
    if (!planData?.plan) return;
    playUiSound("approve", soundEnabled);
    const stamp = new Date().toLocaleString("en-IN", {
      dateStyle: "medium",
      timeStyle: "short",
    });
    setApprovedSig(planSig);
    setApprovedAt(stamp);
    setApprovalClearedNotice(false);
    triggerDownload("approved-campaign-plan.md", buildApprovalMarkdown(planData, stamp));
  };

  const handleDownloadApproval = () => {
    if (!planData?.plan || !approvedAt) return;
    triggerDownload("approved-campaign-plan.md", buildApprovalMarkdown(planData, approvedAt));
  };

  const handleRevealFuture = async () => {
    if (!planData?.plan?.picks.length) return;
    playUiSound("step", soundEnabled);
    setFutureOpen(true);
    if (cachedMode && cachedDemo) {
      const data = engineState.budget_inr <= 650_000 ? cachedDemo.step5_reveal_6L : cachedDemo.step5_reveal_10L;
      setFutureData(data);
      setFutureSig(planSig);
      setFutureError(null);
      return;
    }
    setFutureBusy(true);
    setFutureError(null);
    try {
      const res = await revealFutureWindow({
        picks: planData.plan.picks,
        budget_inr: engineState.budget_inr,
        max_budget_share: engineState.max_budget_share,
      });
      setFutureData(res);
      setFutureSig(planSig);
    } catch (err) {
      setFutureError(err instanceof Error ? err.message : "Could not load past results.");
    } finally {
      setFutureBusy(false);
    }
  };

  const inspectedPick = useMemo(
    () => (inspectedId ? planData?.plan?.picks.find((p) => p.creator_id === inspectedId) : undefined),
    [inspectedId, planData]
  );

  const topExcludedId = useMemo(
    () => (planData?.top_unpicked_ids?.[0] ?? null),
    [planData]
  );

  const switchView = useCallback(
    (id: WorkbenchViewId) => {
      if (id !== activeNav) {
        playUiSound("step", soundEnabled);
        setActiveNav(id);
      } else if (typeof window !== "undefined") {
        window.scrollTo({ top: 0, behavior: "auto" });
      }
    },
    [activeNav, soundEnabled]
  );

  const handleDemoStep1 = () => {
    playUiSound("step", soundEnabled);
    setDemoStep(1);
    setActiveNav("goal-section");
    if (cachedMode && cachedDemo) {
      setPlanData(cachedDemo.step1_plan_10L);
      setEngineState(cachedDemo.step1_plan_10L.state);
      setGoalDraft(cachedDemo.demo_goal);
      setNumericVerification(cachedDemo.step1_plan_10L.numeric_verification ?? null);
      setWbEntries([]);
      return;
    }
    setGoalDraft(DEFAULT_GOAL);
    setWbEntries([]);
    executePlan(buildReq({ goal: DEFAULT_GOAL, use_goal_parser: true, force_include: [], exclude: [], manual_exclude: [] }), true);
  };

  const handleDemoStep2 = (cid: string) => {
    setDemoStep(2);
    setActiveNav("pushback-section");
    handlePushback(`Why not ${cid}?`);
  };

  const handleDemoStep3 = () => {
    setDemoStep(3);
    setActiveNav("pushback-section");
    handlePushback("budget 6 lakh kar do");
  };

  const handleDemoStep4 = () => {
    setDemoStep(4);
    setActiveNav("approve-section");
    handleApprove();
  };

  const handleDemoStep5 = () => {
    setDemoStep(5);
    setActiveNav("approve-section");
    handleRevealFuture();
  };

  const runIntroQuery = useCallback(
    (rawQuery: string) => {
      const q = rawQuery.trim();
      if (!q) return;
      const lower = q.toLowerCase();
      const isPushback =
        lower.includes("why not") ||
        lower.includes("kyun nahi") ||
        lower.includes("kyu nahi") ||
        /budget\s+\d|cut\s+budget|drop\s+c\d+|include\s+c\d+|risky|no\s+ad\s+fatigue|avoid\s+fading|safe\s+mode|hata\s+do|kar\s+do/.test(
          lower
        );

      if (isPushback) {
        setActiveNav("pushback-section");
        if (planData) {
          void handlePushback(q);
        }
        return;
      }

      setActiveNav("goal-section");
      setGoalDraft(q);
      if (cachedMode && cachedDemo) {
        setPlanData(cachedDemo.step1_plan_10L);
        setEngineState(cachedDemo.step1_plan_10L.state);
        setNumericVerification(cachedDemo.step1_plan_10L.numeric_verification ?? null);
        return;
      }
      if (connected) {
        void executePlan(buildReq({ goal: q, use_goal_parser: true }), true);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [planData, cachedMode, cachedDemo, connected]
  );

  useEffect(() => {
    if (!pendingIntroQuery || bootLoading) return;
    const q = pendingIntroQuery;
    setPendingIntroQuery(null);
    runIntroQuery(q);
  }, [pendingIntroQuery, bootLoading, runIntroQuery]);

  const handleEnterWorkbench = useCallback(
    (query?: string, targetView?: WorkbenchViewId) => {
      playUiSound("commit", soundEnabled);
      setShowIntro(false);
      if (targetView) {
        setActiveNav(targetView);
      }
      const cleaned = query?.trim();
      if (!cleaned) return;
      if (bootLoading) {
        setPendingIntroQuery(cleaned);
      } else {
        runIntroQuery(cleaned);
      }
    },
    [soundEnabled, bootLoading, runIntroQuery]
  );

  const handleReplayIntro = useCallback(() => {
    playUiSound("step", soundEnabled);
    setIntroKey((k) => k + 1);
    setShowIntro(true);
  }, [soundEnabled]);

  return (
    <div ref={rootRef} className="flex min-h-screen flex-col">
      {showIntro ? (
        <LandingIntro
          key={introKey}
          theme={theme}
          soundEnabled={soundEnabled}
          connected={connected}
          loading={bootLoading}
          cachedMode={cachedMode}
          onToggleTheme={handleToggleTheme}
          onToggleSound={handleToggleSound}
          onEnter={handleEnterWorkbench}
        />
      ) : null}

      <div
        aria-hidden={showIntro || undefined}
        className={`flex min-h-screen flex-col ${showIntro ? "pointer-events-none select-none opacity-0" : ""}`}
      >
      <HeaderBar
        connected={connected}
        loading={bootLoading}
        cachedMode={cachedMode}
        fallbackUsed={Boolean(parserMeta?.fallback_used)}
        numericVerification={numericVerification}
        hasPicks={Boolean(planData?.plan?.picks.length)}
        topExcludedId={topExcludedId}
        activeStep={demoStep}
        busy={planBusy || wbBusy}
        theme={theme}
        soundEnabled={soundEnabled}
        onToggleTheme={handleToggleTheme}
        onToggleSound={handleToggleSound}
        onReplayIntro={handleReplayIntro}
        onStep1={handleDemoStep1}
        onStep2={handleDemoStep2}
        onStep3={handleDemoStep3}
        onStep4={handleDemoStep4}
        onStep5={handleDemoStep5}
      />

      <div className="flex flex-1 flex-col md:flex-row">
        <LeftNavRail
          activeSection={activeNav}
          creatorCount={planData?.plan?.creators_backed ?? 0}
          conflictCount={(planData?.plan?.picks ?? []).filter((p) => p.pilot_capped).length}
          onNavigate={switchView}
          onReplayIntro={handleReplayIntro}
        />

        <main className="mx-auto flex w-full max-w-[1240px] flex-1 flex-col gap-5 p-4 lg:p-6">
          {coldStartStatus || (!connected && !bootLoading && !cachedMode) ? (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#c9cccf] bg-white px-4 py-2.5 text-[13px] text-[#1a1a1a] dark:border-[#3f3f46] dark:bg-[#202024] dark:text-[#f4f4f5]"
            >
              <span className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-[#b45309]" />
                {coldStartStatus
                  ? `${coldStartStatus} (Render free tier cold starts can take up to 30–50s.)`
                  : "Backend API is unreachable right now. Retry or load real pre-computed v4 outputs."}
              </span>
              <button
                type="button"
                onClick={() => {
                  playUiSound("commit", soundEnabled);
                  void activateCachedDemo();
                }}
                className="sir-transition cursor-pointer rounded-[10px] border border-[#c9cccf] bg-white px-3 py-1.5 text-[12px] font-medium text-[#1a1a1a] hover:bg-[#f6f6f7] dark:border-[#3f3f46] dark:bg-[#26262b] dark:text-[#f4f4f5]"
              >
                Instant Cached v4 Demo Mode
              </button>
            </div>
          ) : null}

          <PlanNotices
            planSummary={planData?.plan_summary}
            approvedAt={approvedAt}
            approvalClearedNotice={approvalClearedNotice}
            busy={planBusy}
            onUndoOverride={handleUndoOverride}
          />

          <div ref={viewPanelRef} className="flex flex-col gap-5">
            {activeNav === "goal-section" ? (
              <>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                      Goal &amp; Risk
                    </h1>
                    <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                      Compile your campaign brief in English or Hinglish with zero LLM-invented numbers.
                    </p>
                  </div>
                </div>

                <GoalCompilerBar
                  state={engineState}
                  goalDraft={goalDraft}
                  onGoalDraftChange={setGoalDraft}
                  busy={planBusy || bootLoading}
                  errorMsg={errorMsg}
                  hasLastGood={Boolean(lastGoodState)}
                  parserMeta={parserMeta}
                  clarifyingQuestion={clarifyingQuestion}
                  onCompileGoal={(goal) => {
                    playUiSound("commit", soundEnabled);
                    executePlan(buildReq({ goal, use_goal_parser: Boolean(goal) }), true);
                  }}
                  onApplyManual={(overrides) => {
                    playUiSound("commit", soundEnabled);
                    executePlan(buildReq({ ...overrides, use_goal_parser: false }), true);
                  }}
                  onAnswerClarification={(patch) => {
                    playUiSound("step", soundEnabled);
                    executePlan(buildReq({ ...patch, use_goal_parser: false }), true);
                  }}
                  onReset={handleReset}
                  onUndoError={() => {
                    if (lastGoodState) setEngineState(lastGoodState);
                    setErrorMsg(null);
                  }}
                  onDismissError={() => setErrorMsg(null)}
                />

                <div ref={planSectionRef}>
                  <KpiSummaryRow
                    plan={planData?.plan ?? undefined}
                    monteCarlo={planData?.monte_carlo}
                    planSummary={planData?.plan_summary}
                    budgetAssumed={Boolean(engineState.budget_assumed)}
                  />
                </div>

                <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  {[
                    {
                      id: "creators-section" as WorkbenchViewId,
                      title: "Creator Allocation",
                      desc: `${planData?.plan?.creators_backed ?? 0} backed creators & fees (₹)`,
                    },
                    {
                      id: "signals-section" as WorkbenchViewId,
                      title: "Agent Signals",
                      desc: "Trend Scout vs. Campaign Auditor",
                    },
                    {
                      id: "pushback-section" as WorkbenchViewId,
                      title: "Pushback Diff",
                      desc: "Why not? & Hinglish budget cuts",
                    },
                    {
                      id: "approve-section" as WorkbenchViewId,
                      title: "Approve & Holdout",
                      desc: "Freeze summary & check 56d holdout",
                    },
                  ].map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => switchView(item.id)}
                      className="sir-transition flex cursor-pointer flex-col items-start gap-1 rounded-xl border border-[#e3e3e3] bg-white p-4 text-left hover:border-[#c9cccf] hover:bg-[#f7f7f7] dark:border-[#2e2e34] dark:bg-[#202024] dark:hover:bg-[#26262b]"
                    >
                      <span className="text-[13px] font-semibold text-[#1a1a1a] dark:text-white">
                        {item.title} →
                      </span>
                      <span className="text-[12px] text-[#616161] dark:text-[#a1a1aa]">
                        {item.desc}
                      </span>
                    </button>
                  ))}
                </section>
              </>
            ) : null}

            {activeNav === "kpi-section" ? (
              <div className="flex flex-col gap-5">
                <div>
                  <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                    Budget &amp; Views KPI
                  </h1>
                  <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                    Currency allocation (₹) separated cleanly from projected views and risk-return frontier.
                  </p>
                </div>
                <KpiSummaryRow
                  plan={planData?.plan ?? undefined}
                  monteCarlo={planData?.monte_carlo}
                  planSummary={planData?.plan_summary}
                  budgetAssumed={Boolean(engineState.budget_assumed)}
                />
                <div className="polaris-tech-scope flex flex-col gap-5">
                  <KpiStrip
                    plan={planData?.plan ?? undefined}
                    monteCarlo={planData?.monte_carlo}
                    solveMs={planData?.solve_ms ?? null}
                    updating={planBusy}
                    budgetAssumed={Boolean(engineState.budget_assumed)}
                  />
                  <section className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                    <ParetoChart
                      frontier={planData?.pareto_frontier ?? []}
                      activeRisk={engineState.risk_aversion}
                      onSelectRisk={(lam) => {
                        playUiSound("step", soundEnabled);
                        executePlan(buildReq({ risk_aversion: lam, use_goal_parser: false }), true);
                      }}
                    />
                    <MonteCarloChart monteCarlo={planData?.monte_carlo} />
                  </section>
                </div>
              </div>
            ) : null}

            {activeNav === "creators-section" ? (
              <div className="flex flex-col gap-5">
                <div>
                  <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                    Creator Allocation
                  </h1>
                  <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                    Discrete post bookings with simulated fees (₹), predicted view ranges, and CSV export.
                  </p>
                </div>
                <CreatorAllocationTableCard
                  plan={planData?.plan ?? undefined}
                  planSummary={planData?.plan_summary}
                  onInspect={(cid) => {
                    playUiSound("step", soundEnabled);
                    setInspectedId(cid);
                  }}
                  onRemoveCreator={handleToggleExclude}
                />
                <div className="polaris-tech-scope">
                  <PortfolioExplorer
                    picks={planData?.plan?.picks ?? []}
                    budgetInr={engineState.budget_inr}
                    topUnpickedIds={planData?.top_unpicked_ids ?? []}
                    newPickIds={newPickIds}
                    onInspect={(cid) => {
                      playUiSound("step", soundEnabled);
                      setInspectedId(cid);
                    }}
                    onPushback={(msg) => {
                      setActiveNav("pushback-section");
                      void handlePushback(msg);
                    }}
                  />
                </div>
              </div>
            ) : null}

            {activeNav === "signals-section" ? (
              <div className="flex flex-col gap-5">
                <div>
                  <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                    Agent Signals &amp; Disagreement
                  </h1>
                  <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                    Zero-title Trend Scout velocity vs. Campaign Auditor caution and 1-post pilot resolutions.
                  </p>
                </div>
                <AgentSignalsView
                  plan={planData?.plan ?? undefined}
                  onInspect={(cid) => {
                    playUiSound("step", soundEnabled);
                    setInspectedId(cid);
                  }}
                />
              </div>
            ) : null}

            {activeNav === "pushback-section" ? (
              <div className="flex flex-col gap-5">
                <div>
                  <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                    Pushback &amp; Negotiation Diff
                  </h1>
                  <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                    Ask English or Hinglish counterfactuals to inspect displacement math and break-even fee targets.
                  </p>
                </div>
                <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
                  <div className="lg:col-span-7">
                    <PushbackWorkbench
                      suggestedPrompts={planData?.suggested_pushbacks ?? []}
                      entries={wbEntries}
                      busy={wbBusy}
                      engineState={engineState}
                      creatorsMap={creatorsMap}
                      minPoolPrice={minPoolPrice}
                      onSend={handlePushback}
                      onClear={() => setWbEntries([])}
                      onInspect={(cid) => {
                        playUiSound("step", soundEnabled);
                        setInspectedId(cid);
                      }}
                      onForceInclude={handleToggleForce}
                      onConfirmOverride={handleConfirmOverride}
                      onCancelOverride={handleCancelOverride}
                      onAnswerClarification={(patch) => {
                        playUiSound("step", soundEnabled);
                        executePlan(buildReq({ ...patch, use_goal_parser: false }), true);
                      }}
                    />
                  </div>
                  <div className="flex flex-col gap-4 lg:col-span-5">
                    <CreatorAllocationTableCard
                      plan={planData?.plan ?? undefined}
                      planSummary={planData?.plan_summary}
                      onInspect={(cid) => {
                        playUiSound("step", soundEnabled);
                        setInspectedId(cid);
                      }}
                      onRemoveCreator={handleToggleExclude}
                    />
                  </div>
                </div>
              </div>
            ) : null}

            {activeNav === "falsify-section" ? (
              <div className="flex flex-col gap-5">
                <div>
                  <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                    Falsifiability &amp; Trade-Offs
                  </h1>
                  <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                    Explicit conditions that would invalidate this plan and what opportunity cost was traded away.
                  </p>
                </div>
                <FalsifiabilityCards
                  planSummary={planData?.plan_summary}
                  plan={planData?.plan ?? undefined}
                />
              </div>
            ) : null}

            {activeNav === "approve-section" ? (
              <div className="flex flex-col gap-5">
                <div>
                  <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                    Approve &amp; Holdout Verification
                  </h1>
                  <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                    Freeze an auditable approval summary or test this plan against the SHA-256-locked 56-day blind holdout.
                  </p>
                </div>
                <KpiSummaryRow
                  plan={planData?.plan ?? undefined}
                  monteCarlo={planData?.monte_carlo}
                  planSummary={planData?.plan_summary}
                  budgetAssumed={Boolean(engineState.budget_assumed)}
                />
                <ApproveHoldoutCard
                  plan={planData?.plan ?? undefined}
                  approvedAt={approvedAt}
                  goalText={engineState.goal}
                  busy={planBusy}
                  onApprove={() => {
                    setDemoStep(4);
                    handleApprove();
                  }}
                  onDownloadApproval={handleDownloadApproval}
                  onRevealHoldout={() => {
                    setDemoStep(5);
                    void handleRevealFuture();
                  }}
                />
                <div className="polaris-tech-scope">
                  <FutureRevealBanner
                    futureWindow={boot?.future_window}
                    data={futureData}
                    stale={futureStale}
                    hasPicks={Boolean(planData?.plan?.picks.length)}
                    onOpen={handleRevealFuture}
                  />
                </div>
              </div>
            ) : null}

            {activeNav === "technical" ? (
              <div className="polaris-tech-scope flex flex-col gap-5">
                <div>
                  <h1 className="text-[20px] font-bold tracking-tight text-[#1a1a1a] dark:text-white">
                    Technical Analytics &amp; Audit
                  </h1>
                  <p className="text-[13px] text-[#616161] dark:text-[#a1a1aa]">
                    Authoritative v4 blind holdout evaluation, Gemini 1,000-post comparison, fraud stress tests, and 402-creator pool.
                  </p>
                </div>
                <div className="rounded-lg border border-[#e3e3e3] bg-white p-3.5 text-[12px] text-[#303030] dark:border-[#2e2e34] dark:bg-[#202024] dark:text-[#d4d4d8]">
                  <div className="font-mono text-[10.5px] font-bold uppercase tracking-wider text-[#616161] dark:text-[#a1a1aa]">
                    System &amp; API Diagnostics
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11.5px]">
                    <span>Parser: {engineState.compiler_mode ?? "—"}</span>
                    <span>
                      MILP solve: {planData?.solve_ms !== undefined ? `${planData.solve_ms.toFixed(1)} ms` : "—"}
                    </span>
                    <span>
                      Utility score: {planData?.plan ? planData.plan.objective_utility.toFixed(1) : "—"}
                    </span>
                    <span>Cutoff: {boot?.cutoff_date ?? "—"}</span>
                    <span>Endpoints: GET /health · GET /api/bootstrap · POST /api/plan · POST /api/pushback · POST /api/reveal-future</span>
                  </div>
                </div>
                <AuditSection
                  realityBoundary={boot?.reality_boundary ?? []}
                  creators={boot?.creators ?? []}
                  picks={planData?.plan?.picks ?? []}
                  onInspect={(cid) => {
                    playUiSound("step", soundEnabled);
                    setInspectedId(cid);
                  }}
                  onPushback={(msg) => {
                    setActiveNav("pushback-section");
                    void handlePushback(msg);
                  }}
                />
              </div>
            ) : null}
          </div>

          <footer className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-[#dcdcdc] pt-4 text-[12px] text-[#616161] dark:border-[#2a2a30] dark:text-[#8e8e98]">
            <span>Spend It Right v4 — Quant Influencer Decision Engine</span>
            <span>Simulated creator fees · Verify agency quotes before contracting</span>
          </footer>
        </main>
      </div>

      <CreatorDrawer
        creatorId={inspectedId}
        pick={inspectedPick}
        baseCreator={inspectedId ? creatorsMap.get(inspectedId) : undefined}
        engineState={engineState}
        minPoolPrice={minPoolPrice}
        isForced={Boolean(inspectedId && engineState.force_include.includes(inspectedId))}
        isExcluded={Boolean(inspectedId && (engineState.manual_exclude ?? []).includes(inspectedId))}
        onClose={() => setInspectedId(null)}
        onWhyNot={handlePushback}
        onToggleForce={handleToggleForce}
        onToggleExclude={handleToggleExclude}
      />

      <FutureRevealDrawer
        open={futureOpen}
        busy={futureBusy}
        data={futureData}
        error={futureError}
        stale={futureStale}
        onClose={() => setFutureOpen(false)}
        onRerun={handleRevealFuture}
        onInspect={setInspectedId}
      />
      </div>
    </div>
  );
}
