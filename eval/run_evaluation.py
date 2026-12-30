"""
Independent, leak-checked evaluation suite for Spend It Right.
Writes all outputs strictly inside D:\\spend-it-right\\eval\\.
Does NOT modify backend\\, ml\\, data\\, scripts\\, frontend\\, or web-ui\\.
Imports existing pipeline & optimizer functions directly.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import backend.optimizer as opt
import ml.build_agents_2_and_3 as a23
import ml.run_llm_baseline as llm_b
import ml.run_step6_engine_audit as s6
import ml.train_influencer_intel as ti
import scripts.build_features as bf

EVAL_DIR = ROOT / "eval"
EVAL_DIR.mkdir(parents=True, exist_ok=True)

POSTS_PATH = ROOT / "data" / "posts_anonymized.csv"
CREATORS_PATH = ROOT / "data" / "creators_anonymized.csv"
PRICING_PATH = ROOT / "data" / "creators_pricing_simulated.csv"
LLM_RESP_PATH = ROOT / "data" / "llm_baseline_response.json"
STEP6_SUMMARY_PATH = ROOT / "data" / "validation_step6_summary.json"
STEP4_SUMMARY_PATH = ROOT / "data" / "validation_step4_summary.json"

BUDGETS = [600_000, 1_000_000, 1_500_000]
PRIMARY_CAP = 0.40
SECONDARY_CAP = 1.00
RISK_AVERSION = 0.35
CALIB_DAYS = 50  # Matches production split: 2026-09-05 to 2026-10-25 = 50 days

SEEDS_PM20 = list(range(101, 111))  # 10 fixed seeds
SEEDS_PM30 = list(range(201, 211))  # 10 fixed seeds

# 5 non-overlapping rolling cutoffs strictly BEFORE 2026-10-25
ROLLING_CUTOFFS = [
    ("2026-06-05", "2026-07-03"),
    ("2026-07-03", "2026-07-31"),
    ("2026-07-31", "2026-08-28"),
    ("2026-08-28", "2026-09-25"),
    ("2026-09-25", "2026-10-25"),
]
EXISTING_HOLDOUT = ("2026-10-25", "2026-12-22")  # max post is 2026-12-21T16:04Z


def round_price_inr(val: float) -> int:
    return int(np.clip(round(float(val) / 5_000.0) * 5_000, 15_000, 950_000))


def run_greedy_median_views_per_price(
    pool_df: pd.DataFrame,
    budget_inr: int,
    max_budget_share: float,
    max_posts: int = 2,
) -> dict[str, Any]:
    """Pure non-ML heuristic: pre-cutoff median views per INR, same cap/post/budget rules."""
    df = pool_df.copy()
    df["price"] = df["simulated_price_inr"].astype(float)
    df["score"] = df["pre_cutoff_median_views"].astype(float) / np.maximum(df["price"], 1.0)
    cap_inr = max(float(max_budget_share * budget_inr), float(df["price"].min()))
    rem = int(budget_inr)
    picks = []
    for _, r in df.sort_values(["score", "pre_cutoff_median_views", "creator_id"], ascending=[False, False, True]).iterrows():
        pr = int(r["simulated_price_inr"])
        if pr > cap_inr or pr > rem:
            continue
        slots = min(max_posts, int(cap_inr // pr), int(rem // pr))
        if slots > 0:
            rem -= slots * pr
            picks.append({"creator_id": str(r["creator_id"]), "posts": int(slots), "cost_inr": int(slots * pr)})
    return {"picks": picks, "creators": len(picks), "spent_inr": int(budget_inr - rem)}


def strip_agents_2_3(df: pd.DataFrame) -> pd.DataFrame:
    """Neutralize Agent 2 (Trend Scout) & Agent 3 (Campaign Auditor) cleanly without editing optimizer.py."""
    out = df.copy()
    out["trend_multiplier"] = 1.0
    out["trend_stage"] = "evergreen"
    out["trust_factor"] = 1.0
    out["audit_flags"] = "none"
    out["audit_status"] = "clean"
    return out


def eval_picks_views(picks: list[dict[str, Any]], actual_map: dict[str, float]) -> int:
    return int(round(sum(int(p["posts"]) * float(actual_map.get(str(p["creator_id"]), 0.0)) for p in picks)))


def eval_picks_first_k_actual(picks: list[dict[str, Any]], first_k_map: dict[tuple[str, int], float]) -> int:
    """Alternative realized-post metric: sum of creator's actual first K posts after cutoff (0 if fewer)."""
    return int(round(sum(float(first_k_map.get((str(p["creator_id"]), int(p["posts"])), 0.0)) for p in picks)))


def cqr_interval_stats(actual: np.ndarray, low: np.ndarray, high: np.ndarray, q50: np.ndarray) -> dict[str, Any]:
    actual = np.asarray(actual, dtype=float)
    low = np.asarray(low, dtype=float)
    high = np.asarray(high, dtype=float)
    q50 = np.asarray(q50, dtype=float)
    if len(actual) == 0:
        return {"n": 0, "coverage_pct": None, "median_width_ratio": None, "mean_width_ratio": None, "median_log_width": None, "mean_log_width": None}
    in_band = (actual >= low) & (actual <= high)
    log_w = np.log1p(np.maximum(high, 0.0)) - np.log1p(np.maximum(low, 0.0))
    ratio_w = (np.maximum(high, 0.0) + 1.0) / (np.maximum(low, 0.0) + 1.0)
    m = ti.calc_metrics(actual, q50)
    return {
        "n": int(len(actual)),
        "coverage_pct": round(float(np.mean(in_band) * 100.0), 2),
        "median_width_ratio": round(float(np.median(ratio_w)), 2),
        "mean_width_ratio": round(float(np.mean(ratio_w)), 2),
        "median_log_width": round(float(np.median(log_w)), 4),
        "mean_log_width": round(float(np.mean(log_w)), 4),
        "log_mae": m["log_mae"],
        "mdape_pct": m["mdape_pct"],
        "within_2x_pct": m["within_2x_pct"],
    }


