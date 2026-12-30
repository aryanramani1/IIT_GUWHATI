"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import gsap from "gsap";
import { ChevronDown, ChevronUp } from "lucide-react";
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
import { HeaderBar } from "./HeaderBar";
import { GuidedDemoBar } from "./GuidedDemoBar";
import { GoalCompilerBar } from "./GoalCompilerBar";
import { ManagerPlanPanel } from "./ManagerPlanPanel";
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

  const [techOpen, setTechOpen] = useState(false);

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
    const force_include = engineState.force_include.filter((x) => x !== id);
    executePlan(buildReq({ force_include, use_goal_parser: false }), true);
  };

  const handleConfirmOverride = async (entryId: string, message: string, creatorId: string) => {
    if (!planData || wbBusy) return;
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

  const activeFrontierLabel = useMemo(() => {
    const f = planData?.pareto_frontier ?? [];
    if (!f.length) return undefined;
    return f.reduce((best, p) =>
      Math.abs(p.risk_aversion - engineState.risk_aversion) <
      Math.abs(best.risk_aversion - engineState.risk_aversion)
        ? p
        : best
    ).label;
  }, [planData, engineState.risk_aversion]);

  const inspectedPick = useMemo(
    () => (inspectedId ? planData?.plan?.picks.find((p) => p.creator_id === inspectedId) : undefined),
    [inspectedId, planData]
  );

  const topExcludedId = useMemo(
    () => (planData?.top_unpicked_ids?.[0] ?? null),
    [planData]
  );

  const handleDemoStep1 = () => {
    setDemoStep(1);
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
    handlePushback(`Why not ${cid}?`);
  };

  const handleDemoStep3 = () => {
    setDemoStep(3);
    handlePushback("budget 6 lakh kar do");
  };

  const handleDemoStep4 = () => {
    setDemoStep(4);
    handleApprove();
  };

  const handleDemoStep5 = () => {
    setDemoStep(5);
    handleRevealFuture();
  };

  return (
    <div ref={rootRef} className="min-h-screen">
      <HeaderBar
        connected={connected}
        loading={bootLoading}
        cachedMode={cachedMode}
        fallbackUsed={Boolean(parserMeta?.fallback_used)}
        numericVerification={numericVerification}
        hasPicks={Boolean(planData?.plan?.picks.length)}
        onRevealFuture={handleRevealFuture}
      />

      <main className="mx-auto flex max-w-[1440px] flex-col gap-4.5 px-4 pb-16 pt-5 sm:px-6">
        {coldStartStatus || (!connected && !bootLoading && !cachedMode) ? (
          <div
            role="status"
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-400/40 bg-amber-500/10 px-4 py-2.5 text-[12.5px] text-amber-100"
          >
            <span>
              {coldStartStatus
                ? `${coldStartStatus} (Render free tier cold starts can take up to 30–50s.)`
                : "Backend API is unreachable right now. Retry or explore with real pre-computed v4 outputs."}
            </span>
            <button
              type="button"
              onClick={activateCachedDemo}
              className="cursor-pointer rounded-xl border border-cyan-400/50 bg-cyan-400/18 px-3 py-1.5 text-[12px] font-semibold text-cyan-50 hover:bg-cyan-400/28"
            >
              Instant Cached v4 Demo Mode
            </button>
          </div>
        ) : null}

        <GuidedDemoBar
          topExcludedId={topExcludedId}
          activeStep={demoStep}
          busy={planBusy || wbBusy}
          cachedMode={cachedMode}
          hasPlan={Boolean(planData?.plan)}
          onStep1={handleDemoStep1}
          onStep2={handleDemoStep2}
          onStep3={handleDemoStep3}
          onStep4={handleDemoStep4}
          onStep5={handleDemoStep5}
        />

        <GoalCompilerBar
          state={engineState}
          goalDraft={goalDraft}
          onGoalDraftChange={setGoalDraft}
          activeLabel={activeFrontierLabel}
          busy={planBusy || bootLoading}
          errorMsg={errorMsg}
          hasLastGood={Boolean(lastGoodState)}
          parserMeta={parserMeta}
          clarifyingQuestion={clarifyingQuestion}
          onCompileGoal={(goal) =>
            executePlan(buildReq({ goal, use_goal_parser: Boolean(goal) }), true)
          }
          onApplyManual={(overrides) =>
            executePlan(buildReq({ ...overrides, use_goal_parser: false }), true)
          }
          onAnswerClarification={(patch) =>
            executePlan(buildReq({ ...patch, use_goal_parser: false }), true)
          }
          onReset={handleReset}
          onUndoError={() => {
            if (lastGoodState) setEngineState(lastGoodState);
            setErrorMsg(null);
          }}
          onDismissError={() => setErrorMsg(null)}
        />

        {/* Plain-Language Manager Workspace + Side-by-Side Test a Change */}
        <section
          data-gsap-reveal
          className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1.62fr)_minmax(340px,0.78fr)]"
        >
          <ManagerPlanPanel
            plan={planData?.plan ?? undefined}
            monteCarlo={planData?.monte_carlo}
            planSummary={planData?.plan_summary}
            activeRisk={engineState.risk_aversion}
            budgetAssumed={Boolean(engineState.budget_assumed)}
            approvedAt={approvedAt}
            approvalClearedNotice={approvalClearedNotice}
            goalText={engineState.goal}
            busy={planBusy}
            onSelectRisk={(lam) =>
              executePlan(buildReq({ risk_aversion: lam, use_goal_parser: false }), true)
            }
            onApprove={handleApprove}
            onDownloadApproval={handleDownloadApproval}
            onInspect={setInspectedId}
            onRemoveCreator={handleToggleExclude}
            onUndoOverride={handleUndoOverride}
          />

          <PushbackWorkbench
            suggestedPrompts={planData?.suggested_pushbacks ?? []}
            entries={wbEntries}
            busy={wbBusy}
            engineState={engineState}
            creatorsMap={creatorsMap}
            minPoolPrice={minPoolPrice}
            onSend={handlePushback}
            onClear={() => setWbEntries([])}
            onInspect={setInspectedId}
            onForceInclude={handleToggleForce}
            onConfirmOverride={handleConfirmOverride}
            onCancelOverride={handleCancelOverride}
            onAnswerClarification={(patch) =>
              executePlan(buildReq({ ...patch, use_goal_parser: false }), true)
            }
          />
        </section>

        {/* All Technical Terms, Charts, Tables & API Paths live under "Technical details" */}
        <section
          id="technical"
          data-gsap-reveal
          className="rounded-2xl border border-slate-400/15 bg-[#0e1524]/95 p-4"
        >
          <button
            type="button"
            aria-expanded={techOpen}
            onClick={() => setTechOpen((v) => !v)}
            className="flex w-full cursor-pointer items-center justify-between gap-3 text-left"
          >
            <div>
              <h2 className="text-[15px] font-semibold text-white">Technical details</h2>
              <p className="text-[12px] text-slate-400">
                Advanced metrics, charts, optimization outputs, historical evaluation tables, and API paths.
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-400/20 bg-[#090d16] px-3 py-1.5 text-[12px] font-medium text-slate-200">
              <span>{techOpen ? "Hide" : "Show"}</span>
              {techOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            </span>
          </button>

          {techOpen ? (
            <div className="mt-4 flex flex-col gap-4 border-t border-slate-400/12 pt-4">
              <div className="rounded-xl border border-slate-400/12 bg-[#090d16] p-3.5 text-[12px] text-slate-300">
                <div className="font-mono text-[10.5px] font-bold uppercase tracking-wider text-cyan-400">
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
                  onSelectRisk={(lam) =>
                    executePlan(buildReq({ risk_aversion: lam, use_goal_parser: false }), true)
                  }
                />
                <MonteCarloChart monteCarlo={planData?.monte_carlo} />
              </section>

              <PortfolioExplorer
                picks={planData?.plan?.picks ?? []}
                budgetInr={engineState.budget_inr}
                topUnpickedIds={planData?.top_unpicked_ids ?? []}
                newPickIds={newPickIds}
                onInspect={setInspectedId}
                onPushback={handlePushback}
              />

              <FutureRevealBanner
                futureWindow={boot?.future_window}
                data={futureData}
                stale={futureStale}
                hasPicks={Boolean(planData?.plan?.picks.length)}
                onOpen={handleRevealFuture}
              />

              <AuditSection
                realityBoundary={boot?.reality_boundary ?? []}
                creators={boot?.creators ?? []}
                picks={planData?.plan?.picks ?? []}
                onInspect={setInspectedId}
                onPushback={handlePushback}
              />
            </div>
          ) : null}
        </section>

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-400/12 pt-4 text-[11.5px] text-slate-500">
          <span>Spend It Right — Creator Campaign Planner</span>
          <span>Simulated fees · Verify creator quotes before contracting</span>
        </footer>
      </main>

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
  );
}
