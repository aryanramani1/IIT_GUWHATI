"""
PART 2 (Step 3): Train LightGBM quantile models (q10, q50, q90) on v4 Train ONLY
and calibrate CQR strictly on v4 Calibration ONLY.

Does NOT read or score Blind Holdout metrics during training/calibration.
Saves artifacts cleanly to ml/artifacts_v4/ (leaves legacy ml/artifacts/ untouched).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FEATURES_PATH = ROOT / "data" / "features_v4_model_ready.csv"
LOCK_PATH = ROOT / "eval" / "blind_holdout_lock.json"
ARTIFACT_DIR = ROOT / "ml" / "artifacts_v4"

EXPECTED_HOLDOUT_SHA256 = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"

# Exact same 36 FEATURE_COLS as legacy ml/train_influencer_intel.py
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
    # Exact same frozen hyperparameters as ml/train_influencer_intel.py (no holdout tuning)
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


def main() -> None:
    os.chdir(ROOT)
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)

    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    df = prep_df(pd.read_csv(FEATURES_PATH))

    # Re-verify Blind Holdout lock SHA-256 without touching holdout values
    te_ids = sorted(df.loc[df["split"] == "test", "post_id"].astype(str).tolist())
    te_sha = hashlib.sha256("\n".join(te_ids).encode("utf-8")).hexdigest()
    assert te_sha == EXPECTED_HOLDOUT_SHA256 == lock["sha256_locks"]["blind_holdout_post_ids_sha256"]

    # STRICTLY Train and Calibration ONLY — drop test rows immediately
    tr_full = df[df["split"] == "train"].sort_values(["published_at", "post_id"]).reset_index(drop=True)
    calib = df[df["split"] == "calib"].reset_index(drop=True)
    del df

    cut = int(len(tr_full) * 0.85)
    tr_in = tr_full.iloc[:cut].reset_index(drop=True)
    val_in = tr_full.iloc[cut:].reset_index(drop=True)
    cat_maps = {c: sorted(tr_full[c].astype(str).unique().tolist()) for c in CAT_COLS}

    X_tr, X_val = encode_X(tr_in, cat_maps), encode_X(val_in, cat_maps)
    X_cal = encode_X(calib, cat_maps)

    y_tr = tr_in["target_resid_over_anchor"].to_numpy(dtype=float)
    y_val = val_in["target_resid_over_anchor"].to_numpy(dtype=float)
    y_cal = calib["target_resid_over_anchor"].to_numpy(dtype=float)

    print(f"Training LightGBM v4 on Train ONLY: tr_in={len(tr_in)}, val_in={len(val_in)} (train_total={len(tr_full)})")
    m10 = train_quantile(X_tr, y_tr, X_val, y_val, 0.10)
    m50 = train_quantile(X_tr, y_tr, X_val, y_val, 0.50)
    m90 = train_quantile(X_tr, y_tr, X_val, y_val, 0.90)

    # CQR calibration strictly on Calibration split
    c10, c50, c90 = m10.predict(X_cal), m50.predict(X_cal), m90.predict(X_cal)
    c_lo, c_hi = np.minimum(c10, c50), np.maximum(c90, c50)
    nonconf = np.maximum(c_lo - y_cal, y_cal - c_hi)
    q_lvl = min(1.0, np.ceil(0.80 * (len(nonconf) + 1)) / len(nonconf))
    q_hat = float(np.quantile(nonconf, q_lvl, method="higher"))

    raw_cal_cov = float(np.mean((y_cal >= c_lo) & (y_cal <= c_hi)) * 100.0)
    cqr_cal_cov = float(np.mean((y_cal >= (c_lo - q_hat)) & (y_cal <= (c_hi + q_hat))) * 100.0)

    m10.save_model(str(ARTIFACT_DIR / "lgb_q10.txt"))
    m50.save_model(str(ARTIFACT_DIR / "lgb_q50.txt"))
    m90.save_model(str(ARTIFACT_DIR / "lgb_q90.txt"))

    meta = {
        "engine": "lightgbm_same_type_cqr_v4",
        "blind_holdout_sha256_verified": EXPECTED_HOLDOUT_SHA256,
        "train_rows_feature_ready": int(len(tr_full)),
        "tr_in_rows": int(len(tr_in)),
        "val_in_rows": int(len(val_in)),
        "calib_rows": int(len(calib)),
        "best_iters": {"q10": int(m10.best_iteration), "q50": int(m50.best_iteration), "q90": int(m90.best_iteration)},
        "cqr_q_hat": round(q_hat, 6),
        "calib_raw_cov_pct": round(raw_cal_cov, 2),
        "calib_cqr_cov_pct": round(cqr_cal_cov, 2),
        "num_cols": NUM_COLS,
        "cat_cols": CAT_COLS,
        "feature_cols": FEATURE_COLS,
        "cat_maps": cat_maps,
        "note": "Blind Holdout was completely excluded from training, early stopping, and CQR calibration.",
    }
    (ARTIFACT_DIR / "intel_v4_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("=== V4 TRAINING & CQR CALIBRATION COMPLETE (BLIND HOLDOUT UNSEEN) ===")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
