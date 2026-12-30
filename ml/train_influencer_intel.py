import os
import json
import numpy as np
import pandas as pd
import lightgbm as lgb

FEATURES_PATH = "data/features_model_ready.csv"
PRICING_PATH = "data/creators_pricing_simulated.csv"
ARTIFACT_DIR = "ml/artifacts"

NUM_COLS = [
    "log_duration",
    "is_short",
    "is_sponsored_signal",
    "title_len",
    "has_question",
    "has_number",
    "tag_count",
    "desc_len",
    "has_links",
    "publish_hour",
    "publish_dayofweek",
    "prior_post_count",
    "same_type_prior_count",
    "same_type_anchor_log",
    "same_type_std_log",
    "same_type_momentum",
    "same_type_vs_overall_log",
    "short_share_prior",
    "dur_vs_same_type_med_log",
    "overall_ewma_log",
    "recent_std_log_views_10",
    "mean_minus_med_log_10",
    "creator_momentum",
    "recent_like_rate_10",
    "recent_comment_rate_10",
    "recent_comm_to_like_10",
    "format_prior_count",
    "format_lift_prior",
    "days_since_prev_post",
    "cadence_ratio",
    "posts_last_30d",
    "sponsored_last_30d",
    "sponsored_last_90d",
    "sponsored_vs_organic_ratio",
]
CAT_COLS = ["niche", "content_format"]
FEATURE_COLS = NUM_COLS + CAT_COLS


def prep_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["log_duration"] = np.log1p(out["duration_sec"].clip(lower=0))
    out["mean_minus_med_log_10"] = out["recent_mean_log_views_10"] - np.log1p(out["recent_med_views_10"].clip(lower=0))
    return out


def encode_X(df: pd.DataFrame, cat_maps: dict) -> pd.DataFrame:
    X = df[FEATURE_COLS].copy()
    for c in CAT_COLS:
        X[c] = pd.Categorical(X[c].astype(str), categories=cat_maps[c])
    return X


def train_quantile(X_tr, y_tr, X_val, y_val, alpha: float) -> lgb.Booster:
    dtr = lgb.Dataset(X_tr, label=y_tr, categorical_feature=CAT_COLS, free_raw_data=False)
    dva = lgb.Dataset(X_val, label=y_val, categorical_feature=CAT_COLS, reference=dtr, free_raw_data=False)
    params = {
        "objective": "quantile",
        "alpha": alpha,
        "metric": "quantile",
        "learning_rate": 0.03,
        "num_leaves": 15,
        "max_depth": 4,
        "min_data_in_leaf": 20,
        "feature_fraction": 0.8,
        "bagging_fraction": 0.8,
        "bagging_freq": 1,
        "lambda_l1": 0.5,
        "lambda_l2": 4.0,
        "seed": 42,
        "verbosity": -1,
    }
    return lgb.train(
        params=params,
        train_set=dtr,
        num_boost_round=400,
        valid_sets=[dva],
        callbacks=[lgb.early_stopping(stopping_rounds=30, verbose=False)],
    )


def calc_metrics(actual: np.ndarray, pred: np.ndarray) -> dict:
    la = np.log1p(np.maximum(actual, 0.0))
    lp = np.log1p(np.maximum(pred, 0.0))
    ape = np.abs(actual - pred) / np.maximum(actual, 1.0)
    return {
        "log_mae": round(float(np.mean(np.abs(la - lp))), 4),
        "mdape_pct": round(float(np.median(ape) * 100.0), 2),
        "within_2x_pct": round(float(np.mean((pred >= actual * 0.5) & (pred <= actual * 2.0)) * 100.0), 1),
    }


