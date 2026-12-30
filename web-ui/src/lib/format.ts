import type { BlockingRule, CreatorRecord, EngineState, PlanPick } from "./types";

export const NICHE_LABELS_MAP: Record<string, string> = {
  skincare_beauty: "Skincare & Beauty",
  tech_gadgets: "Tech & Gadgets",
  fitness_nutrition: "Fitness & Nutrition",
  finance_student: "Finance & Student Money",
  cooking_food: "Cooking & Food",
  college_education: "College & Education",
  fashion_lifestyle: "Fashion & Lifestyle",
};

export function getCreatorBlockingRulesClient(
  creator: CreatorRecord | undefined,
  state: EngineState,
  minPoolPrice = 15000
): BlockingRule[] {
  if (!creator) return [];
  const rules: BlockingRule[] = [];
  const cid = creator.creator_id;
  const price = Number(creator.simulated_price_inr ?? creator.unit_price_inr ?? 0);
  const tau = Number(creator.trust_factor ?? 1);
  const flags = parsePipeList(creator.audit_flags).join("|");
  const stage = String(creator.trend_stage ?? "");
  const niche = String(creator.primary_niche ?? "");
  const allowed = state.allowed_niches ?? [];
  const manualExcl = state.manual_exclude ?? [];
  const capPct = Math.round(state.max_budget_share * 100);
  const capInr = Math.max(state.max_budget_share * state.budget_inr, minPoolPrice);

  if (manualExcl.includes(cid)) {
    rules.push({
      code: "manual_exclude",
      label: "Removed by you",
      reason: `You manually removed ${cid} from this plan.`,
    });
  }
  if (allowed.length > 0 && niche && !allowed.includes(niche)) {
    const cats = allowed.map((n) => NICHE_LABELS_MAP[n] ?? n).join(", ");
    rules.push({
      code: "brand_fit",
      label: "Brand fit",
      reason: `${cid} is in ${NICHE_LABELS_MAP[niche] ?? niche}, outside your selected categories (${cats}).`,
    });
  }
  if (price > state.budget_inr) {
    rules.push({
      code: "over_budget",
      label: "Total budget",
      reason: `${cid}'s simulated fee (${fmtINRExact(price)}) exceeds your total budget (${fmtINRExact(state.budget_inr)}).`,
    });
  }
  if (state.exclude_ad_fatigue && flags.includes("ad_fatigue")) {
    const desc = flags.includes("ad_fatigue_watch") ? "ad fatigue watch" : "ad fatigue";
    rules.push({
      code: "ad_fatigue",
      label: "Ad-fatigue filter",
      reason: `Your ad-fatigue filter blocks ${cid} (${desc}).`,
    });
  }
  if (price > capInr) {
    const sharePct = Math.round((price / Math.max(state.budget_inr, 1)) * 100);
    rules.push({
      code: "budget_cap",
      label: `${capPct}% limit`,
      reason: `${cid}'s simulated fee (${fmtINRExact(price)}, ${sharePct}% of budget) exceeds your ${capPct}% per-creator limit (${fmtINRExact(capInr)}).`,
    });
  }
  if (tau < state.min_trust) {
    rules.push({
      code: "min_trust",
      label: "Trust filter",
      reason: `${cid}'s reliability (${tau.toFixed(2)}) is below your minimum (${state.min_trust.toFixed(2)}).`,
    });
  }
  if (state.avoid_fading && stage === "fading") {
    rules.push({
      code: "avoid_fading",
      label: "Avoid-fading filter",
      reason: `Your avoid-fading filter blocks ${cid} (recent topic trend is fading).`,
    });
  }
  return rules;
}

export const NICHE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "all", label: "All 7 Niches" },
  { value: "skincare_beauty", label: "Skincare & Beauty" },
  { value: "tech_gadgets", label: "Tech & Gadgets" },
  { value: "fitness_nutrition", label: "Fitness & Nutrition" },
  { value: "finance_student", label: "Finance & Student Money" },
  { value: "cooking_food", label: "Cooking & Food" },
  { value: "college_education", label: "College & Education" },
  { value: "fashion_lifestyle", label: "Fashion & Lifestyle" },
];

