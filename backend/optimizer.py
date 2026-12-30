import numpy as np
import pandas as pd
from scipy.optimize import milp, LinearConstraint, Bounds

NICHE_ADJACENCY = {
    "skincare_beauty": {"skincare_beauty": 1.00, "college_lifestyle": 0.72, "fitness_wellness": 0.55, "tech_gadgets": 0.25},
    "fitness_wellness": {"fitness_wellness": 1.00, "college_lifestyle": 0.72, "skincare_beauty": 0.55, "tech_gadgets": 0.30},
    "college_lifestyle": {"college_lifestyle": 1.00, "skincare_beauty": 0.75, "fitness_wellness": 0.75, "tech_gadgets": 0.75},
    "tech_gadgets": {"tech_gadgets": 1.00, "college_lifestyle": 0.75, "fitness_wellness": 0.35, "skincare_beauty": 0.25},
    "all": {"skincare_beauty": 1.00, "fitness_wellness": 1.00, "college_lifestyle": 1.00, "tech_gadgets": 1.00},
}


def resolve_agent_conflict(row: pd.Series) -> dict:
    trend_m = float(row["trend_multiplier"])
    tau = float(row["trust_factor"])
    stage = str(row["trend_stage"])
    flags = str(row["audit_flags"])

    if trend_m >= 1.03 and tau < 0.80:
        return {
            "has_conflict": True,
            "conflict_type": "trend_bullish_vs_auditor_caution",
            "max_posts_allowed": 1,
            "resolution": (
                f"Trend Scout sees {stage} demand ({trend_m:.2f}x), while Campaign Auditor flags "
                f"verification items ({flags.replace('|', ', ')}, reliability {tau:.2f}). "
                "Resolved by capping to a 1-post pilot test instead of scaling full spend."
            ),
        }
    if tau < 0.80:
        return {
            "has_conflict": True,
            "conflict_type": "auditor_caution_pilot_cap",
            "max_posts_allowed": 1,
            "resolution": (
                f"Campaign Auditor flagged verification items ({flags.replace('|', ', ')}, reliability {tau:.2f}). "
                "Capped to 1 pilot post until metrics are verified."
            ),
        }
    if trend_m <= 0.94 and tau >= 0.95:
        return {
            "has_conflict": True,
            "conflict_type": "clean_creator_in_fading_topic",
            "max_posts_allowed": 2,
            "resolution": (
                f"Campaign Auditor rates creator clean (reliability {tau:.2f}), but Trend Scout detects "
                f"fading topic share ({trend_m:.2f}x). Discounted expected reach accordingly."
            ),
        }
    return {
        "has_conflict": False,
        "conflict_type": "aligned",
        "max_posts_allowed": 2,
        "resolution": "All three agents aligned.",
    }


