"""
Paired Cluster Bootstrap by Creator (10,000 draws, seed 42)
using SAVED holdout predictions only (eval/llm_post_baseline_predictions.csv).

Compares:
- LightGBM + CQR Model vs Gemini (gemini-3.5-flash-lite)
- LightGBM + CQR Model vs Recent Median (10)

Metrics:
- log-MAE (lower is better; diff = model - baseline)
- within-2x percentage points (higher is better; diff = model - baseline)
- 80% Winkler interval score, alpha=0.20 (lower is better; diff = model - gemini)
  Reported on BOTH log1p scale (size-invariant primary) and raw-view scale (secondary).

Caveat: Gemini saw 20 posts per API call (shuffled with seed 42; last batch had 4 posts).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PREDS_CSV = ROOT / "eval" / "llm_post_baseline_predictions.csv"
OUT_JSON = ROOT / "eval" / "paired_bootstrap_results.json"

N_BOOT = 10_000
SEED = 42
ALPHA = 0.20


def winkler_score(y: np.ndarray, lo: np.ndarray, hi: np.ndarray, alpha: float = ALPHA) -> np.ndarray:
    width = hi - lo
    below = np.maximum(lo - y, 0.0)
    above = np.maximum(y - hi, 0.0)
    return width + (2.0 / alpha) * (below + above)


def summarize_boot(obs_diff: float, boot_diffs: np.ndarray, lower_is_better: bool) -> dict:
    ci_lo, ci_hi = np.percentile(boot_diffs, [2.5, 97.5])
    if lower_is_better:
        p_model_better = float(np.mean(boot_diffs < 0.0) * 100.0)
    else:
        p_model_better = float(np.mean(boot_diffs > 0.0) * 100.0)
    return {
        "obs_diff_model_minus_other": round(float(obs_diff), 4),
        "ci95_low": round(float(ci_lo), 4),
        "ci95_high": round(float(ci_hi), 4),
        "boot_model_better_pct": round(p_model_better, 2),
        "excludes_zero": bool(ci_hi < 0.0 or ci_lo > 0.0),
    }


def main() -> None:
    os.chdir(ROOT)
    df = pd.read_csv(PREDS_CSV)
    df = df[df["gemini_ok"]].copy().reset_index(drop=True)
    if len(df) == 0:
        raise SystemExit("No valid predictions found.")

    y = df["actual_views"].to_numpy(float)
    ly = np.log1p(np.maximum(y, 0.0))

    m_p = df["pred_views_q50"].to_numpy(float)
    m_lo = df["pred_views_low80"].to_numpy(float)
    m_hi = df["pred_views_high80"].to_numpy(float)
    lm_p = np.log1p(np.maximum(m_p, 0.0))
    lm_lo = np.log1p(np.maximum(m_lo, 0.0))
    lm_hi = np.log1p(np.maximum(m_hi, 0.0))

    g_p = df["gemini_pred_views"].to_numpy(float)
    g_lo = df["gemini_low80"].to_numpy(float)
    g_hi = df["gemini_high80"].to_numpy(float)
    lg_p = np.log1p(np.maximum(g_p, 0.0))
    lg_lo = np.log1p(np.maximum(g_lo, 0.0))
    lg_hi = np.log1p(np.maximum(g_hi, 0.0))

    med_p = df["baseline_recent_med"].to_numpy(float)
    lmed_p = np.log1p(np.maximum(med_p, 0.0))

    # Per-post metric arrays
    ae_m = np.abs(ly - lm_p)
    ae_g = np.abs(ly - lg_p)
    ae_med = np.abs(ly - lmed_p)

    w2_m = ((m_p >= y * 0.5) & (m_p <= y * 2.0)).astype(float) * 100.0
    w2_g = ((g_p >= y * 0.5) & (g_p <= y * 2.0)).astype(float) * 100.0
    w2_med = ((med_p >= y * 0.5) & (med_p <= y * 2.0)).astype(float) * 100.0

    is_log_m = winkler_score(ly, lm_lo, lm_hi)
    is_log_g = winkler_score(ly, lg_lo, lg_hi)

    is_raw_m = winkler_score(y, m_lo, m_hi)
    is_raw_g = winkler_score(y, g_lo, g_hi)

    # Aggregate sums per creator cluster
    work = pd.DataFrame({
        "creator_id": df["creator_id"].astype(str),
        "n": 1.0,
        "d_ae_mg": ae_m - ae_g,
        "d_ae_mmed": ae_m - ae_med,
        "d_w2_mg": w2_m - w2_g,
        "d_w2_mmed": w2_m - w2_med,
        "d_islog_mg": is_log_m - is_log_g,
        "d_israw_mg": is_raw_m - is_raw_g,
    })
    grp = work.groupby("creator_id", sort=True).sum()
    n_creators = len(grp)
    n_posts = int(len(df))

    counts = grp["n"].to_numpy(float)
    d_ae_mg = grp["d_ae_mg"].to_numpy(float)
    d_ae_mmed = grp["d_ae_mmed"].to_numpy(float)
    d_w2_mg = grp["d_w2_mg"].to_numpy(float)
    d_w2_mmed = grp["d_w2_mmed"].to_numpy(float)
    d_islog_mg = grp["d_islog_mg"].to_numpy(float)
    d_israw_mg = grp["d_israw_mg"].to_numpy(float)

    rng = np.random.default_rng(SEED)
    draws = rng.integers(0, n_creators, size=(N_BOOT, n_creators))
    w_sum = counts[draws].sum(axis=1)

    b_ae_mg = d_ae_mg[draws].sum(axis=1) / w_sum
    b_ae_mmed = d_ae_mmed[draws].sum(axis=1) / w_sum
    b_w2_mg = d_w2_mg[draws].sum(axis=1) / w_sum
    b_w2_mmed = d_w2_mmed[draws].sum(axis=1) / w_sum
    b_islog_mg = d_islog_mg[draws].sum(axis=1) / w_sum
    b_israw_mg = d_israw_mg[draws].sum(axis=1) / w_sum

    obs_levels = {
        "model": {
            "log_mae": round(float(ae_m.mean()), 4),
            "within_2x_pct": round(float(w2_m.mean()), 2),
            "interval_score_80_log1p": round(float(is_log_m.mean()), 4),
            "interval_score_80_raw_views": round(float(is_raw_m.mean()), 1),
        },
        "gemini": {
            "log_mae": round(float(ae_g.mean()), 4),
            "within_2x_pct": round(float(w2_g.mean()), 2),
            "interval_score_80_log1p": round(float(is_log_g.mean()), 4),
            "interval_score_80_raw_views": round(float(is_raw_g.mean()), 1),
        },
        "recent_median": {
            "log_mae": round(float(ae_med.mean()), 4),
            "within_2x_pct": round(float(w2_med.mean()), 2),
            "interval_score_80_log1p": None,
            "interval_score_80_raw_views": None,
        },
    }

    results = {
        "source_csv": "eval/llm_post_baseline_predictions.csv",
        "n_posts": n_posts,
        "n_creators_clustered": n_creators,
        "n_bootstrap_draws": N_BOOT,
        "seed": SEED,
        "alpha": ALPHA,
        "gemini_batch_note": "Gemini saw 20 posts per API call (shuffled with seed 42; last batch had 4 posts).",
        "observed_levels": obs_levels,
        "paired_model_minus_gemini": {
            "log_mae": summarize_boot(float((ae_m - ae_g).mean()), b_ae_mg, lower_is_better=True),
            "within_2x_pp": summarize_boot(float((w2_m - w2_g).mean()), b_w2_mg, lower_is_better=False),
            "interval_score_80_log1p": summarize_boot(float((is_log_m - is_log_g).mean()), b_islog_mg, lower_is_better=True),
            "interval_score_80_raw_views": summarize_boot(float((is_raw_m - is_raw_g).mean()), b_israw_mg, lower_is_better=True),
        },
        "paired_model_minus_recent_median": {
            "log_mae": summarize_boot(float((ae_m - ae_med).mean()), b_ae_mmed, lower_is_better=True),
            "within_2x_pp": summarize_boot(float((w2_m - w2_med).mean()), b_w2_mmed, lower_is_better=False),
        },
    }

    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
