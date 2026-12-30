export interface TopicEntry {
  topic?: string;
  label?: string;
  name?: string;
  stage?: string;
  trend_stage?: string;
  multiplier?: number;
  trend_multiplier?: number;
  post_count?: number;
  [key: string]: unknown;
}

export interface CreatorRecord {
  creator_id: string;
  primary_niche: string;
  subscriber_tier: string;
  subscriber_count_snapshot?: number;
  subscriber_snapshot_note?: string;
  pre_cutoff_posts?: number;
  pre_cutoff_median_views?: number;
  test_window_posts?: number;
  simulated_price_inr?: number;
  unit_price_inr?: number;
  price_is_simulated?: boolean;
  price_label?: string;
  top_topics?: string | string[];
  trend_stage: string;
  trend_multiplier: number;
  median_like_rate?: number;
  median_comment_rate?: number;
  like_rate_robust_z?: number;
  view_volatility_log_std?: number;
  low_eng_spike_posts?: number;
  sponsored_last_30d_pre?: number;
  sponsored_last_90d_pre?: number;
  sponsored_vs_organic_ratio?: number;
  clickbait_rate?: number;
  trust_factor: number;
  audit_status: string;
  audit_flags: string | string[];
  audit_note?: string;
  content_format?: string;
  short_share_recent?: number;
  pred_views_q50: number;
  pred_views_low80: number;
  pred_views_high80: number;
  pred_short_q50?: number;
  pred_long_q50?: number;
  [key: string]: unknown;
}

export interface BlockingRule {
  code: string;
  label: string;
  reason: string;
}

export interface ActiveOverride {
  creator_id: string;
  blocking_rules: BlockingRule[];
}

export interface PlanPick {
  creator_id: string;
  primary_niche: string;
  subscriber_tier: string;
  posts: number;
  unit_price_inr: number;
  total_cost_inr: number;
  budget_share_pct: number;
  price_label: string;
  pred_views_q50: number;
  pred_views_low80: number;
  pred_views_high80: number;
  pred_high80?: number;
  trend_stage: string;
  trend_multiplier: number;
  trust_factor: number;
  audit_status: string;
  audit_flags: string | string[];
  pilot_capped: boolean;
  conflict_resolution: string;
  top_topics: string | string[];
  utility_score: number;
  match_role?: string;
  confidence_level?: "Low" | "Moderate" | "Higher" | string;
  confidence_reason?: string;
  simple_reason?: string;
  spend_share_pct?: number;
  view_share_pct?: number;
  low_view_share_warning?: boolean;
  low_view_share_message?: string;
}

export interface CampaignPlan {
  success?: boolean;
  budget_inr: number;
  spent_inr: number;
  unspent_inr: number;
  target_niche: string;
  max_creator_budget_share_pct: number;
  creators_backed: number;
  total_posts: number;
  expected_views_q50: number;
  expected_views_low80: number;
  expected_views_high80: number;
  effective_cpm_inr_simulated: number;
  objective_utility: number;
  picks: PlanPick[];
}

export interface EngineState {
  goal: string;
  budget_inr: number;
  budget_assumed?: boolean;
  target_niche: string;
  audience_niche?: string | null;
  allowed_niches?: string[];
  brand_fit_excluded_count?: number;
  risk_aversion: number;
  max_budget_share: number;
  min_trust: number;
  exclude_ad_fatigue: boolean;
  avoid_fading: boolean;
  target_views: number | null;
  force_include: string[];
  exclude: string[];
  manual_exclude?: string[];
  compiler_mode?: string;
}

export interface PlanRequest {
  goal: string;
  use_goal_parser: boolean;
  budget_inr: number;
  target_niche: string;
  audience_niche?: string | null;
  allowed_niches?: string[];
  risk_aversion: number;
  max_budget_share: number;
  min_trust: number;
  exclude_ad_fatigue: boolean;
  avoid_fading: boolean;
  target_views: number | null;
  force_include: string[];
  exclude: string[];
  manual_exclude?: string[];
  override_cap: boolean;
}

export interface NumericVerification {
  verified: boolean;
  llm_invented_numbers: number;
  checked_tokens: number;
  blocked_texts?: number;
  unverified_tokens?: string[];
}

export interface HealthResponse {
  status: string;
  version: string;
  creators: number;
  niches: number;
}

export interface PlanSummary {
  categories_used: string[];
  allowed_niches: string[];
  product_niche: string;
  audience_niche: string | null;
  excluded_by_brand_fit_count: number;
  excluded_by_brand_fit_sample: string[];
  has_user_target?: boolean;
  target_source: string | null;
  range_label: string;
  all_risk_options_same_plan: boolean;
  distinct_risk_plan_count: number;
  total_risk_options: number;
  low_efficiency_warnings?: string[];
  active_overrides?: ActiveOverride[];
  niche_weight_note?: string | null;
  what_was_given_up: string[];
  what_could_prove_wrong: string[];
}