def optimize_campaign(
    creators_df: pd.DataFrame,
    budget_inr: int = 1_000_000,
    target_niche: str = "all",
    risk_aversion: float = 0.35,
    max_posts_per_creator: int = 2,
    max_budget_share: float = 0.40,
    second_post_overlap_factor: float = 0.78,
    force_include: list[str] | None = None,
    exclude: list[str] | None = None,
    strict_niche_only: bool = False,
    min_trust: float = 0.0,
    exclude_ad_fatigue: bool = False,
    avoid_fading: bool = False,
) -> dict:
    force_set = set(force_include or [])
    exclude_set = set(exclude or [])

    df = creators_df.copy().reset_index(drop=True)
    if strict_niche_only and target_niche != "all":
        df = df[(df["primary_niche"] == target_niche) | (df["creator_id"].isin(force_set))].reset_index(drop=True)

    n = len(df)
    if n == 0 or budget_inr <= 0:
        return {"success": False, "error": "No eligible creators or invalid budget."}

    adj_map = NICHE_ADJACENCY.get(target_niche, NICHE_ADJACENCY["all"])
    prices = df["simulated_price_inr"].to_numpy(dtype=float)
    cap_inr = max(float(max_budget_share * budget_inr), float(np.min(prices)))

    c_obj = np.zeros(2 * n, dtype=float)
    lb = np.zeros(2 * n, dtype=float)
    ub = np.zeros(2 * n, dtype=float)
    utilities = np.zeros(n, dtype=float)
    conflicts_meta = []

    for i, r in df.iterrows():
        cid = str(r["creator_id"])
        price = float(r["simulated_price_inr"])
        niche_fit = float(adj_map.get(str(r["primary_niche"]), 0.40))
        trend_m = float(r["trend_multiplier"])
        tau = float(r["trust_factor"])
        v50 = float(r["pred_views_q50"])
        vlo = float(r["pred_views_low80"])

        risk_adj_views = (1.0 - risk_aversion) * v50 + risk_aversion * vlo
        u_i = risk_adj_views * niche_fit * trend_m * tau
        utilities[i] = u_i

        c_obj[i] = -u_i
        c_obj[n + i] = -(u_i * second_post_overlap_factor)

        conf = resolve_agent_conflict(r)
        conflicts_meta.append(conf)

        if cid in exclude_set or price > budget_inr:
            continue

        if cid in force_set:
            lb[i] = 1.0
            ub[i] = 1.0
            allow_second = max_posts_per_creator >= 2 and conf["max_posts_allowed"] >= 2 and (2.0 * price) <= cap_inr
            ub[n + i] = 1.0 if allow_second else 0.0
            continue

        # Neuro-symbolic hard constraints (compiled from plain-English manager rules)
        if tau < min_trust:
            continue
        if exclude_ad_fatigue and "ad_fatigue" in str(r["audit_flags"]):
            continue
        if avoid_fading and str(r["trend_stage"]) == "fading":
            continue
        if price > cap_inr:
            continue

        ub[i] = 1.0
        allow_second = max_posts_per_creator >= 2 and conf["max_posts_allowed"] >= 2 and (2.0 * price) <= cap_inr
        ub[n + i] = 1.0 if allow_second else 0.0

    A = np.zeros((1 + n, 2 * n), dtype=float)
    A[0, :n] = prices
    A[0, n:] = prices
    for i in range(n):
        A[1 + i, i] = -1.0
        A[1 + i, n + i] = 1.0

    upper_rhs = np.zeros(1 + n, dtype=float)
    upper_rhs[0] = float(budget_inr)

    res = milp(
        c=c_obj,
        integrality=np.ones(2 * n, dtype=int),
        bounds=Bounds(lb=lb, ub=ub),
        constraints=LinearConstraint(A, -np.inf, upper_rhs),
    )

    if not res.success or res.x is None:
        return {"success": False, "error": f"No feasible portfolio under current constraints ({res.message})."}

    sol = np.round(res.x).astype(int)
    x1, x2 = sol[:n], sol[n:]

    picks = []
    tot_cost = 0
    tot_q50 = 0.0
    tot_low80 = 0.0
    tot_high80 = 0.0
    tot_util = 0.0

    for i in range(n):
        slots = int(x1[i] + x2[i])
        if slots <= 0:
            continue
        r = df.iloc[i]
        cost = int(slots * r["simulated_price_inr"])
        q50 = slots * float(r["pred_views_q50"])
        lo80 = slots * float(r["pred_views_low80"])
        hi80 = slots * float(r["pred_views_high80"])
        util = float(utilities[i]) * (1.0 + (second_post_overlap_factor if slots == 2 else 0.0))

        tot_cost += cost
        tot_q50 += q50
        tot_low80 += lo80
        tot_high80 += hi80
        tot_util += util

        conf = conflicts_meta[i]
        picks.append(
            {
                "creator_id": str(r["creator_id"]),
                "primary_niche": str(r["primary_niche"]),
                "subscriber_tier": str(r["subscriber_tier"]),
                "posts": slots,
                "unit_price_inr": int(r["simulated_price_inr"]),
                "total_cost_inr": cost,
                "budget_share_pct": round(cost / max(budget_inr, 1) * 100.0, 1),
                "price_label": "Simulated",
                "pred_views_q50": int(round(q50)),
                "pred_views_low80": int(round(lo80)),
                "pred_views_high80": int(round(hi80)),
                "trend_stage": str(r["trend_stage"]),
                "trend_multiplier": float(r["trend_multiplier"]),
                "trust_factor": float(r["trust_factor"]),
                "audit_status": str(r["audit_status"]),
                "audit_flags": str(r["audit_flags"]),
                "pilot_capped": bool(conf["max_posts_allowed"] == 1),
                "conflict_resolution": conf["resolution"],
                "top_topics": str(r["top_topics"]),
                "utility_score": round(util, 1),
            }
        )

    picks.sort(key=lambda p: p["total_cost_inr"], reverse=True)
    return {
        "success": True,
        "budget_inr": int(budget_inr),
        "spent_inr": int(tot_cost),
        "unspent_inr": int(budget_inr - tot_cost),
        "target_niche": target_niche,
        "max_creator_budget_share_pct": int(round(max_budget_share * 100)),
        "creators_backed": len(picks),
        "total_posts": sum(p["posts"] for p in picks),
        "expected_views_q50": int(round(tot_q50)),
        "expected_views_low80": int(round(tot_low80)),
        "expected_views_high80": int(round(tot_high80)),
        "effective_cpm_inr_simulated": round(tot_cost / max(tot_q50 / 1000.0, 1e-6), 2),
        "objective_utility": round(tot_util, 1),
        "picks": picks,
    }