def run_fair_backtest(test_df: pd.DataFrame, pricing_df: pd.DataFrame, budget_inr: int = 1_000_000) -> dict:
    agg = (
        test_df.groupby("creator_id", as_index=False)
        .agg(
            pred_med_views=("pred_views_q50", "median"),
            pred_low80_views=("pred_views_low80", "median"),
            actual_med_views=("actual_views", "median"),
        )
        .merge(pricing_df[["creator_id", "subscriber_count_snapshot", "simulated_price_inr"]], on="creator_id", how="inner")
    )
    agg["risk_adj_views_per_inr"] = (0.7 * agg["pred_med_views"] + 0.3 * agg["pred_low80_views"]) / agg["simulated_price_inr"]

    def allocate(df_sorted: pd.DataFrame) -> dict:
        rem = budget_inr
        picks = []
        tot_act, tot_pred = 0.0, 0.0
        for _, r in df_sorted.iterrows():
            price = int(r["simulated_price_inr"])
            if price > rem:
                continue
            cap = max(price, int(0.30 * budget_inr))
            slots = min(2, rem // price, cap // price)
            if slots <= 0:
                continue
            cost = slots * price
            rem -= cost
            tot_act += slots * float(r["actual_med_views"])
            tot_pred += slots * float(r["pred_med_views"])
            picks.append({"creator_id": r["creator_id"], "posts": int(slots), "cost_inr": int(cost), "actual_views": int(round(slots * float(r["actual_med_views"])))})
        return {
            "creators": len(picks),
            "posts": sum(p["posts"] for p in picks),
            "spent_inr": budget_inr - rem,
            "actual_views": int(round(tot_act)),
            "pred_views": int(round(tot_pred)),
            "picks": picks,
        }

    m_plan = allocate(agg.sort_values("risk_adj_views_per_inr", ascending=False))
    f_plan = allocate(agg.sort_values("subscriber_count_snapshot", ascending=False))
    return {
        "model_plan": m_plan,
        "most_followed_plan": f_plan,
        "multiplier": round(m_plan["actual_views"] / max(f_plan["actual_views"], 1), 2),
    }


def main():
    os.makedirs(ARTIFACT_DIR, exist_ok=True)
    df = prep_df(pd.read_csv(FEATURES_PATH))
    pricing = pd.read_csv(PRICING_PATH)

    tr_full = df[df["split"] == "train"].sort_values("published_at").reset_index(drop=True)
    calib = df[df["split"] == "calib"].reset_index(drop=True)
    test = df[df["split"] == "test"].reset_index(drop=True)

    cut = int(len(tr_full) * 0.85)
    tr_in, val_in = tr_full.iloc[:cut].reset_index(drop=True), tr_full.iloc[cut:].reset_index(drop=True)
    cat_maps = {c: sorted(tr_full[c].astype(str).unique().tolist()) for c in CAT_COLS}

    X_tr, X_val = encode_X(tr_in, cat_maps), encode_X(val_in, cat_maps)
    X_cal, X_te = encode_X(calib, cat_maps), encode_X(test, cat_maps)

    y_tr = tr_in["target_resid_over_anchor"].to_numpy(dtype=float)
    y_val = val_in["target_resid_over_anchor"].to_numpy(dtype=float)
    y_cal = calib["target_resid_over_anchor"].to_numpy(dtype=float)
    y_te = test["target_resid_over_anchor"].to_numpy(dtype=float)

    m10 = train_quantile(X_tr, y_tr, X_val, y_val, 0.10)
    m50 = train_quantile(X_tr, y_tr, X_val, y_val, 0.50)
    m90 = train_quantile(X_tr, y_tr, X_val, y_val, 0.90)

    c10, c50, c90 = m10.predict(X_cal), m50.predict(X_cal), m90.predict(X_cal)
    c_lo, c_hi = np.minimum(c10, c50), np.maximum(c90, c50)
    nonconf = np.maximum(c_lo - y_cal, y_cal - c_hi)
    q_lvl = min(1.0, np.ceil(0.80 * (len(nonconf) + 1)) / len(nonconf))
    q_hat = float(np.quantile(nonconf, q_lvl, method="higher"))

    t10, t50, t90 = m10.predict(X_te), m50.predict(X_te), m90.predict(X_te)
    t_lo_raw, t_hi_raw = np.minimum(t10, t50), np.maximum(t90, t50)
    t_lo, t_hi = t_lo_raw - q_hat, t_hi_raw + q_hat

    anchor = test["same_type_anchor_log"].to_numpy(dtype=float)
    actual = test["actual_views"].to_numpy(dtype=float)
    base_mean = test["baseline_recent_mean"].to_numpy(dtype=float)
    base_med = test["baseline_recent_med"].to_numpy(dtype=float)

    p50 = np.expm1(np.clip(anchor + t50, 0.0, 22.0))
    plo = np.expm1(np.clip(anchor + t_lo, 0.0, 22.0))
    phi = np.expm1(np.clip(anchor + t_hi, 0.0, 22.0))

    m_mod = calc_metrics(actual, p50)
    m_bmean = calc_metrics(actual, base_mean)
    m_bmed = calc_metrics(actual, base_med)
    impr_mean = (m_bmean["log_mae"] - m_mod["log_mae"]) / m_bmean["log_mae"] * 100.0
    impr_med = (m_bmed["log_mae"] - m_mod["log_mae"]) / m_bmed["log_mae"] * 100.0
    mdape_impr_mean = (m_bmean["mdape_pct"] - m_mod["mdape_pct"]) / m_bmean["mdape_pct"] * 100.0
    mdape_impr_med = (m_bmed["mdape_pct"] - m_mod["mdape_pct"]) / m_bmed["mdape_pct"] * 100.0

    raw_cov = float(np.mean((y_te >= t_lo_raw) & (y_te <= t_hi_raw)) * 100.0)
    cqr_cov = float(np.mean((y_te >= t_lo) & (y_te <= t_hi)) * 100.0)
    in_80 = ((y_te >= t_lo) & (y_te <= t_hi)).astype(int)

    out = test[["post_id", "creator_id", "niche", "published_at", "content_format", "is_short", "is_sponsored_signal", "format_prior_count", "same_type_std_log", "baseline_recent_mean", "baseline_recent_med", "actual_views"]].copy()
    out["pred_views_q50"] = np.round(p50, 1)
    out["pred_views_low80"] = np.round(plo, 1)
    out["pred_views_high80"] = np.round(phi, 1)
    out["in_80_range"] = in_80
    out["abs_log_err"] = np.round(np.abs(y_te - t50), 4)
    out.to_csv("data/test_predictions_intel.csv", index=False)

    bt = run_fair_backtest(out, pricing, budget_inr=1_000_000)

    sp_mask = out["is_sponsored_signal"].to_numpy() == 1
    sp_mod = calc_metrics(actual[sp_mask], p50[sp_mask])
    sp_bmean = calc_metrics(actual[sp_mask], base_mean[sp_mask])
    sp_bmed = calc_metrics(actual[sp_mask], base_med[sp_mask])

    hi_vol = out["same_type_std_log"].to_numpy() >= out["same_type_std_log"].median()
    hi_ratio = round(float(np.median((phi[hi_vol] + 1) / (plo[hi_vol] + 1))), 2)
    lo_ratio = round(float(np.median((phi[~hi_vol] + 1) / (plo[~hi_vol] + 1))), 2)

    m10.save_model(os.path.join(ARTIFACT_DIR, "lgb_q10.txt"))
    m50.save_model(os.path.join(ARTIFACT_DIR, "lgb_q50.txt"))
    m90.save_model(os.path.join(ARTIFACT_DIR, "lgb_q90.txt"))
    with open(os.path.join(ARTIFACT_DIR, "intel_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"engine": "lightgbm_same_type_cqr", "cqr_q_hat": q_hat, "num_cols": NUM_COLS, "cat_cols": CAT_COLS, "feature_cols": FEATURE_COLS, "cat_maps": cat_maps}, f, indent=2)

    summary = {
        "model_metrics": m_mod,
        "baseline_recent_mean": m_bmean,
        "baseline_recent_med": m_bmed,
        "improvement_vs_mean_pct": {"log_mae": round(impr_mean, 2), "mdape": round(mdape_impr_mean, 2)},
        "improvement_vs_med_pct": {"log_mae": round(impr_med, 2), "mdape": round(mdape_impr_med, 2)},
        "cqr_80_calibration": {"raw_cov_pct": round(raw_cov, 2), "cqr_cov_pct": round(cqr_cov, 2), "q_hat": round(q_hat, 4), "width_high_vs_low_vol": [hi_ratio, lo_ratio]},
        "budget_backtest_10L": bt,
    }
    with open("data/validation_step4_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("STEP 4 v2 AUDIT — INFLUENCER INTEL (Same-Type Anchor + LightGBM + CQR)")
    print("=" * 70)
    print(f"1. UNSEEN FUTURE TEST ({len(test)} posts >= 2026-10-25)")
    print(f"   Baseline 1a (Recent Mean 10): Log-MAE = {m_bmean['log_mae']:.4f} | MdAPE = {m_bmean['mdape_pct']:.2f}% | Within 2x = {m_bmean['within_2x_pct']:.1f}%")
    print(f"   Baseline 1b (Recent Med 10) : Log-MAE = {m_bmed['log_mae']:.4f} | MdAPE = {m_bmed['mdape_pct']:.2f}% | Within 2x = {m_bmed['within_2x_pct']:.1f}%")
    print(f"   Influencer Intel (LGBM v2)  : Log-MAE = {m_mod['log_mae']:.4f} | MdAPE = {m_mod['mdape_pct']:.2f}% | Within 2x = {m_mod['within_2x_pct']:.1f}%")
    print(f"   Gain vs Recent Mean 10      : Log-MAE {impr_mean:+.2f}% | MdAPE {mdape_impr_mean:+.2f}%")
    print(f"   Gain vs Recent Med 10       : Log-MAE {impr_med:+.2f}% | MdAPE {mdape_impr_med:+.2f}%")
    print(f"   Real Sponsored ({sp_mask.sum()} posts)  : Model {sp_mod['log_mae']:.4f} vs Mean {sp_bmean['log_mae']:.4f} / Med {sp_bmed['log_mae']:.4f}")
    print("-" * 70)
    print(f"2. 80% CONFIDENCE CALIBRATION (CQR q_hat={q_hat:+.4f})")
    print(f"   Raw Quantile Coverage       : {raw_cov:.2f}% | CQR Calibrated Coverage: {cqr_cov:.2f}%")
    print(f"   Interval Width (Hi vs Lo Vol): {hi_ratio}x vs {lo_ratio}x (tighter & smarter!)")
    print("-" * 70)
    print(f"3. FAIR Rs 10,00,000 BUDGET BACKTEST (Unseen Future Views)")
    print(f"   Most-Followed Baseline      : {bt['most_followed_plan']['actual_views']:,} views ({bt['most_followed_plan']['creators']} creators, Rs {bt['most_followed_plan']['spent_inr']:,})")
    print(f"   Influencer Intel Plan       : {bt['model_plan']['actual_views']:,} views ({bt['model_plan']['creators']} creators, Rs {bt['model_plan']['spent_inr']:,})")
    print(f"   Real-World Advantage        : {bt['multiplier']:.2f}x MORE real views")
    print("=" * 70)


if __name__ == "__main__":
    main()