export interface MonteCarloBin {
  from_views: number;
  to_views: number;
  count: number;
}

export interface MonteCarloResult {
  n_sims: number;
  market_correlation?: number;
  var_95_floor?: number;
  portfolio_p10?: number;
  portfolio_p50?: number;
  portfolio_p90?: number;
  target_views: number;
  target_hit_prob_pct: number;
  histogram?: MonteCarloBin[];
}

export interface ParetoPoint {
  risk_aversion: number;
  label: string;
  expected_views_q50: number;
  expected_views_low80: number;
  expected_views_high80: number;
  spent_inr: number;
  creators_backed: number;
  is_distinct: boolean;
  picks_ids: string[];
}

export interface ParserMeta {
  source: "gemini" | "rules_fallback" | "rules_manual";
  model: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  llm_numbers_allowed: boolean;
}

export interface ClarifyingOption {
  label: string;
  patch: Partial<PlanRequest>;
}

export interface ClarifyingQuestion {
  id: string;
  reason: string;
  question: string;
  options: ClarifyingOption[];
}

export interface PlanResponse {
  plan: CampaignPlan | null;
  state: EngineState;
  solve_ms?: number;
  monte_carlo?: MonteCarloResult;
  pareto_frontier?: ParetoPoint[];
  suggested_pushbacks?: string[];
  top_unpicked_ids?: string[];
  needs_clarification?: boolean;
  clarifying_question?: ClarifyingQuestion | null;
  parsed_intent?: Record<string, unknown> | null;
  parser_meta?: ParserMeta;
  numeric_verification?: NumericVerification;
  all_risk_options_same_plan?: boolean;
  distinct_risk_plan_count?: number;
  plan_summary?: PlanSummary;
}

export interface CounterfactualDetail {
  creator_id: string;
  already_in_plan?: boolean;
  error?: string;
  message?: string;
  creator_price_inr?: number;
  creator_pred_views_q50?: number;
  creator_trust_factor?: number;
  creator_audit_flags?: string | string[];
  creator_trend_stage?: string;
  dropped_creators?: string[];
  newly_added_creators?: string[];
  expected_views_delta?: number;
  expected_views_delta_pct?: number;
  downside_floor_delta_pct?: number;
  risk_adjusted_score_delta_pct?: number;
  verdict?: string;
  outside_brand_fit?: boolean;
  blocking_rules?: BlockingRule[];
}

export interface NegotiationDetail {
  creator_id: string;
  already_optimal?: boolean;
  reachable: boolean;
  current_price_inr?: number;
  break_even_price_inr?: number | null;
  discount_needed_inr?: number;
  discount_needed_pct?: number;
  note: string;
}

export interface PushbackCounterfactualResponse {
  action: "counterfactual";
  solve_ms: number;
  counterfactual: CounterfactualDetail;
  negotiation: NegotiationDetail;
  parsed_intent?: Record<string, unknown>;
  parser_meta?: ParserMeta;
  numeric_verification?: NumericVerification;
  state: EngineState;
}

export interface PushbackClarificationResponse {
  action: "clarification";
  solve_ms: number;
  clarifying_question: ClarifyingQuestion;
  parsed_intent?: Record<string, unknown>;
  parser_meta?: ParserMeta;
  numeric_verification?: NumericVerification;
  state: EngineState;
}

export interface ReoptDiff {
  note: string;
  budget_before: number;
  budget_after: number;
  views_before: number;
  views_after: number;
  reach_retained_pct: number;
  low80_before?: number;
  low80_after?: number;
  downside_floor_delta_pct?: number;
  avg_trust_before?: number;
  avg_trust_after?: number;
  trust_delta?: number;
  creators_before?: number;
  creators_after?: number;
  dropped: string[];
  added: string[];
}

export interface PushbackReoptimizedResponse extends Omit<PlanResponse, "plan" | "solve_ms" | "monte_carlo" | "pareto_frontier" | "suggested_pushbacks" | "top_unpicked_ids"> {
  action: "reoptimized";
  plan: CampaignPlan;
  solve_ms: number;
  monte_carlo: MonteCarloResult;
  pareto_frontier: ParetoPoint[];
  suggested_pushbacks: string[];
  top_unpicked_ids: string[];
  diff: ReoptDiff;
}

export interface PushbackConfirmOverrideResponse {
  action: "confirm_override";
  creator_id: string;
  blocking_rules: BlockingRule[];
  message: string;
  solve_ms: number;
  parsed_intent?: Record<string, unknown>;
  parser_meta?: ParserMeta;
  numeric_verification?: NumericVerification;
  state: EngineState;
}

export type PushbackResponse =
  | PushbackCounterfactualResponse
  | PushbackReoptimizedResponse
  | PushbackClarificationResponse
  | PushbackConfirmOverrideResponse;