def explain_why_not(
    creators_df: pd.DataFrame,
    creator_id: str,
    budget_inr: int = 1_000_000,
    target_niche: str = "all",
    risk_aversion: float = 0.35,
    max_budget_share: float = 0.40,
    min_trust: float = 0.0,
    exclude_ad_fatigue: bool = False,
    avoid_fading: bool = False,
) -> dict:
    base = optimize_campaign(
        creators_df, budget_inr=budget_inr, target_niche=target_niche, risk_aversion=risk_aversion,
        max_budget_share=max_budget_share, min_trust=min_trust,
        exclude_ad_fatigue=exclude_ad_fatigue, avoid_fading=avoid_fading,
    )
    base_ids = {p["creator_id"] for p in base.get("picks", [])}

    if creator_id in base_ids:
        return {"creator_id": creator_id, "already_in_plan": True, "message": f"{creator_id} is already selected in the optimal plan."}

    row_match = creators_df[creators_df["creator_id"] == creator_id]
    if row_match.empty:
        return {"creator_id": creator_id, "error": f"{creator_id} not found."}

    forced = optimize_campaign(
        creators_df, budget_inr=budget_inr, target_niche=target_niche, risk_aversion=risk_aversion,
        max_budget_share=max_budget_share, force_include=[creator_id],
        min_trust=min_trust, exclude_ad_fatigue=exclude_ad_fatigue, avoid_fading=avoid_fading,
    )
    if not forced.get("success"):
        return {"creator_id": creator_id, "already_in_plan": False, "error": forced.get("error")}

    forced_ids = {p["creator_id"] for p in forced["picks"]}
    dropped = sorted(list(base_ids - forced_ids))
    added = sorted(list(forced_ids - base_ids))

    views_delta = forced["expected_views_q50"] - base["expected_views_q50"]
    views_delta_pct = round(views_delta / max(base["expected_views_q50"], 1) * 100.0, 1)
    low80_delta = forced["expected_views_low80"] - base["expected_views_low80"]
    low80_delta_pct = round(low80_delta / max(base["expected_views_low80"], 1) * 100.0, 1)
    util_delta_pct = round((forced["objective_utility"] - base["objective_utility"]) / max(base["objective_utility"], 1) * 100.0, 1)

    r = row_match.iloc[0]
    cap_inr = max_budget_share * budget_inr
    cap_note = (
        f" (exceeds {int(round(max_budget_share*100))}% single-creator cap at {round(int(r['simulated_price_inr'])/budget_inr*100)}% of budget)"
        if int(r["simulated_price_inr"]) > cap_inr
        else ""
    )
    return {
        "creator_id": creator_id,
        "already_in_plan": False,
        "creator_price_inr": int(r["simulated_price_inr"]),
        "creator_pred_views_q50": int(round(float(r["pred_views_q50"]))),
        "creator_trust_factor": float(r["trust_factor"]),
        "creator_audit_flags": str(r["audit_flags"]),
        "creator_trend_stage": str(r["trend_stage"]),
        "dropped_creators": dropped,
        "newly_added_creators": added,
        "expected_views_delta": int(views_delta),
        "expected_views_delta_pct": views_delta_pct,
        "downside_floor_delta_pct": low80_delta_pct,
        "risk_adjusted_score_delta_pct": util_delta_pct,
        "verdict": (
            f"Forcing {creator_id} (Rs {int(r['simulated_price_inr']):,} Simulated{cap_note}, reliability {r['trust_factor']:.2f}, "
            f"trend {r['trend_stage']}) displaces {', '.join(dropped) if dropped else 'existing post slots'}, "
            f"changing expected views by {views_delta_pct:+.1f}% ({views_delta:+,} views), "
            f"downside floor by {low80_delta_pct:+.1f}%, and overall risk-adjusted utility by {util_delta_pct:+.1f}%."
        ),
    }


