import os
import sys
import json
import time
import numpy as np
import pandas as pd
import lightgbm as lgb

sys.path.append(os.path.abspath("."))
from backend.optimizer import optimize_campaign, explain_why_not

POSTS_PATH = "data/posts_anonymized.csv"
PROFILES_PATH = "data/creator_agent_profiles.csv"
TEST_PRED_PATH = "data/test_predictions_intel.csv"
ARTIFACT_DIR = "ml/artifacts"
TEST_CUTOFF = pd.Timestamp("2026-10-25T00:00:00Z")


def ewma_val(arr: np.ndarray, alpha: float = 0.35) -> float:
    val = float(arr[0])
    for x in arr[1:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


def build_feature_row(g: pd.DataFrame, prof: pd.Series, sh_flag: int) -> dict:
    vp = g["views"].to_numpy(dtype=float)
    lp = g["likes"].to_numpy(dtype=float)
    cp = g["comments"].to_numpy(dtype=float)
    lv = np.log1p(vp)

    med_5 = float(np.median(vp[-5:]))
    med_10 = float(np.median(vp[-10:]))
    med_20 = float(np.median(vp[-20:]))
    mean_log_10 = float(np.mean(lv[-10:]))
    std_log_10 = float(np.std(lv[-10:]))
    overall_ewma = ewma_val(lv[-15:], alpha=0.35)
    overall_med_log = float(np.median(lv))

    st_g = g[g["is_short"] == sh_flag]
    st_n = len(st_g)
    if st_n >= 1:
        st_v = st_g["views"].to_numpy(dtype=float)
        st_lv = np.log1p(st_v)
        st_ewma = ewma_val(st_lv[-12:], alpha=0.35)
        st_anchor = float((st_n * st_ewma + 2.0 * overall_ewma) / (st_n + 2.0))
        st_std = float(np.std(st_lv[-10:])) if st_n >= 2 else std_log_10
        st_mom = float(np.log1p(np.median(st_v[-5:])) - np.log1p(np.median(st_v)))
        typ_dur = float(np.median(st_g["duration_sec"].to_numpy(dtype=float)))
    else:
        st_anchor, st_std, st_mom = overall_ewma, std_log_10, 0.0
        typ_dur = 45.0 if sh_flag == 1 else float(np.median(g["duration_sec"].to_numpy(dtype=float)))

    dom_fmt = str(g["content_format"].tail(15).mode().iloc[0])
    fmt_g = g[g["content_format"] == dom_fmt]
    fmt_lift = float(np.median(np.log1p(fmt_g["views"].to_numpy(dtype=float))) - overall_med_log) if len(fmt_g) >= 2 else 0.0

    days_prev = max(0.0, (TEST_CUTOFF - g.iloc[-1]["published_dt"]).total_seconds() / 86400.0)
    gaps = g["published_dt"].diff().dt.total_seconds().dropna() / 86400.0
    med_gap = float(np.median(gaps)) if len(gaps) >= 1 else max(days_prev, 1.0)
    age_diff = (TEST_CUTOFF - g["published_dt"]).dt.total_seconds() / 86400.0

    sp_v = g[g["is_sponsored_signal"] == 1]["views"].to_numpy(dtype=float)
    org_v = g[g["is_sponsored_signal"] == 0]["views"].to_numpy(dtype=float)
    sp_org = float(np.clip(np.median(sp_v) / max(np.median(org_v), 1.0), 0.1, 3.0)) if (len(sp_v) >= 2 and len(org_v) >= 2) else 1.0

    return {
        "creator_id": prof["creator_id"],
        "niche": prof["primary_niche"],
        "content_format": dom_fmt,
        "log_duration": float(np.log1p(typ_dur)),
        "is_short": sh_flag,
        "is_sponsored_signal": 1,
        "title_len": float(g["title_len"].tail(15).median()),
        "has_question": int(round(float(g["has_question"].tail(15).mean()))),
        "has_number": int(round(float(g["has_number"].tail(15).mean()))),
        "tag_count": float(g["tag_count"].tail(15).median()),
        "desc_len": float(g["desc_len"].tail(15).median()),
        "has_links": 1,
        "publish_hour": int(round(float(g["published_dt"].dt.hour.tail(15).median()))),
        "publish_dayofweek": int(TEST_CUTOFF.day_of_week),
        "prior_post_count": len(g),
        "same_type_prior_count": st_n,
        "same_type_anchor_log": st_anchor,
        "same_type_std_log": st_std,
        "same_type_momentum": st_mom,
        "same_type_vs_overall_log": st_anchor - float(np.log1p(med_10)),
        "short_share_prior": float(g["is_short"].mean()),
        "dur_vs_same_type_med_log": 0.0,
        "overall_ewma_log": overall_ewma,
        "recent_std_log_views_10": std_log_10,
        "mean_minus_med_log_10": mean_log_10 - float(np.log1p(med_10)),
        "creator_momentum": float(np.log1p(med_5) - np.log1p(med_20)),
        "recent_like_rate_10": float(np.median(lp[-10:] / np.maximum(vp[-10:], 1.0))),
        "recent_comment_rate_10": float(np.median(cp[-10:] / np.maximum(vp[-10:], 1.0))),
        "recent_comm_to_like_10": float(np.median(cp[-10:] / np.maximum(lp[-10:], 1.0))),
        "format_prior_count": len(fmt_g),
        "format_lift_prior": fmt_lift,
        "days_since_prev_post": days_prev,
        "cadence_ratio": float(np.clip(days_prev / max(med_gap, 0.5), 0.05, 10.0)),
        "posts_last_30d": int((age_diff <= 30.0).sum()),
        "sponsored_last_30d": int(((age_diff <= 30.0) & (g["is_sponsored_signal"] == 1)).sum()),
        "sponsored_last_90d": int(((age_diff <= 90.0) & (g["is_sponsored_signal"] == 1)).sum()),
        "sponsored_vs_organic_ratio": sp_org,
    }


def score_creators_at_cutoff() -> pd.DataFrame:
    posts = pd.read_csv(POSTS_PATH)
    profiles = pd.read_csv(PROFILES_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)

    pre = posts[posts["published_dt"] < TEST_CUTOFF].copy()
    assert pre["published_dt"].max() < TEST_CUTOFF

    with open(os.path.join(ARTIFACT_DIR, "intel_meta.json"), "r", encoding="utf-8") as f:
        meta = json.load(f)

    m10 = lgb.Booster(model_file=os.path.join(ARTIFACT_DIR, "lgb_q10.txt"))
    m50 = lgb.Booster(model_file=os.path.join(ARTIFACT_DIR, "lgb_q50.txt"))
    m90 = lgb.Booster(model_file=os.path.join(ARTIFACT_DIR, "lgb_q90.txt"))
    q_hat = float(meta["cqr_q_hat"])

    rows_short, rows_long, shares = [], [], []
    for _, prof in profiles.iterrows():
        cid = prof["creator_id"]
        g = pre[pre["creator_id"] == cid].sort_values(["published_dt", "post_id"]).reset_index(drop=True)
        if len(g) < 3:
            continue
        rows_short.append(build_feature_row(g, prof, 1))
        rows_long.append(build_feature_row(g, prof, 0))
        shares.append(float(g["is_short"].tail(15).mean()))

    def predict_batch(rows_list: list[dict]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        f_df = pd.DataFrame(rows_list)
        X = f_df[meta["feature_cols"]].copy()
        for c in meta["cat_cols"]:
            X[c] = pd.Categorical(X[c].astype(str), categories=meta["cat_maps"][c])
        p10, p50, p90 = m10.predict(X), m50.predict(X), m90.predict(X)
        lo = np.minimum(p10, p50) - q_hat
        hi = np.maximum(p90, p50) + q_hat
        anc = f_df["same_type_anchor_log"].to_numpy(dtype=float)
        return np.clip(anc + lo, 0.0, 22.0), np.clip(anc + p50, 0.0, 22.0), np.clip(anc + hi, 0.0, 22.0)

    s_lo, s_50, s_hi = predict_batch(rows_short)
    l_lo, l_50, l_hi = predict_batch(rows_long)
    w = np.array(shares, dtype=float)

    # Smooth log-space blend weighted by creator's pre-cutoff Shorts share (eliminates 51%/49% cliff)
    b_lo = np.expm1(w * s_lo + (1.0 - w) * l_lo)
    b_50 = np.expm1(w * s_50 + (1.0 - w) * l_50)
    b_hi = np.expm1(w * s_hi + (1.0 - w) * l_hi)

    scored = pd.DataFrame(
        {
            "creator_id": [r["creator_id"] for r in rows_short],
            "content_format": [r["content_format"] for r in rows_short],
            "short_share_recent": np.round(w, 2),
            "is_short": (w >= 0.5).astype(int),
            "pred_views_q50": np.round(b_50, 1),
            "pred_views_low80": np.round(b_lo, 1),
            "pred_views_high80": np.round(b_hi, 1),
            "pred_short_q50": np.round(np.expm1(s_50), 1),
            "pred_long_q50": np.round(np.expm1(l_50), 1),
            "same_type_std_log": [round(r["same_type_std_log"], 3) for r in rows_short],
        }
    )

    engine_df = profiles.merge(scored, on="creator_id", how="inner")
    engine_df.to_csv("data/decision_engine_creators.csv", index=False, encoding="utf-8")
    return engine_df


def run_fair_most_followed(pool_df: pd.DataFrame, budget_inr: int, max_budget_share: float) -> dict:
    cap_inr = max(float(max_budget_share * budget_inr), float(pool_df["simulated_price_inr"].min()))
    rem = budget_inr
    picks = []
    for _, r in pool_df.sort_values("subscriber_count_snapshot", ascending=False).iterrows():
        pr = int(r["simulated_price_inr"])
        if pr > cap_inr or pr > rem:
            continue
        slots = min(2, int(cap_inr // pr), int(rem // pr))
        if slots > 0:
            rem -= slots * pr
            picks.append({"creator_id": r["creator_id"], "posts": int(slots), "cost_inr": slots * pr})
    return {"picks": picks, "creators": len(picks), "spent_inr": budget_inr - rem}


def eval_actual(picks: list[dict], actual_map: dict) -> int:
    return int(round(sum(p["posts"] * actual_map.get(p["creator_id"], 0.0) for p in picks)))


def main():
    engine_df = score_creators_at_cutoff()
    test_preds = pd.read_csv(TEST_PRED_PATH)
    actual_map = test_preds.groupby("creator_id")["actual_views"].median().to_dict()
    bt_pool = engine_df[engine_df["creator_id"].isin(actual_map.keys())].copy().reset_index(drop=True)

    # TEST A1: Strict Apples-to-Apples Diversified Rs 10L Backtest (BOTH plans follow 40% cap)
    t0 = time.perf_counter()
    plan_div = optimize_campaign(bt_pool, budget_inr=1_000_000, target_niche="all", risk_aversion=0.35, max_budget_share=0.40)
    solve_ms = (time.perf_counter() - t0) * 1000.0
    mf_div = run_fair_most_followed(bt_pool, budget_inr=1_000_000, max_budget_share=0.40)

    milp_div_act = eval_actual(plan_div["picks"], actual_map)
    mf_div_act = eval_actual(mf_div["picks"], actual_map)
    mult_div = round(milp_div_act / max(mf_div_act, 1), 2)

    # TEST A2: Strict Apples-to-Apples Unrestricted Backtest (BOTH plans allow mega creators >40%)
    plan_mega = optimize_campaign(bt_pool, budget_inr=1_000_000, target_niche="all", risk_aversion=0.35, max_budget_share=1.00)
    mf_mega = run_fair_most_followed(bt_pool, budget_inr=1_000_000, max_budget_share=1.00)
    milp_mega_act = eval_actual(plan_mega["picks"], actual_map)
    mf_mega_act = eval_actual(mf_mega["picks"], actual_map)
    mult_mega = round(milp_mega_act / max(mf_mega_act, 1), 2)

    # TEST B: 2-Tier Model-Sensitivity Proof (Marginal -20% AND Anchor -75%)
    marg_pick = min(plan_div["picks"], key=lambda p: p["utility_score"] / max(p["total_cost_inr"], 1))
    pert_marg = bt_pool.copy()
    pert_marg.loc[pert_marg["creator_id"] == marg_pick["creator_id"], ["pred_views_q50", "pred_views_low80", "pred_views_high80"]] *= 0.80
    plan_after_marg = optimize_campaign(pert_marg, budget_inr=1_000_000, target_niche="all", risk_aversion=0.35, max_budget_share=0.40)
    marg_cost_after = next((p["total_cost_inr"] for p in plan_after_marg["picks"] if p["creator_id"] == marg_pick["creator_id"]), 0)
    marg_changed = (marg_cost_after != marg_pick["total_cost_inr"]) or ({p["creator_id"] for p in plan_div["picks"]} != {p["creator_id"] for p in plan_after_marg["picks"]})

    top_pick = plan_div["picks"][0]
    pert_top = bt_pool.copy()
    pert_top.loc[pert_top["creator_id"] == top_pick["creator_id"], ["pred_views_q50", "pred_views_low80", "pred_views_high80"]] *= 0.25
    plan_after_top = optimize_campaign(pert_top, budget_inr=1_000_000, target_niche="all", risk_aversion=0.35, max_budget_share=0.40)
    top_cost_after = next((p["total_cost_inr"] for p in plan_after_top["picks"] if p["creator_id"] == top_pick["creator_id"]), 0)
    top_changed = top_cost_after != top_pick["total_cost_inr"]

    # TEST C: Counterfactual "Why not #CXX?" on Skincare Rs 10L Launch
    sun_10L = optimize_campaign(engine_df, budget_inr=1_000_000, target_niche="skincare_beauty", max_budget_share=0.40)
    chosen_sun = {p["creator_id"] for p in sun_10L["picks"]}
    unpicked_sk = engine_df[(engine_df["primary_niche"] == "skincare_beauty") & (~engine_df["creator_id"].isin(chosen_sun))].sort_values("subscriber_count_snapshot", ascending=False)
    ask_cid = str(unpicked_sk.iloc[0]["creator_id"])
    why_not = explain_why_not(engine_df, ask_cid, budget_inr=1_000_000, target_niche="skincare_beauty")

    # TEST D: Live Budget Cut (Skincare Rs 10L -> Rs 6L)
    sun_6L = optimize_campaign(engine_df, budget_inr=600_000, target_niche="skincare_beauty", max_budget_share=0.40)
    dropped_cut = sorted(list(chosen_sun - {p["creator_id"] for p in sun_6L["picks"]}))
    retained_pct = round(sun_6L["expected_views_q50"] / max(sun_10L["expected_views_q50"], 1) * 100.0, 1)

    summary = {
        "solve_time_ms": round(solve_ms, 2),
        "backtest_diversified_40cap": {
            "most_followed_actual_views": mf_div_act,
            "milp_3agent_actual_views": milp_div_act,
            "multiplier": mult_div,
            "milp_creators": plan_div["creators_backed"],
            "milp_spent_inr": plan_div["spent_inr"],
        },
        "backtest_unrestricted_mega": {
            "most_followed_actual_views": mf_mega_act,
            "milp_3agent_actual_views": milp_mega_act,
            "multiplier": mult_mega,
        },
        "sensitivity_proof": {
            "marginal_creator": marg_pick["creator_id"],
            "marginal_minus20pct_changed": bool(marg_changed),
            "anchor_creator": top_pick["creator_id"],
            "anchor_minus75pct_spend_shift": [top_pick["total_cost_inr"], top_cost_after],
            "anchor_changed": bool(top_changed),
            "overall_passed": bool(marg_changed and top_changed),
        },
        "counterfactual_why_not": why_not,
        "budget_cut_10L_to_6L": {
            "budget_cut_pct": -40.0,
            "reach_retained_pct": retained_pct,
            "dropped_creators": dropped_cut,
        },
    }
    with open("data/validation_step6_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("STEP 6 v2 AUDIT — APPLES-TO-APPLES 3-AGENT MILP + DECISION PROOFS")
    print("=" * 74)
    print(f"Scored Pool : {len(engine_df)} creators (< 2026-10-25, smooth Short/Long blend) | Solve: {solve_ms:.1f} ms")
    print("-" * 74)
    print("A1. APPLES-TO-APPLES Rs 10L BACKTEST (Diversified 40% Cap on BOTH Plans)")
    print(f"    Most-Followed Baseline : {mf_div_act:,} views ({mf_div['creators']} creators, Rs {mf_div['spent_inr']:,})")
    print(f"    3-Agent MILP Plan      : {milp_div_act:,} views ({plan_div['creators_backed']} creators, Rs {plan_div['spent_inr']:,})")
    print(f"    Real-World Advantage   : {mult_div:.2f}x MORE real unseen views")
    for p in plan_div["picks"]:
        cap_tag = " [PILOT-CAPPED]" if p["pilot_capped"] else ""
        print(f"      -> {p['creator_id']} ({p['primary_niche']:17s}) | {p['posts']}p | Rs {p['total_cost_inr']:>7,} ({p['budget_share_pct']:>4.1f}%) | tau={p['trust_factor']:.2f} | tr={p['trend_multiplier']:.2f}x{cap_tag}")
    print("-" * 74)
    print("A2. APPLES-TO-APPLES Rs 10L BACKTEST (Unrestricted Mega-Allowed on BOTH)")
    print(f"    Most-Followed Baseline : {mf_mega_act:,} views | 3-Agent MILP: {milp_mega_act:,} views | Advantage: {mult_mega:.2f}x")
    print("-" * 74)
    print("B. MANDATORY MODEL-SENSITIVITY PROOF (2-Tier)")
    print(f"   1) Marginal pick {marg_pick['creator_id']} (-20% pred) -> Rs {marg_pick['total_cost_inr']:,} -> Rs {marg_cost_after:,} | PASSED: {marg_changed}")
    print(f"   2) Anchor pick   {top_pick['creator_id']} (-75% pred) -> Rs {top_pick['total_cost_inr']:,} -> Rs {top_cost_after:,} | PASSED: {top_changed}")
    print("-" * 74)
    print(f"C. LIVE COUNTERFACTUAL ('Why not {ask_cid}?' on Skincare Rs 10L Launch)")
    print(f"   {why_not.get('verdict')}")
    print("-" * 74)
    print("D. LIVE BUDGET-CUT PROOF (Skincare Rs 10,00,000 -> Rs 6,00,000)")
    print(f"   Budget cut -40.0% -> Retained {retained_pct}% of expected reach | Dropped: {dropped_cut}")
    print("=" * 74)


if __name__ == "__main__":
    main()