export interface FutureCreatorResult {
  creator_id: string;
  posts: number;
  future_posts_observed?: number;
  pred_q50: number;
  pred_low80: number;
  pred_high80: number;
  actual_unseen_views: number | null;
  within_80_cqr: boolean | null;
}

export interface LlmBaselineSummary {
  llm_model_name: string;
  budget_inr: number;
  max_creator_cap_pct: number;
  most_followed: {
    actual_unseen_views: number;
    creators: number;
    spent_inr: number;
  };
  raw_llm: {
    raw_spent_inr: number;
    valid_spent_inr: number;
    valid_creators: number;
    valid_posts: number;
    actual_unseen_views: number;
    violations?: string[];
    clean_picks?: Array<{ creator_id: string; posts: number; cost_inr: number }>;
  };
  our_3agent_milp: {
    actual_unseen_views: number;
    creators: number;
    spent_inr: number;
  };
  milp_multiplier_vs_raw_llm: number;
  milp_multiplier_vs_most_followed: number;
}

export interface RevealFutureResponse {
  window: string;
  evaluated_creators: number;
  total_creators: number;
  cqr_hit_count: number;
  total_pred_q50: number;
  total_pred_low80: number;
  total_pred_high80: number;
  total_actual_unseen_views: number;
  portfolio_within_80_band: boolean | null;
  same_budget_most_followed_actual: number;
  advantage_vs_most_followed: number | null;
  three_way_benchmark: LlmBaselineSummary | null;
  v4_portfolio_benchmark?: Record<string, {
    n_runs: number;
    wins: number;
    ties: number;
    losses: number;
    wtl: string;
    median_ratio: number;
    median_ratio_ci95: [number, number];
    worst_min_ratio: number;
    downside_p10_ratio: number;
  }> | null;
  creators: FutureCreatorResult[];
}

export interface Step4Audit {
  model_metrics?: { log_mae: number; mdape_pct: number; within_2x_pct: number };
  baseline_recent_mean?: { log_mae: number; mdape_pct: number; within_2x_pct: number };
  baseline_recent_med?: { log_mae: number; mdape_pct: number; within_2x_pct: number };
  improvement_vs_mean_pct?: { log_mae: number; mdape: number };
  improvement_vs_med_pct?: { log_mae: number; mdape: number };
  cqr_80_calibration?: {
    raw_cov_pct: number;
    cqr_cov_pct: number;
    q_hat: number;
    width_high_vs_low_vol?: number[];
  };
  budget_backtest_10L?: {
    multiplier: number;
    model_plan?: { creators: number; posts: number; spent_inr: number; actual_views: number; pred_views: number };
    most_followed_plan?: { creators: number; posts: number; spent_inr: number; actual_views: number; pred_views: number };
  };
}

export interface Step6Audit {
  solve_time_ms?: number;
  backtest_diversified_40cap?: {
    most_followed_actual_views: number;
    milp_3agent_actual_views: number;
    multiplier: number;
    milp_creators: number;
    milp_spent_inr: number;
  };
  backtest_unrestricted_mega?: {
    most_followed_actual_views: number;
    milp_3agent_actual_views: number;
    multiplier: number;
  };
  budget_cut_10L_to_6L?: {
    budget_cut_pct: number;
    reach_retained_pct: number;
    dropped_creators: string[];
  };
  sensitivity_proof?: {
    marginal_creator: string;
    marginal_minus20pct_changed: boolean;
    anchor_creator: string;
    anchor_changed: boolean;
    overall_passed: boolean;
  };
}

export interface BootstrapResponse {
  version?: string;
  total_creators: number;
  niche_count?: number;
  niches?: string[];
  cutoff_date: string;
  future_window: string;
  gemini_model?: string;
  topics: TopicEntry[] | string[];
  step4_audit: Step4Audit;
  step6_audit: Step6Audit;
  llm_baseline: LlmBaselineSummary | null;
  v4_eval_summary?: {
    part2?: Record<string, unknown>;
    part3?: Record<string, unknown>;
  };
  creators: CreatorRecord[];
  reality_boundary: string[];
}

export interface CachedDemoV4 {
  generated_from: string;
  health: HealthResponse;
  bootstrap: BootstrapResponse;
  demo_goal: string;
  top_excluded_creator_id: string;
  step1_plan_10L: PlanResponse;
  step2_why_not_message: string;
  step2_why_not: PushbackCounterfactualResponse;
  step3_cut_message: string;
  step3_plan_6L: PushbackReoptimizedResponse;
  step5_reveal_10L: RevealFutureResponse;
  step5_reveal_6L: RevealFutureResponse;
}

export interface PushbackThreadItem {
  id: string;
  message: string;
  status: "pending" | "done" | "error";
  response?: PushbackResponse;
  error?: string;
  cancelled?: boolean;
  confirmed?: boolean;
}