# --- ENDGAME UPGRADE 1: EXACT BREAK-EVEN NEGOTIATION PRICE (MILP SHADOW PRICING) ---
def compute_negotiation_price(
    creators_df: pd.DataFrame,
    creator_id: str,
    budget_inr: int = 1_000_000,
    target_niche: str = "all",
    risk_aversion: float = 0.35,
    max_budget_share: float = 0.40,
    min_trust: float = 0.0,
    exclude_ad_fatigue: bool = False,
    avoid_fading: bool = False,
) -> dict:
    row_match = creators_df[creators_df["creator_id"] == creator_id]
    if row_match.empty:
        return {"creator_id": creator_id, "reachable": False, "note": f"{creator_id} not found."}

    current_price = int(row_match.iloc[0]["simulated_price_inr"])
    base = optimize_campaign(
        creators_df, budget_inr=budget_inr, target_niche=target_niche, risk_aversion=risk_aversion,
        max_budget_share=max_budget_share, min_trust=min_trust,
        exclude_ad_fatigue=exclude_ad_fatigue, avoid_fading=avoid_fading,
    )
    if any(p["creator_id"] == creator_id for p in base.get("picks", [])):
        return {
            "creator_id": creator_id,
            "already_optimal": True,
            "reachable": True,
            "current_price_inr": current_price,
            "break_even_price_inr": current_price,
            "discount_needed_pct": 0.0,
            "note": f"{creator_id} is already optimal at Rs {current_price:,} (no negotiation discount needed).",
        }

    def is_selected_at(test_price: int) -> bool:
        mod = creators_df.copy()
        mod.loc[mod["creator_id"] == creator_id, "simulated_price_inr"] = test_price
        p = optimize_campaign(
            mod, budget_inr=budget_inr, target_niche=target_niche, risk_aversion=risk_aversion,
            max_budget_share=max_budget_share, min_trust=min_trust,
            exclude_ad_fatigue=exclude_ad_fatigue, avoid_fading=avoid_fading,
        )
        return p.get("success", False) and any(x["creator_id"] == creator_id for x in p["picks"])

    lo, hi = 10_000, min(current_price, int(max_budget_share * budget_inr))
    if hi < lo or not is_selected_at(lo):
        return {
            "creator_id": creator_id,
            "already_optimal": False,
            "reachable": False,
            "current_price_inr": current_price,
            "break_even_price_inr": None,
            "note": f"{creator_id} does not enter the optimal plan even at Rs {lo:,} under current trust/trend constraints.",
        }

    # 10-step exact binary search on MILP shadow price
    best_price = lo
    for _ in range(10):
        mid = (lo + hi) // 2
        if is_selected_at(mid):
            best_price = mid
            lo = mid + 1
        else:
            hi = mid - 1

    # Round down cleanly to nearest Rs 5,000 and verify
    clean_price = max(10_000, (best_price // 5_000) * 5_000)
    if not is_selected_at(clean_price):
        clean_price = max(10_000, clean_price - 5_000)
    discount_inr = current_price - clean_price
    discount_pct = round(discount_inr / max(current_price, 1) * 100.0, 1)

    return {
        "creator_id": creator_id,
        "already_optimal": False,
        "reachable": True,
        "current_price_inr": current_price,
        "break_even_price_inr": int(clean_price),
        "discount_needed_inr": int(discount_inr),
        "discount_needed_pct": discount_pct,
        "note": (
            f"CFO Negotiation Target: {creator_id} is overpriced at Rs {current_price:,}, but if you negotiate "
            f"the fee down to Rs {clean_price:,} (-{discount_pct}%), {creator_id} automatically enters the optimal portfolio."
        ),
    }


# --- ENDGAME UPGRADE 2: 7-POINT PARETO EFFICIENT FRONTIER ---
def compute_pareto_frontier(
    creators_df: pd.DataFrame,
    budget_inr: int = 1_000_000,
    target_niche: str = "all",
    max_budget_share: float = 0.40,
    force_include: list[str] | None = None,
    exclude: list[str] | None = None,
    min_trust: float = 0.0,
    exclude_ad_fatigue: bool = False,
    avoid_fading: bool = False,
) -> list[dict]:
    points_spec = [
        (0.00, "Max Upside"),
        (0.15, "Growth"),
        (0.35, "Balanced"),
        (0.50, "Prudent"),
        (0.65, "Safe"),
        (0.85, "Defensive"),
        (1.00, "Max Floor"),
    ]
    frontier = []
    seen = set()
    for lam, label in points_spec:
        plan = optimize_campaign(
            creators_df, budget_inr=budget_inr, target_niche=target_niche, risk_aversion=lam,
            max_budget_share=max_budget_share, force_include=force_include, exclude=exclude,
            min_trust=min_trust, exclude_ad_fatigue=exclude_ad_fatigue, avoid_fading=avoid_fading,
        )
        if not plan.get("success"):
            continue
        sig = tuple(sorted((p["creator_id"], p["posts"]) for p in plan["picks"]))
        frontier.append(
            {
                "risk_aversion": lam,
                "label": label,
                "expected_views_q50": plan["expected_views_q50"],
                "expected_views_low80": plan["expected_views_low80"],
                "expected_views_high80": plan["expected_views_high80"],
                "spent_inr": plan["spent_inr"],
                "creators_backed": plan["creators_backed"],
                "is_distinct": sig not in seen,
                "picks_ids": [p["creator_id"] for p in plan["picks"]],
            }
        )
        seen.add(sig)
    return frontier


# --- ENDGAME UPGRADE 3: 2,000-DRAW PORTFOLIO MONTE CARLO CQR RISK ENGINE ---
def simulate_portfolio_monte_carlo(
    picks: list[dict],
    target_views: int | None = None,
    n_sims: int = 2000,
    rho_market: float = 0.25,
    seed: int = 42,
) -> dict:
    if not picks:
        return {"n_sims": 0, "target_views": 0, "target_hit_prob_pct": 0.0}

    rng = np.random.default_rng(seed)
    z_mkt = rng.standard_normal(n_sims)
    total_draws = np.zeros(n_sims, dtype=float)
    z_80 = 1.28155

    for p in picks:
        q50 = max(float(p["pred_views_q50"]), 1.0)
        lo = max(float(p["pred_views_low80"]), 1.0)
        hi = max(float(p["pred_views_high80"]), q50 + 1.0)
        posts = max(int(p.get("posts", 1)), 1)

        mu = np.log(q50)
        raw_sigma = (np.log(hi) - np.log(lo)) / (2.0 * z_80)
        sigma = float(np.clip(raw_sigma / np.sqrt(1.0 + 0.35 * (posts - 1)), 0.12, 1.45))

        z_i = np.sqrt(rho_market) * z_mkt + np.sqrt(1.0 - rho_market) * rng.standard_normal(n_sims)
        total_draws += np.exp(mu + sigma * z_i)

    p05, p10, p50, p90 = np.percentile(total_draws, [5, 10, 50, 90])
    if target_views is None or target_views <= 0:
        # Clean intuitive default target (~85% of expected Q50, rounded to 100K)
        raw_t = 0.85 * sum(p["pred_views_q50"] for p in picks)
        target_views = max(100_000, int(round(raw_t / 100_000.0) * 100_000))

    hit_prob = float(np.mean(total_draws >= target_views) * 100.0)
    capped = np.clip(total_draws, np.percentile(total_draws, 1), np.percentile(total_draws, 97))
    counts, edges = np.histogram(capped, bins=12)
    hist = [{"from_views": int(round(edges[i])), "to_views": int(round(edges[i + 1])), "count": int(counts[i])} for i in range(len(counts))]

    return {
        "n_sims": n_sims,
        "market_correlation": rho_market,
        "var_95_floor": int(round(p05)),
        "portfolio_p10": int(round(p10)),
        "portfolio_p50": int(round(p50)),
        "portfolio_p90": int(round(p90)),
        "target_views": int(target_views),
        "target_hit_prob_pct": round(hit_prob, 1),
        "histogram": hist,
    }