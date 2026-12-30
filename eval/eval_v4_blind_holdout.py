"""
PART 2 (Step 4): Single-Pass Full Blind Holdout Evaluation (n = 12,073) for v4.

Verifies Blind Holdout SHA-256 lock first, loads frozen ml/artifacts_v4/,
evaluates strictly ONCE across all 12,073 Blind Holdout posts, computes
10,000-draw creator-clustered bootstrap 95% CIs (seed 42), and reports
overall + per-niche breakdowns across all 7 niches.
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

PREDS_OUT = ROOT / "eval" / "v4_blind_predictions.csv"
RESULTS_OUT = ROOT / "eval" / "v4_blind_eval_results.json"

EXPECTED_HOLDOUT_SHA256 = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"
N_BOOT = 10_000
SEED = 42


def prep_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["log_duration"] = np.log1p(out["duration_sec"].clip(lower=0))
    out["mean_minus_med_log_10"] = out["recent_mean_log_views_10"] - np.log1p(out["recent_med_views_10"].clip(lower=0))
    return out


def encode_X(df: pd.DataFrame, feature_cols: list[str], cat_cols: list[str], cat_maps: dict) -> pd.DataFrame:
    X = df[feature_cols].copy()
    for c in cat_cols:
        X[c] = pd.Categorical(X[c].astype(str), categories=cat_maps[c])
    return X


def calc_metrics(actual: np.ndarray, pred: np.ndarray, low: np.ndarray | None = None, high: np.ndarray | None = None) -> dict:
    la = np.log1p(np.maximum(actual, 0.0))
    lp = np.log1p(np.maximum(pred, 0.0))
    ape = np.abs(actual - pred) / np.maximum(actual, 1.0)
    out = {
        "n": int(len(actual)),
        "log_mae": round(float(np.mean(np.abs(la - lp))), 4),
        "mdape_pct": round(float(np.median(ape) * 100.0), 2),
        "within_2x_pct": round(float(np.mean((pred >= actual * 0.5) & (pred <= actual * 2.0)) * 100.0), 2),
        "coverage_80_pct": None,
        "median_hl_width": None,
    }
    if low is not None and high is not None:
        out["coverage_80_pct"] = round(float(np.mean((actual >= low) & (actual <= high)) * 100.0), 2)
        out["median_hl_width"] = round(float(np.median((high + 1.0) / np.maximum(low + 1.0, 1.0))), 2)
    return out


def creator_bootstrap_diff(
    creator_ids: pd.Series,
    err_model: np.ndarray,
    err_other: np.ndarray,
    lower_is_better: bool = True,
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict:
    work = pd.DataFrame({"creator_id": creator_ids.astype(str), "n": 1.0, "d": err_model - err_other})
    grp = work.groupby("creator_id", sort=True).sum()
    n_c = len(grp)
    counts = grp["n"].to_numpy(float)
    diffs = grp["d"].to_numpy(float)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_c, size=(n_boot, n_c))
    boot = diffs[draws].sum(axis=1) / counts[draws].sum(axis=1)
    obs = float((err_model - err_other).mean())
    lo, hi = np.percentile(boot, [2.5, 97.5])
    better_pct = float(np.mean(boot < 0.0) * 100.0) if lower_is_better else float(np.mean(boot > 0.0) * 100.0)
    return {
        "n_creators_clustered": int(n_c),
        "n_boot": int(n_boot),
        "seed": int(seed),
        "obs_diff_model_minus_other": round(obs, 4),
        "ci95_low": round(float(lo), 4),
        "ci95_high": round(float(hi), 4),
        "boot_model_better_pct": round(better_pct, 2),
        "excludes_zero": bool(hi < 0.0 or lo > 0.0),
    }


def main() -> None:
    os.chdir(ROOT)
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    meta = json.loads((ARTIFACT_DIR / "intel_v4_meta.json").read_text(encoding="utf-8"))

    df = prep_df(pd.read_csv(FEATURES_PATH))
    test = df[df["split"] == "test"].sort_values(["published_at", "creator_id", "post_id"]).reset_index(drop=True)

    # Re-verify Blind Holdout SHA-256 lock
    te_ids = sorted(test["post_id"].astype(str).tolist())
    te_sha = hashlib.sha256("\n".join(te_ids).encode("utf-8")).hexdigest()
    assert te_sha == EXPECTED_HOLDOUT_SHA256 == lock["sha256_locks"]["blind_holdout_post_ids_sha256"]

    m10 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q10.txt"))
    m50 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q50.txt"))
    m90 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q90.txt"))
    q_hat = float(meta["cqr_q_hat"])

    X_te = encode_X(test, meta["feature_cols"], meta["cat_cols"], meta["cat_maps"])
    t10, t50, t90 = m10.predict(X_te), m50.predict(X_te), m90.predict(X_te)
    t_lo_raw, t_hi_raw = np.minimum(t10, t50), np.maximum(t90, t50)
    t_lo, t_hi = t_lo_raw - q_hat, t_hi_raw + q_hat

    anchor = test["same_type_anchor_log"].to_numpy(float)
    actual = test["actual_views"].to_numpy(float)
    base_mean = test["baseline_recent_mean"].to_numpy(float)
    base_med = test["baseline_recent_med"].to_numpy(float)

    p50 = np.expm1(np.clip(anchor + t50, 0.0, 22.0))
    plo = np.expm1(np.clip(anchor + t_lo, 0.0, 22.0))
    phi = np.expm1(np.clip(anchor + t_hi, 0.0, 22.0))
    y_te = test["target_resid_over_anchor"].to_numpy(float)

    raw_cov = float(np.mean((y_te >= t_lo_raw) & (y_te <= t_hi_raw)) * 100.0)
    in_80 = ((actual >= plo) & (actual <= phi)).astype(int)

    out = test[[
        "post_id", "creator_id", "niche", "published_at", "content_format",
        "is_short", "is_sponsored_signal", "same_type_std_log",
        "baseline_recent_mean", "baseline_recent_med", "actual_views",
    ]].copy()
    out["pred_views_q50"] = np.round(p50, 1)
    out["pred_views_low80"] = np.round(plo, 1)
    out["pred_views_high80"] = np.round(phi, 1)
    out["in_80_range"] = in_80
    out.to_csv(PREDS_OUT, index=False, encoding="utf-8")

    # Overall metrics on ALL 12,073 Blind Holdout posts
    overall = {
        "model": calc_metrics(actual, p50, plo, phi),
        "recent_average": calc_metrics(actual, base_mean),
        "recent_median": calc_metrics(actual, base_med),
    }

    # 10,000-draw creator-clustered bootstrap (Model vs Recent Median)
    ly = np.log1p(np.maximum(actual, 0.0))
    ae_m = np.abs(ly - np.log1p(np.maximum(p50, 0.0)))
    ae_med = np.abs(ly - np.log1p(np.maximum(base_med, 0.0)))
    w2_m = ((p50 >= actual * 0.5) & (p50 <= actual * 2.0)).astype(float) * 100.0
    w2_med = ((base_med >= actual * 0.5) & (base_med <= actual * 2.0)).astype(float) * 100.0

    boot_vs_med = {
        "log_mae": creator_bootstrap_diff(out["creator_id"], ae_m, ae_med, lower_is_better=True),
        "within_2x_pp": creator_bootstrap_diff(out["creator_id"], w2_m, w2_med, lower_is_better=False),
    }

    # Per-niche breakdown across all 7 niches
    per_niche = {}
    for niche in sorted(out["niche"].unique().tolist()):
        sub = out[out["niche"] == niche]
        a = sub["actual_views"].to_numpy(float)
        pm = sub["pred_views_q50"].to_numpy(float)
        pl = sub["pred_views_low80"].to_numpy(float)
        ph = sub["pred_views_high80"].to_numpy(float)
        bm = sub["baseline_recent_mean"].to_numpy(float)
        bmd = sub["baseline_recent_med"].to_numpy(float)
        per_niche[niche] = {
            "n_posts": int(len(sub)),
            "n_creators": int(sub["creator_id"].nunique()),
            "model": calc_metrics(a, pm, pl, ph),
            "recent_average": calc_metrics(a, bm),
            "recent_median": calc_metrics(a, bmd),
        }

    # Volatility diagnostic (width high vs low vol)
    hi_vol = out["same_type_std_log"].to_numpy(float) >= out["same_type_std_log"].median()
    hi_ratio = round(float(np.median((phi[hi_vol] + 1.0) / np.maximum(plo[hi_vol] + 1.0, 1.0))), 2)
    lo_ratio = round(float(np.median((phi[~hi_vol] + 1.0) / np.maximum(plo[~hi_vol] + 1.0, 1.0))), 2)

    results = {
        "blind_holdout_sha256_verified": te_sha,
        "n_blind_holdout_posts": int(len(out)),
        "n_active_holdout_creators": int(out["creator_id"].nunique()),
        "cqr_q_hat": round(q_hat, 6),
        "raw_quantile_cov_pct": round(raw_cov, 2),
        "width_high_vs_low_vol": [hi_ratio, lo_ratio],
        "overall": overall,
        "bootstrap_model_minus_recent_median": boot_vs_med,
        "per_niche": per_niche,
    }
    RESULTS_OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("=== FULL BLIND HOLDOUT EVALUATION (v4, SINGLE PASS, n=12,073) ===")
    for label, key in [("LightGBM + CQR (v4)", "model"), ("Recent Average (10)", "recent_average"), ("Recent Median (10)", "recent_median")]:
        m = overall[key]
        cov_s = f"{m['coverage_80_pct']:.2f}% (H/L {m['median_hl_width']}x)" if m["coverage_80_pct"] is not None else "N/A (point)"
        print(f"  {label:<22} | n={m['n']:>5} | Log-MAE={m['log_mae']:.4f} | MdAPE={m['mdape_pct']:.2f}% | Within2x={m['within_2x_pct']:.2f}% | Cov={cov_s}")
    print(f"  Raw quantile cov (pre-CQR): {raw_cov:.2f}% | q_hat={q_hat:.4f} | Hi/Lo vol H/L: {hi_ratio}x vs {lo_ratio}x")
    print(f"  Bootstrap Model - Recent Med Log-MAE: {boot_vs_med['log_mae']}")
    print(f"  Bootstrap Model - Recent Med Within2x: {boot_vs_med['within_2x_pp']}")
    print("\n=== PER-NICHE BREAKDOWN (7 NICHES) ===")
    for niche, nd in per_niche.items():
        mm, md = nd["model"], nd["recent_median"]
        print(f"  {niche:<18} | n={nd['n_posts']:>4} ({nd['n_creators']:>2}c) | Model Log-MAE={mm['log_mae']:.4f} (Med={md['log_mae']:.4f}) | MdAPE={mm['mdape_pct']:.2f}% | W2x={mm['within_2x_pct']:.2f}% | Cov={mm['coverage_80_pct']:.2f}% | H/L={mm['median_hl_width']}x")


if __name__ == "__main__":
    main()