def extract_features_for_cutoff(posts: pd.DataFrame, cutoff_ts: pd.Timestamp, end_ts: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Use imported bf.extract_creator_features (strictly causal prior posts) and slice cleanly."""
    all_rows: list[dict[str, Any]] = []
    for _, grp in posts[posts["published_dt"] < end_ts].groupby("creator_id", sort=True):
        all_rows.extend(bf.extract_creator_features(grp))
    feat_df = ti.prep_df(pd.DataFrame(all_rows))
    dt = pd.to_datetime(feat_df["published_at"], utc=True)
    calib_start = cutoff_ts - pd.Timedelta(days=CALIB_DAYS)
    tr = feat_df[dt < calib_start].sort_values(["published_at", "creator_id"]).reset_index(drop=True)
    ca = feat_df[(dt >= calib_start) & (dt < cutoff_ts)].sort_values(["published_at", "creator_id"]).reset_index(drop=True)
    te = feat_df[(dt >= cutoff_ts) & (dt < end_ts)].sort_values(["published_at", "creator_id"]).reset_index(drop=True)

    # Strict temporal assertions
    assert pd.to_datetime(tr["published_at"], utc=True).max() < calib_start, "Train leaked into calib"
    assert pd.to_datetime(ca["published_at"], utc=True).max() < cutoff_ts, "Calib leaked into test"
    assert pd.to_datetime(te["published_at"], utc=True).min() >= cutoff_ts, "Test started before cutoff"
    assert pd.to_datetime(te["published_at"], utc=True).max() < end_ts, "Test exceeded window end"
    return tr, ca, te


def refit_cutoff_bundle(
    posts: pd.DataFrame,
    creators: pd.DataFrame,
    cutoff_str: str,
    end_str: str,
    is_holdout: bool = False,
) -> dict[str, Any]:
    cutoff_ts = pd.Timestamp(f"{cutoff_str}T00:00:00Z")
    end_ts = pd.Timestamp(f"{end_str}T00:00:00Z")

    pre_posts = posts[posts["published_dt"] < cutoff_ts].copy()
    test_posts = posts[(posts["published_dt"] >= cutoff_ts) & (posts["published_dt"] < end_ts)].copy()
    assert pre_posts["published_dt"].max() < cutoff_ts, "LEAKAGE: post-cutoff row in pre_posts"

    # 1. Refit LightGBM quantile models + CQR strictly on pre-cutoff data
    tr_full, calib, test_feat = extract_features_for_cutoff(posts, cutoff_ts, end_ts)
    cut_idx = int(len(tr_full) * 0.85)
    tr_in = tr_full.iloc[:cut_idx].reset_index(drop=True)
    val_in = tr_full.iloc[cut_idx:].reset_index(drop=True)
    cat_maps = {c: sorted(tr_full[c].astype(str).unique().tolist()) for c in ti.CAT_COLS}

    X_tr, X_val = ti.encode_X(tr_in, cat_maps), ti.encode_X(val_in, cat_maps)
    X_cal, X_te = ti.encode_X(calib, cat_maps), ti.encode_X(test_feat, cat_maps)
    y_tr = tr_in["target_resid_over_anchor"].to_numpy(dtype=float)
    y_val = val_in["target_resid_over_anchor"].to_numpy(dtype=float)
    y_cal = calib["target_resid_over_anchor"].to_numpy(dtype=float)
    y_te = test_feat["target_resid_over_anchor"].to_numpy(dtype=float)

    m10 = ti.train_quantile(X_tr, y_tr, X_val, y_val, 0.10)
    m50 = ti.train_quantile(X_tr, y_tr, X_val, y_val, 0.50)
    m90 = ti.train_quantile(X_tr, y_tr, X_val, y_val, 0.90)

    c10, c50, c90 = m10.predict(X_cal), m50.predict(X_cal), m90.predict(X_cal)
    c_lo, c_hi = np.minimum(c10, c50), np.maximum(c90, c50)
    nonconf = np.maximum(c_lo - y_cal, y_cal - c_hi)
    q_lvl = min(1.0, np.ceil(0.80 * (len(nonconf) + 1)) / len(nonconf))
    q_hat = float(np.quantile(nonconf, q_lvl, method="higher"))

    # Post-level test predictions
    t10, t50, t90 = m10.predict(X_te), m50.predict(X_te), m90.predict(X_te)
    t_lo_raw, t_hi_raw = np.minimum(t10, t50), np.maximum(t90, t50)
    t_lo, t_hi = t_lo_raw - q_hat, t_hi_raw + q_hat
    anc = test_feat["same_type_anchor_log"].to_numpy(dtype=float)
    actual_post = test_feat["actual_views"].to_numpy(dtype=float)
    p50_post = np.expm1(np.clip(anc + t50, 0.0, 22.0))
    plo_post = np.expm1(np.clip(anc + t_lo, 0.0, 22.0))
    phi_post = np.expm1(np.clip(anc + t_hi, 0.0, 22.0))
    bmed_post = test_feat["baseline_recent_med"].to_numpy(dtype=float)
    bmean_post = test_feat["baseline_recent_mean"].to_numpy(dtype=float)

    post_stats = cqr_interval_stats(actual_post, plo_post, phi_post, p50_post)
    post_stats["raw_cov_pct"] = round(float(np.mean((y_te >= t_lo_raw) & (y_te <= t_hi_raw)) * 100.0), 2)
    post_stats["q_hat"] = round(q_hat, 4)
    post_stats["baseline_med"] = ti.calc_metrics(actual_post, bmed_post)
    post_stats["baseline_mean"] = ti.calc_metrics(actual_post, bmean_post)

    # 2. Refit Agents 2 & 3 strictly on pre_posts (restore module globals cleanly)
    orig_a23 = (a23.TEST_CUTOFF, a23.RECENT_START, a23.PRIOR_START)
    try:
        a23.TEST_CUTOFF = cutoff_ts
        a23.RECENT_START = cutoff_ts - pd.Timedelta(days=60)
        a23.PRIOR_START = cutoff_ts - pd.Timedelta(days=180)
        _, trend_df = a23.build_trend_scout(pre_posts)
        auditor_df = a23.build_campaign_auditor(pre_posts)
    finally:
        a23.TEST_CUTOFF, a23.RECENT_START, a23.PRIOR_START = orig_a23

    # Build pricing table using exact bf.simulate_creator_price_inr
    pricing_rows = []
    for _, c in creators.iterrows():
        cid = str(c["creator_id"])
        c_pre = pre_posts[pre_posts["creator_id"] == cid]
        c_te = test_posts[test_posts["creator_id"] == cid]
        pricing_rows.append({
            "creator_id": cid,
            "primary_niche": str(c["primary_niche"]),
            "subscriber_tier": str(c["subscriber_tier"]),
            "subscriber_count_snapshot": int(c["subscriber_count_snapshot"]),
            "pre_cutoff_posts": int(len(c_pre)),
            "pre_cutoff_median_views": round(float(c_pre["views"].median()), 1) if len(c_pre) else 0.0,
            "test_window_posts": int(len(c_te)),
            "simulated_price_inr": bf.simulate_creator_price_inr(int(c["subscriber_count_snapshot"])),
            "price_is_simulated": True,
            "price_label": "Simulated (Monotonic Subscriber-Tier Agency Formula)",
        })
    pricing_df = pd.DataFrame(pricing_rows)
    profiles = (
        pricing_df.merge(trend_df, on="creator_id", how="left")
        .merge(auditor_df, on="creator_id", how="left")
    )

    # 3. Score creators at cutoff using exact imported s6.build_feature_row
    orig_s6_cutoff = s6.TEST_CUTOFF
    try:
        s6.TEST_CUTOFF = cutoff_ts
        rows_short, rows_long, shares = [], [], []
        for _, prof in profiles.iterrows():
            cid = str(prof["creator_id"])
            g = pre_posts[pre_posts["creator_id"] == cid].sort_values(["published_dt", "post_id"]).reset_index(drop=True)
            if len(g) < 3:
                continue
            rows_short.append(s6.build_feature_row(g, prof, 1))
            rows_long.append(s6.build_feature_row(g, prof, 0))
            shares.append(float(g["is_short"].tail(15).mean()))
    finally:
        s6.TEST_CUTOFF = orig_s6_cutoff

    def predict_batch(rows_list: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        f_df = pd.DataFrame(rows_list)
        X = f_df[ti.FEATURE_COLS].copy()
        for c in ti.CAT_COLS:
            X[c] = pd.Categorical(X[c].astype(str), categories=cat_maps[c])
        p10, p50, p90 = m10.predict(X), m50.predict(X), m90.predict(X)
        lo = np.minimum(p10, p50) - q_hat
        hi = np.maximum(p90, p50) + q_hat
        anc_b = f_df["same_type_anchor_log"].to_numpy(dtype=float)
        return np.clip(anc_b + lo, 0.0, 22.0), np.clip(anc_b + p50, 0.0, 22.0), np.clip(anc_b + hi, 0.0, 22.0)

    s_lo, s_50, s_hi = predict_batch(rows_short)
    l_lo, l_50, l_hi = predict_batch(rows_long)
    w = np.array(shares, dtype=float)
    b_lo = np.expm1(w * s_lo + (1.0 - w) * l_lo)
    b_50 = np.expm1(w * s_50 + (1.0 - w) * l_50)
    b_hi = np.expm1(w * s_hi + (1.0 - w) * l_hi)

    scored = pd.DataFrame({
        "creator_id": [r["creator_id"] for r in rows_short],
        "short_share_recent": np.round(w, 2),
        "pred_views_q50": np.round(b_50, 1),
        "pred_views_low80": np.round(b_lo, 1),
        "pred_views_high80": np.round(b_hi, 1),
    })
    engine_df = profiles.merge(scored, on="creator_id", how="inner")

    # Ground truth maps on test window
    actual_map = test_posts.groupby("creator_id")["views"].median().to_dict()
    first_k_map: dict[tuple[str, int], float] = {}
    for cid, g in test_posts.sort_values(["published_dt", "post_id"]).groupby("creator_id"):
        vals = g["views"].to_numpy(dtype=float)
        first_k_map[(str(cid), 1)] = float(vals[0]) if len(vals) >= 1 else 0.0
        first_k_map[(str(cid), 2)] = float(vals[:2].sum()) if len(vals) >= 1 else 0.0

    # Oracle active-in-window pool (matches repo convention in step6 / llm_baseline)
    active_pool = engine_df[engine_df["creator_id"].isin(actual_map.keys())].copy().reset_index(drop=True)
    # Creator-level CQR evaluation on active creators
    act_vals = active_pool["creator_id"].map(actual_map).to_numpy(dtype=float)
    creator_stats = cqr_interval_stats(
        act_vals,
        active_pool["pred_views_low80"].to_numpy(dtype=float),
        active_pool["pred_views_high80"].to_numpy(dtype=float),
        active_pool["pred_views_q50"].to_numpy(dtype=float),
    )

    return {
        "cutoff": cutoff_str,
        "end": end_str,
        "is_holdout": is_holdout,
        "counts": {
            "train_rows": int(len(tr_full)),
            "calib_rows": int(len(calib)),
            "test_post_rows": int(len(test_feat)),
            "eligible_creators": int(len(engine_df)),
            "active_test_creators": int(len(active_pool)),
            "silent_creators": int(len(engine_df) - len(active_pool)),
        },
        "engine_df": engine_df,
        "active_pool": active_pool,
        "actual_map": actual_map,
        "first_k_map": first_k_map,
        "post_cqr_stats": post_stats,
        "creator_cqr_stats": creator_stats,
        "post_arrays": {
            "actual": actual_post,
            "low": plo_post,
            "high": phi_post,
            "q50": p50_post,
            "base_med": bmed_post,
            "base_mean": bmean_post,
        },
        "creator_arrays": {
            "actual": act_vals,
            "low": active_pool["pred_views_low80"].to_numpy(dtype=float),
            "high": active_pool["pred_views_high80"].to_numpy(dtype=float),
            "q50": active_pool["pred_views_q50"].to_numpy(dtype=float),
        },
    }


def run_all_strategies(
    pool_df: pd.DataFrame,
    actual_map: dict[str, float],
    first_k_map: dict[tuple[str, int], float],
    budget_inr: int,
    max_budget_share: float,
    raw_llm_resp: dict[str, Any] | None = None,
    raw_llm_reason: str = "NOT RUN",
) -> dict[str, Any]:
    mf = s6.run_fair_most_followed(pool_df, budget_inr=budget_inr, max_budget_share=max_budget_share)
    gr = run_greedy_median_views_per_price(pool_df, budget_inr=budget_inr, max_budget_share=max_budget_share)
    no23_pool = strip_agents_2_3(pool_df)
    no23 = opt.optimize_campaign(
        no23_pool, budget_inr=budget_inr, target_niche="all",
        risk_aversion=RISK_AVERSION, max_budget_share=max_budget_share,
    )
    full = opt.optimize_campaign(
        pool_df, budget_inr=budget_inr, target_niche="all",
        risk_aversion=RISK_AVERSION, max_budget_share=max_budget_share,
    )

    out: dict[str, Any] = {
        "most_followed": {
            "status": "OK",
            "actual_views": eval_picks_views(mf["picks"], actual_map),
            "first_k_views": eval_picks_first_k_actual(mf["picks"], first_k_map),
            "creators": mf["creators"],
            "posts": sum(p["posts"] for p in mf["picks"]),
            "spent_inr": mf["spent_inr"],
            "picks": [f"{p['creator_id']}:{p['posts']}" for p in mf["picks"]],
        },
        "greedy_med_vpp": {
            "status": "OK",
            "actual_views": eval_picks_views(gr["picks"], actual_map),
            "first_k_views": eval_picks_first_k_actual(gr["picks"], first_k_map),
            "creators": gr["creators"],
            "posts": sum(p["posts"] for p in gr["picks"]),
            "spent_inr": gr["spent_inr"],
            "picks": [f"{p['creator_id']}:{p['posts']}" for p in gr["picks"]],
        },
        "ml_milp_no_agents23": {
            "status": "OK" if no23.get("success") else "ERROR",
            "actual_views": eval_picks_views(no23.get("picks", []), actual_map),
            "first_k_views": eval_picks_first_k_actual(no23.get("picks", []), first_k_map),
            "creators": int(no23.get("creators_backed", 0)),
            "posts": int(no23.get("total_posts", 0)),
            "spent_inr": int(no23.get("spent_inr", 0)),
            "picks": [f"{p['creator_id']}:{p['posts']}" for p in no23.get("picks", [])],
        },
        "full_system": {
            "status": "OK" if full.get("success") else "ERROR",
            "actual_views": eval_picks_views(full.get("picks", []), actual_map),
            "first_k_views": eval_picks_first_k_actual(full.get("picks", []), first_k_map),
            "creators": int(full.get("creators_backed", 0)),
            "posts": int(full.get("total_posts", 0)),
            "spent_inr": int(full.get("spent_inr", 0)),
            "picks": [f"{p['creator_id']}:{p['posts']}" for p in full.get("picks", [])],
        },
    }

    if raw_llm_resp is not None:
        pool_map = {str(r["creator_id"]): r for _, r in pool_df.iterrows()}
        # Use imported llm_b.eval_picks (configured for 10L / 40% cap)
        llm_ev = llm_b.eval_picks(raw_llm_resp.get("picks", []), pool_map, actual_map)
        out["raw_llm"] = {
            "status": "OK",
            "model_name": raw_llm_resp.get("model_name", "claude"),
            "actual_views": int(llm_ev["actual_unseen_views"]),
            "first_k_views": eval_picks_first_k_actual(llm_ev["clean_picks"], first_k_map),
            "creators": int(llm_ev["valid_creators"]),
            "posts": int(llm_ev["valid_posts"]),
            "spent_inr": int(llm_ev["valid_spent_inr"]),
            "violations": llm_ev["violations"],
            "picks": [f"{p['creator_id']}:{p['posts']}" for p in llm_ev["clean_picks"]],
        }
    else:
        out["raw_llm"] = {"status": "NOT RUN", "reason": raw_llm_reason}

    return out


def summarize_pairwise(records: list[dict[str, Any]], strat_a: str, strat_b: str, metric: str = "actual_views") -> dict[str, Any]:
    lifts: list[float] = []
    pcts: list[float] = []
    cases: list[tuple[float, str]] = []
    wins = ties = losses = 0
    for rec in records:
        sa = rec["strategies"].get(strat_a, {})
        sb = rec["strategies"].get(strat_b, {})
        if sa.get("status") != "OK" or sb.get("status") != "OK":
            continue
        va = float(sa[metric])
        vb = float(sb[metric])
        if vb <= 0 and va <= 0:
            ratio = 1.0
        elif vb <= 0:
            ratio = float("inf")
        else:
            ratio = va / vb
        lifts.append(ratio)
        if np.isfinite(ratio):
            pcts.append((ratio - 1.0) * 100.0)
        tag = f"{rec['cutoff']}|B={rec['budget_inr']//100000}L|cap={int(rec['cap']*100)}%|{rec.get('scenario','base')}"
        if rec.get("seed") is not None:
            tag += f"|s={rec['seed']}"
        cases.append((ratio, tag))
        if va > vb:
            wins += 1
        elif va < vb:
            losses += 1
        else:
            ties += 1
    if not lifts:
        return {"n": 0, "status": "NOT RUN"}
    finite_lifts = [x for x in lifts if np.isfinite(x)]
    cases_sorted = sorted(cases, key=lambda x: x[0])
    return {
        "n": len(lifts),
        "wins": wins,
        "ties": ties,
        "losses": losses,
        "median_lift_x": round(float(np.median(finite_lifts)), 3),
        "median_lift_pct": round(float(np.median(pcts)), 2),
        "mean_lift_x": round(float(np.mean(finite_lifts)), 3),
        "worst_case_x": round(float(cases_sorted[0][0]), 3),
        "worst_case_scenario": cases_sorted[0][1],
        "best_case_x": round(float(cases_sorted[-1][0]), 3),
        "best_case_scenario": cases_sorted[-1][1],
    }


def apply_price_scenario(df: pd.DataFrame, scenario: str, seed: int | None = None) -> pd.DataFrame:
    out = df.copy()
    base_p = out["simulated_price_inr"].to_numpy(dtype=float)
    subs = out["subscriber_count_snapshot"].to_numpy(dtype=float)
    if scenario == "base":
        return out
    if scenario == "noise_pm20":
        rng = np.random.default_rng(seed)
        mult = rng.uniform(0.80, 1.20, size=len(out))
    elif scenario == "noise_pm30":
        rng = np.random.default_rng(seed)
        mult = rng.uniform(0.70, 1.30, size=len(out))
    elif scenario == "size_bias_mega_tax":
        # Larger creators priced up to +60% higher, smaller down to -30%
        med_s = max(float(np.median(subs)), 1.0)
        mult = np.clip((subs / med_s) ** 0.20, 0.70, 1.60)
    elif scenario == "size_bias_small_premium":
        # Smaller creators priced steeper (minimum agency/production fee effect)
        med_s = max(float(np.median(subs)), 1.0)
        mult = np.clip((subs / med_s) ** -0.20, 0.65, 1.60)
    else:
        raise ValueError(f"Unknown scenario: {scenario}")
    out["simulated_price_inr"] = [round_price_inr(p * m) for p, m in zip(base_p, mult)]
    return out


def main() -> None:
    t_start = time.perf_counter()
    posts = pd.read_csv(POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    creators = pd.read_csv(CREATORS_PATH)

    raw_llm_resp = json.load(open(LLM_RESP_PATH, encoding="utf-8")) if LLM_RESP_PATH.exists() else None
    step6_ref = json.load(open(STEP6_SUMMARY_PATH, encoding="utf-8")) if STEP6_SUMMARY_PATH.exists() else None

    print("1/4 Running leak-checked rolling refits (5 cutoffs) + separate holdout (2026-10-25)...")
    bundles: list[dict[str, Any]] = []
    for c_start, c_end in ROLLING_CUTOFFS:
        b = refit_cutoff_bundle(posts, creators, c_start, c_end, is_holdout=False)
        bundles.append(b)
        print(
            f"  [Rolling] {c_start}..{c_end} | tr={b['counts']['train_rows']} ca={b['counts']['calib_rows']} "
            f"te={b['counts']['test_post_rows']} ({b['counts']['active_test_creators']}/{b['counts']['eligible_creators']} creators) | "
            f"post CQR={b['post_cqr_stats']['coverage_pct']:.2f}% (w={b['post_cqr_stats']['median_width_ratio']}x) | "
            f"creator CQR={b['creator_cqr_stats']['coverage_pct']:.2f}%"
        )

    holdout = refit_cutoff_bundle(posts, creators, EXISTING_HOLDOUT[0], EXISTING_HOLDOUT[1], is_holdout=True)
    print(
        f"  [Holdout] {EXISTING_HOLDOUT[0]}..{EXISTING_HOLDOUT[1]} | tr={holdout['counts']['train_rows']} ca={holdout['counts']['calib_rows']} "
        f"te={holdout['counts']['test_post_rows']} ({holdout['counts']['active_test_creators']}/{holdout['counts']['eligible_creators']} creators) | "
        f"post CQR={holdout['post_cqr_stats']['coverage_pct']:.2f}% (w={holdout['post_cqr_stats']['median_width_ratio']}x) | "
        f"creator CQR={holdout['creator_cqr_stats']['coverage_pct']:.2f}%"
    )

    # Pooled CQR stats across all rolling predictions AND across all evaluated predictions
    all_roll_post = {k: np.concatenate([b["post_arrays"][k] for b in bundles]) for k in ("actual", "low", "high", "q50", "base_med", "base_mean")}
    all_eval_post = {k: np.concatenate([all_roll_post[k], holdout["post_arrays"][k]]) for k in all_roll_post}
    all_roll_cr = {k: np.concatenate([b["creator_arrays"][k] for b in bundles]) for k in ("actual", "low", "high", "q50")}
    all_eval_cr = {k: np.concatenate([all_roll_cr[k], holdout["creator_arrays"][k]]) for k in all_roll_cr}

    cqr_summary = {
        "rolling_post_level": {
            **cqr_interval_stats(all_roll_post["actual"], all_roll_post["low"], all_roll_post["high"], all_roll_post["q50"]),
            "baseline_med": ti.calc_metrics(all_roll_post["actual"], all_roll_post["base_med"]),
            "baseline_mean": ti.calc_metrics(all_roll_post["actual"], all_roll_post["base_mean"]),
        },
        "holdout_post_level": holdout["post_cqr_stats"],
        "all_evaluated_post_level": {
            **cqr_interval_stats(all_eval_post["actual"], all_eval_post["low"], all_eval_post["high"], all_eval_post["q50"]),
            "baseline_med": ti.calc_metrics(all_eval_post["actual"], all_eval_post["base_med"]),
            "baseline_mean": ti.calc_metrics(all_eval_post["actual"], all_eval_post["base_mean"]),
        },
        "rolling_creator_level": cqr_interval_stats(all_roll_cr["actual"], all_roll_cr["low"], all_roll_cr["high"], all_roll_cr["q50"]),
        "holdout_creator_level": holdout["creator_cqr_stats"],
        "all_evaluated_creator_level": cqr_interval_stats(all_eval_cr["actual"], all_eval_cr["low"], all_eval_cr["high"], all_eval_cr["q50"]),
    }

    print("\n2/4 Running base strategy comparisons (6L, 10L, 15L; cap=40% primary + cap=100% sensitivity)...")
    llm_not_run_reason = "NOT RUN: no LLM API key in .env (only YOUTUBE_API_KEY) and no saved LLM JSON response for this cutoff/budget/cap/price scenario."

    # Save base primary (strict pre-cutoff pool) + oracle active_in_window diagnostic + unrestricted
    primary_records: list[dict[str, Any]] = []
    oracle_active_records: list[dict[str, Any]] = []
    unrestricted_records: list[dict[str, Any]] = []

    for b in bundles + [holdout]:
        for budget in BUDGETS:
            is_saved_llm_case = bool(b["is_holdout"] and budget == 1_000_000 and raw_llm_resp is not None)
            # PRIMARY: Strict pre-cutoff pool (NO oracle removal of silent creators; 0 views if silent)
            st_strict = run_all_strategies(
                b["engine_df"], b["actual_map"], b["first_k_map"], budget, PRIMARY_CAP,
                raw_llm_resp=raw_llm_resp if is_saved_llm_case else None,
                raw_llm_reason=llm_not_run_reason,
            )
            if is_saved_llm_case and st_strict["raw_llm"]["status"] == "OK":
                st_strict["raw_llm"]["caveat"] = (
                    "Future-knowledge caveat: saved claude prompt (data/llm_baseline_prompt.txt) "
                    "was restricted to the 51 active holdout creators (omitting silent C17, C21, C31, C33)."
                )
            primary_records.append({
                "cutoff": b["cutoff"], "end": b["end"], "is_holdout": b["is_holdout"],
                "budget_inr": budget, "cap": PRIMARY_CAP, "pool_mode": "strict_pre_cutoff",
                "scenario": "base", "seed": None, "strategies": st_strict,
            })

            # SECONDARY DIAGNOSTIC: Oracle active-in-window pool (previous leaky repo convention)
            st_oracle = run_all_strategies(
                b["active_pool"], b["actual_map"], b["first_k_map"], budget, PRIMARY_CAP,
                raw_llm_resp=raw_llm_resp if is_saved_llm_case else None,
                raw_llm_reason=llm_not_run_reason,
            )
            oracle_active_records.append({
                "cutoff": b["cutoff"], "end": b["end"], "is_holdout": b["is_holdout"],
                "budget_inr": budget, "cap": PRIMARY_CAP, "pool_mode": "active_in_window_oracle",
                "scenario": "base", "seed": None, "strategies": st_oracle,
            })

            # SECONDARY SENSITIVITY: cap = 100% on strict pre-cutoff pool
            st_100 = run_all_strategies(
                b["engine_df"], b["actual_map"], b["first_k_map"], budget, SECONDARY_CAP,
                raw_llm_resp=None, raw_llm_reason="NOT RUN: saved LLM prompt enforced 40% creator cap.",
            )
            unrestricted_records.append({
                "cutoff": b["cutoff"], "end": b["end"], "is_holdout": b["is_holdout"],
                "budget_inr": budget, "cap": SECONDARY_CAP, "pool_mode": "strict_pre_cutoff",
                "scenario": "base", "seed": None, "strategies": st_100,
            })

    # Verify backend/app.py pool-filter leakage fix directly (no server needed)
    import asyncio
    import backend.app as bapp

    class _FakeReq:
        def __init__(self, payload: dict[str, Any]):
            self._payload = payload
        async def json(self) -> dict[str, Any]:
            return self._payload

    boot_check = bapp.api_bootstrap()
    has_twp = any("test_window_posts" in c for c in boot_check["creators"])
    min_pre_posts = min(int(c["pre_cutoff_posts"]) for c in boot_check["creators"])
    hold_10L_strict = next(r for r in primary_records if r["is_holdout"] and r["budget_inr"] == 1_000_000)
    hold_10L_oracle = next(r for r in oracle_active_records if r["is_holdout"] and r["budget_inr"] == 1_000_000)
    holdout_full_plan = opt.optimize_campaign(
        holdout["engine_df"], budget_inr=1_000_000, target_niche="all",
        risk_aversion=RISK_AVERSION, max_budget_share=PRIMARY_CAP,
    )
    rev_check = asyncio.run(
        bapp.api_reveal_future(_FakeReq({
            "picks": holdout_full_plan["picks"],
            "budget_inr": 1_000_000,
            "max_budget_share": PRIMARY_CAP,
        }))
    )
    backend_fix_check = {
        "bootstrap_total_creators": boot_check["total_creators"],
        "bootstrap_exposes_test_window_posts": bool(has_twp),
        "bootstrap_min_pre_cutoff_posts": min_pre_posts,
        "reveal_future_mf_actual_views": int(rev_check["same_budget_most_followed_actual"]),
        "strict_precutoff_mf_actual_views": int(hold_10L_strict["strategies"]["most_followed"]["actual_views"]),
        "oracle_active_mf_actual_views_old": int(hold_10L_oracle["strategies"]["most_followed"]["actual_views"]),
        "reveal_future_matches_strict_pool": bool(
            int(rev_check["same_budget_most_followed_actual"])
            == int(hold_10L_strict["strategies"]["most_followed"]["actual_views"])
        ),
        "reality_boundary_count": len(boot_check["reality_boundary"]),
    }
    print("  Backend pool-filter fix verification:", backend_fix_check)

    # Sanity reconciliation against saved validation_step6_summary.json
    recon = {
        "saved_step6_milp_views": step6_ref["backtest_diversified_40cap"]["milp_3agent_actual_views"] if step6_ref else None,
        "recomputed_holdout_strict_milp_views": hold_10L_strict["strategies"]["full_system"]["actual_views"],
        "recomputed_holdout_oracle_milp_views": hold_10L_oracle["strategies"]["full_system"]["actual_views"],
        "saved_step6_mf_views": step6_ref["backtest_diversified_40cap"]["most_followed_actual_views"] if step6_ref else None,
        "recomputed_holdout_strict_mf_views": hold_10L_strict["strategies"]["most_followed"]["actual_views"],
        "recomputed_holdout_oracle_mf_views": hold_10L_oracle["strategies"]["most_followed"]["actual_views"],
        "raw_llm_views": hold_10L_strict["strategies"]["raw_llm"].get("actual_views"),
    }
    print("  Holdout 10L reconciliation:", recon)

    print("\n3/4 Running price stress tests on STRICT pre-cutoff pool (+/-20% x10 seeds, +/-30% x10 seeds, 2 size-bias scenarios)...")
    stress_records: list[dict[str, Any]] = []
    scenario_specs: list[tuple[str, list[int | None]]] = [
        ("noise_pm20", SEEDS_PM20),
        ("noise_pm30", SEEDS_PM30),
        ("size_bias_mega_tax", [None]),
        ("size_bias_small_premium", [None]),
    ]
    for b in bundles + [holdout]:
        for budget in BUDGETS:
            for scenario, seeds in scenario_specs:
                for seed in seeds:
                    pert_pool = apply_price_scenario(b["engine_df"], scenario, seed)
                    st = run_all_strategies(
                        pert_pool, b["actual_map"], b["first_k_map"], budget, PRIMARY_CAP,
                        raw_llm_resp=None, raw_llm_reason=llm_not_run_reason,
                    )
                    stress_records.append({
                        "cutoff": b["cutoff"], "end": b["end"], "is_holdout": b["is_holdout"],
                        "budget_inr": budget, "cap": PRIMARY_CAP, "pool_mode": "strict_pre_cutoff",
                        "scenario": scenario, "seed": seed, "strategies": st,
                    })

    print(f"  Completed {len(stress_records)} price-stress runs.")

    print("\n4/4 Aggregating summary statistics and saving outputs to eval\\...")
    rolling_primary = [r for r in primary_records if not r["is_holdout"]]
    holdout_primary = [r for r in primary_records if r["is_holdout"]]
    rolling_oracle = [r for r in oracle_active_records if not r["is_holdout"]]
    holdout_oracle = [r for r in oracle_active_records if r["is_holdout"]]
    rolling_unrest = [r for r in unrestricted_records if not r["is_holdout"]]
    holdout_unrest = [r for r in unrestricted_records if r["is_holdout"]]

    def build_pair_table(recs: list[dict[str, Any]], metric: str = "actual_views") -> dict[str, Any]:
        return {
            "full_vs_most_followed": summarize_pairwise(recs, "full_system", "most_followed", metric),
            "full_vs_greedy_med_vpp": summarize_pairwise(recs, "full_system", "greedy_med_vpp", metric),
            "full_vs_ml_milp_no_agents23": summarize_pairwise(recs, "full_system", "ml_milp_no_agents23", metric),
            "full_vs_raw_llm": summarize_pairwise(recs, "full_system", "raw_llm", metric),
            "ml_milp_no_agents23_vs_greedy": summarize_pairwise(recs, "ml_milp_no_agents23", "greedy_med_vpp", metric),
            "greedy_vs_most_followed": summarize_pairwise(recs, "greedy_med_vpp", "most_followed", metric),
        }

    stress_summaries: dict[str, Any] = {}
    for scenario, _ in scenario_specs:
        s_all = [r for r in stress_records if r["scenario"] == scenario]
        s_roll = [r for r in s_all if not r["is_holdout"]]
        s_hold = [r for r in s_all if r["is_holdout"]]
        stress_summaries[scenario] = {
            "rolling": build_pair_table(s_roll),
            "holdout": build_pair_table(s_hold),
            "all": build_pair_table(s_all),
        }

    # Save flat CSV of base primary + strict + unrestricted runs
    def flatten_records(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = []
        for r in recs:
            row = {
                "cutoff": r["cutoff"], "end": r["end"], "is_holdout": r["is_holdout"],
                "budget_inr": r["budget_inr"], "cap": r["cap"], "pool_mode": r["pool_mode"],
                "scenario": r["scenario"], "seed": r["seed"],
            }
            for sname in ("most_followed", "greedy_med_vpp", "raw_llm", "ml_milp_no_agents23", "full_system"):
                s = r["strategies"][sname]
                row[f"{sname}_status"] = s["status"]
                if s["status"] == "OK":
                    row[f"{sname}_actual_views"] = s["actual_views"]
                    row[f"{sname}_first_k_views"] = s["first_k_views"]
                    row[f"{sname}_creators"] = s["creators"]
                    row[f"{sname}_spent_inr"] = s["spent_inr"]
                    row[f"{sname}_picks"] = "|".join(s["picks"])
            rows.append(row)
        return rows

    pd.DataFrame(flatten_records(primary_records + oracle_active_records + unrestricted_records)).to_csv(
        EVAL_DIR / "base_comparison_runs.csv", index=False, encoding="utf-8"
    )
    pd.DataFrame(flatten_records(stress_records)).to_csv(
        EVAL_DIR / "price_stress_runs.csv", index=False, encoding="utf-8"
    )

    # Save per-cutoff CQR CSV
    cqr_rows = []
    for b in bundles + [holdout]:
        cqr_rows.append({
            "cutoff": b["cutoff"], "end": b["end"], "is_holdout": b["is_holdout"],
            **b["counts"],
            **{f"post_{k}": v for k, v in b["post_cqr_stats"].items() if not isinstance(v, dict)},
            "post_bmed_log_mae": b["post_cqr_stats"]["baseline_med"]["log_mae"],
            "post_bmed_mdape_pct": b["post_cqr_stats"]["baseline_med"]["mdape_pct"],
            "post_bmean_log_mae": b["post_cqr_stats"]["baseline_mean"]["log_mae"],
            "post_bmean_mdape_pct": b["post_cqr_stats"]["baseline_mean"]["mdape_pct"],
            **{f"creator_{k}": v for k, v in b["creator_cqr_stats"].items()},
        })
    pd.DataFrame(cqr_rows).to_csv(EVAL_DIR / "cqr_per_cutoff.csv", index=False, encoding="utf-8")

    # Full JSON artifact
    results = {
        "runtime_seconds": round(time.perf_counter() - t_start, 2),
        "config": {
            "budgets_inr": BUDGETS,
            "primary_cap": PRIMARY_CAP,
            "secondary_cap": SECONDARY_CAP,
            "risk_aversion": RISK_AVERSION,
            "calib_days": CALIB_DAYS,
            "rolling_cutoffs": ROLLING_CUTOFFS,
            "existing_holdout": EXISTING_HOLDOUT,
            "seeds_pm20": SEEDS_PM20,
            "seeds_pm30": SEEDS_PM30,
            "raw_llm_available": "2026-10-25 | 10L | cap=40% ONLY (data/llm_baseline_response.json; future-knowledge caveat: saved prompt excluded 4 silent creators C17, C21, C31, C33)",
            "primary_pool_mode": "strict_pre_cutoff (pre_cutoff_posts >= 3; silent future creators score 0 views)",
        },
        "backend_pool_filter_fix_check": backend_fix_check,
        "reconciliation_vs_saved_step6": recon,
        "cqr_summary": cqr_summary,
        "per_cutoff_cqr": cqr_rows,
        "pairwise_primary_strict_precutoff_40cap": {
            "rolling": build_pair_table(rolling_primary, "actual_views"),
            "holdout": build_pair_table(holdout_primary, "actual_views"),
            "all": build_pair_table(primary_records, "actual_views"),
        },
        "pairwise_primary_first_k_actual_posts": {
            "rolling": build_pair_table(rolling_primary, "first_k_views"),
            "holdout": build_pair_table(holdout_primary, "first_k_views"),
            "all": build_pair_table(primary_records, "first_k_views"),
        },
        "pairwise_oracle_active_pool_diagnostic_40cap": {
            "rolling": build_pair_table(rolling_oracle, "actual_views"),
            "holdout": build_pair_table(holdout_oracle, "actual_views"),
            "all": build_pair_table(oracle_active_records, "actual_views"),
        },
        "pairwise_unrestricted_100cap_strict_precutoff": {
            "rolling": build_pair_table(rolling_unrest, "actual_views"),
            "holdout": build_pair_table(holdout_unrest, "actual_views"),
            "all": build_pair_table(unrestricted_records, "actual_views"),
        },
        "price_stress_summaries": stress_summaries,
        "not_run_items": [
            {
                "test": "Raw LLM on rolling cutoffs (2026-06-05 .. 2026-09-25)",
                "reason": "No LLM API key in .env (only YOUTUBE_API_KEY) and no saved LLM JSON response for those cutoffs.",
            },
            {
                "test": "Raw LLM on 6L and 15L budgets, cap=100%, strict pre-cutoff pool, and price stress scenarios",
                "reason": "Saved data/llm_baseline_response.json (model: claude) was prompted strictly for 2026-10-25, Rs 10L, 40% cap, active_in_window pool, and baseline simulated prices.",
            },
            {
                "test": "True historical agency fee / invoice backtest",
                "reason": "No real invoice/quote data exists in data/; only monotonic subscriber-tier formula prices exist.",
            },
            {
                "test": "Point-in-time historical subscriber counts & day-7/day-30 post views",
                "reason": "YouTube Data API snapshot was collected once on 2026-12-28 (post-holdout cumulative stats).",
            },
        ],
    }

    with open(EVAL_DIR / "evaluation_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"\nDONE in {results['runtime_seconds']}s -> eval/evaluation_results.json, eval/base_comparison_runs.csv, eval/price_stress_runs.csv, eval/cqr_per_cutoff.csv")


if __name__ == "__main__":
    main()