export function formatNiche(niche: string | undefined): string {
  if (!niche) return "All Niches";
  const match = NICHE_OPTIONS.find((o) => o.value === niche);
  if (match) return match.label;
  return niche
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatToken(raw: string): string {
  return raw
    .trim()
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function parsePipeList(val: string | string[] | undefined | null): string[] {
  if (Array.isArray(val)) return val.map(String).map((s) => s.trim()).filter(Boolean);
  if (typeof val !== "string") return [];
  const t = val.trim();
  if (!t || t.toLowerCase() === "none") return [];
  return t
    .split(/[|,;]/)
    .map((s) => s.trim())
    .filter((s) => s && s.toLowerCase() !== "none");
}

export function fmtINRCompact(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1e7) return `${sign}₹${(abs / 1e7).toFixed(abs >= 1e8 ? 1 : 2)}Cr`;
  if (abs >= 1e5) return `${sign}₹${(abs / 1e5).toFixed(abs >= 1e6 ? 1 : 2)}L`;
  if (abs >= 1e3) return `${sign}₹${(abs / 1e3).toFixed(abs >= 1e4 ? 0 : 1)}K`;
  return `${sign}₹${Math.round(abs).toLocaleString("en-IN")}`;
}

export function fmtINRExact(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(val);
}

export function fmtViews(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1e9) return `${sign}${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}${(abs / 1e6).toFixed(abs >= 1e7 ? 1 : 2)}M`;
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(abs >= 1e5 ? 0 : 1)}K`;
  return `${sign}${Math.round(abs).toLocaleString("en-IN")}`;
}

export function fmtViewsExact(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return Math.round(val).toLocaleString("en-IN");
}

export function fmtSignedViews(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return `${val > 0 ? "+" : ""}${fmtViews(val)}`;
}

export function fmtPct(val: number | null | undefined, digits = 1, signed = false): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const prefix = signed && val > 0 ? "+" : "";
  return `${prefix}${val.toFixed(digits)}%`;
}

export function pickHigh80(pick: Pick<PlanPick, "pred_views_high80" | "pred_high80">): number {
  return Number(pick.pred_views_high80 ?? pick.pred_high80 ?? 0);
}

export function trendToneClass(stage: string | undefined): string {
  const s = String(stage ?? "").toLowerCase();
  if (s.includes("ris") || s.includes("grow") || s.includes("break") || s.includes("hot") || s.includes("emerg")) {
    return "border-emerald-500/40 bg-emerald-500/12 text-emerald-300";
  }
  if (s.includes("fad") || s.includes("declin") || s.includes("cool") || s.includes("drop")) {
    return "border-rose-500/40 bg-rose-500/12 text-rose-300";
  }
  return "border-cyan-500/35 bg-cyan-500/10 text-cyan-200";
}

export function auditToneClass(status: string | undefined, flags: string | string[] | undefined): string {
  const s = String(status ?? "").toLowerCase();
  const hasFlags = parsePipeList(flags).length > 0;
  if (s.includes("fail") || s.includes("high") || s.includes("risk") || s.includes("flag")) {
    return "border-rose-500/40 bg-rose-500/12 text-rose-300";
  }
  if (s.includes("verify") || s.includes("watch") || s.includes("caution") || hasFlags) {
    return "border-amber-500/40 bg-amber-500/12 text-amber-200";
  }
  return "border-emerald-500/40 bg-emerald-500/12 text-emerald-300";
}

export function exportPicksToCsv(picks: PlanPick[], budgetInr: number): void {
  const cols: Array<keyof PlanPick> = [
    "creator_id",
    "primary_niche",
    "subscriber_tier",
    "posts",
    "unit_price_inr",
    "total_cost_inr",
    "budget_share_pct",
    "price_label",
    "pred_views_q50",
    "pred_views_low80",
    "pred_views_high80",
    "trend_stage",
    "trend_multiplier",
    "trust_factor",
    "audit_status",
    "audit_flags",
    "pilot_capped",
    "conflict_resolution",
    "top_topics",
    "utility_score",
  ];
  const cell = (v: unknown) => {
    const s = Array.isArray(v) ? v.join(" | ") : String(v ?? "");
    return `"${s.replace(/"/g, '""')}"`;
  };
  const csv = [
    cols.join(","),
    ...picks.map((p) => cols.map((k) => cell(p[k])).join(",")),
  ].join("\n");

  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `spend-it-right-${Math.round(budgetInr / 100000)}L-plan.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
