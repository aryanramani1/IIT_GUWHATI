"""
PART 3 (Step 4): Trend Scout Directional Hit Rate on Blind Holdout (v4).

Uses strictly pre-cutoff (< 2026-10-29) Trend Scout classifications for the 20 topics
and evaluates on the locked 56-day Blind Holdout (2026-10-29 to 2026-12-23).

Groups:
  - Growing : stage in ('emerging', 'peaking')
  - Stable  : stage == 'evergreen'
  - Fading  : stage == 'fading'
  - (thin_signal reported separately if any)

Reports honestly with 10,000-draw bootstrap 95% CIs (seed 42).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ml.build_agents_2_and_3_v4 import TOPIC_NICHE_MAP, parse_topic_ids, verify_lock  # noqa: E402

POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
TREND_JSON = ROOT / "ml" / "artifacts_v4" / "trend_scout_v4.json"
OUT_JSON = ROOT / "eval" / "v4_trend_hitrate_results.json"

N_BOOT = 10_000
SEED = 42


def main() -> None:
    posts = pd.read_csv(POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    _, cutoff_dt = verify_lock(posts)

    trend = json.loads(TREND_JSON.read_text(encoding="utf-8"))
    topics_meta = trend["topics"]

    prior_start = cutoff_dt - pd.Timedelta(days=180)
    pre_ref = posts[(posts["published_dt"] >= prior_start) & (posts["published_dt"] < cutoff_dt)].copy()
    holdout = posts[posts["published_dt"] >= cutoff_dt].copy()

    pre_ref["matched_topics"] = pre_ref["matched_topic_ids"].apply(parse_topic_ids)
    holdout["matched_topics"] = holdout["matched_topic_ids"].apply(parse_topic_ids)

    niche_hold_med = holdout.groupby("niche")["views"].median().to_dict()
    hold_base_med = max(float(holdout["views"].median()), 1.0)

    topic_rows = []
    for topic, info in sorted(topics_meta.items()):
        stage = info["stage"]
        if stage in ("emerging", "peaking"):
            group = "Growing"
        elif stage == "evergreen":
            group = "Stable"
        elif stage == "fading":
            group = "Fading"
        else:
            group = "ThinSignal"

        niche = info["niche"]
        p_sub = pre_ref[pre_ref["matched_topics"].apply(lambda lst: topic in lst)]
        h_sub = holdout[holdout["matched_topics"].apply(lambda lst: topic in lst)]

        n_h = int(len(h_sub))
        h_med = float(h_sub["views"].median()) if n_h > 0 else float("nan")
        p_med = float(p_sub["views"].median()) if len(p_sub) > 0 else float("nan")
        n_base = max(float(niche_hold_med.get(niche, hold_base_med)), 1.0)

        rel_vs_niche = float(h_med / n_base) if n_h > 0 else float("nan")
        pre_to_hold = float(h_med / max(p_med, 1.0)) if (n_h > 0 and len(p_sub) > 0) else float("nan")

        topic_rows.append({
            "topic": topic,
            "niche": niche,
            "pre_stage": stage,
            "group": group,
            "pre_momentum_score": info["momentum_score"],
            "pre_multiplier": info["trend_multiplier"],
            "pre_180d_posts": int(len(p_sub)),
            "holdout_posts": n_h,
            "holdout_median_views": round(h_med, 1) if np.isfinite(h_med) else None,
            "holdout_rel_vs_niche": round(rel_vs_niche, 3) if np.isfinite(rel_vs_niche) else None,
            "pre_to_holdout_view_ratio": round(pre_to_hold, 3) if np.isfinite(pre_to_hold) else None,
        })

    tdf = pd.DataFrame(topic_rows)
    growing = tdf[(tdf["group"] == "Growing") & tdf["holdout_rel_vs_niche"].notna()].copy()
    stable = tdf[(tdf["group"] == "Stable") & tdf["holdout_rel_vs_niche"].notna()].copy()
    fading = tdf[(tdf["group"] == "Fading") & tdf["holdout_rel_vs_niche"].notna()].copy()

    g_rel = growing["holdout_rel_vs_niche"].to_numpy(float) if len(growing) else np.array([])
    f_rel = fading["holdout_rel_vs_niche"].to_numpy(float) if len(fading) else np.array([])
    g_p2h = growing["pre_to_holdout_view_ratio"].to_numpy(float) if len(growing) else np.array([])
    f_p2h = fading["pre_to_holdout_view_ratio"].to_numpy(float) if len(fading) else np.array([])

    hit_vs_niche_1x = float(np.mean(g_rel > 1.0) * 100.0) if len(g_rel) else None
    hit_vs_fading_med = float(np.mean(g_rel > float(np.median(f_rel))) * 100.0) if (len(g_rel) and len(f_rel)) else None
    pairwise_wins = (
        int(sum(gv > fv for gv in g_rel for fv in f_rel))
        if (len(g_rel) and len(f_rel))
        else 0
    )
    pairwise_tot = int(len(g_rel) * len(f_rel))
    pairwise_pct = round(pairwise_wins / pairwise_tot * 100.0, 2) if pairwise_tot else None

    # Pre-to-holdout directional hit rate
    p2h_hit_vs_fading = float(np.mean(g_p2h > float(np.median(f_p2h))) * 100.0) if (len(g_p2h) and len(f_p2h)) else None

    # 10,000-draw bootstrap 95% CI on Growing vs Fading ratio (topic-level)
    def boot_ratio_ci(a: np.ndarray, b: np.ndarray) -> dict | None:
        if len(a) == 0 or len(b) == 0:
            return None
        rng = np.random.default_rng(SEED)
        ga = rng.choice(a, size=(N_BOOT, len(a)), replace=True)
        gb = rng.choice(b, size=(N_BOOT, len(b)), replace=True)
        med_r = np.median(ga, axis=1) / np.maximum(np.median(gb, axis=1), 1e-6)
        mean_r = np.mean(ga, axis=1) / np.maximum(np.mean(gb, axis=1), 1e-6)
        return {
            "obs_median_a": round(float(np.median(a)), 3),
            "obs_median_b": round(float(np.median(b)), 3),
            "obs_median_ratio": round(float(np.median(a) / max(np.median(b), 1e-6)), 3),
            "median_ratio_ci95": [round(float(np.percentile(med_r, 2.5)), 3), round(float(np.percentile(med_r, 97.5)), 3)],
            "obs_mean_a": round(float(np.mean(a)), 3),
            "obs_mean_b": round(float(np.mean(b)), 3),
            "obs_mean_ratio": round(float(np.mean(a) / max(np.mean(b), 1e-6)), 3),
            "mean_ratio_ci95": [round(float(np.percentile(mean_r, 2.5)), 3), round(float(np.percentile(mean_r, 97.5)), 3)],
            "boot_growing_above_fading_pct": round(float(np.mean(med_r > 1.0) * 100.0), 2),
        }

    # Also post-level bootstrap across holdout posts tagged Growing vs Fading (normalized by niche median)
    holdout["grp_tags"] = holdout["matched_topics"].apply(
        lambda lst: {("Growing" if topics_meta[t]["stage"] in ("emerging", "peaking") else ("Fading" if topics_meta[t]["stage"] == "fading" else "Other")) for t in lst}
    )
    holdout["rel_v"] = holdout.apply(lambda r: float(r["views"]) / max(float(niche_hold_med.get(r["niche"], hold_base_med)), 1.0), axis=1)
    hp_g = holdout[holdout["grp_tags"].apply(lambda s: "Growing" in s and "Fading" not in s)]["rel_v"].to_numpy(float)
    hp_f = holdout[holdout["grp_tags"].apply(lambda s: "Fading" in s and "Growing" not in s)]["rel_v"].to_numpy(float)

    results = {
        "n_topics_total": int(len(tdf)),
        "group_counts": tdf["group"].value_counts().to_dict(),
        "directional_hit_rate": {
            "growing_gt_niche_baseline_1x_pct": round(hit_vs_niche_1x, 2) if hit_vs_niche_1x is not None else None,
            "growing_gt_fading_median_rel_pct": round(hit_vs_fading_med, 2) if hit_vs_fading_med is not None else None,
            "growing_gt_fading_median_pre_to_hold_pct": round(p2h_hit_vs_fading, 2) if p2h_hit_vs_fading is not None else None,
            "pairwise_growing_gt_fading": f"{pairwise_wins}/{pairwise_tot}",
            "pairwise_growing_gt_fading_pct": pairwise_pct,
        },
        "topic_level_growing_vs_fading_rel_vs_niche": boot_ratio_ci(g_rel, f_rel),
        "topic_level_growing_vs_fading_pre_to_hold": boot_ratio_ci(g_p2h, f_p2h),
        "post_level_exclusive_growing_vs_fading_rel": {
            "n_growing_posts": int(len(hp_g)),
            "n_fading_posts": int(len(hp_f)),
            "stats": boot_ratio_ci(hp_g, hp_f),
        },
        "topics": topic_rows,
    }
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("=== TREND SCOUT DIRECTIONAL HIT RATE (v4 BLIND HOLDOUT, 20 TOPICS) ===")
    print("Group counts:", results["group_counts"])
    print("Directional hit rates:", json.dumps(results["directional_hit_rate"], indent=2))
    print("Topic-level Growing vs Fading (rel vs niche):", json.dumps(results["topic_level_growing_vs_fading_rel_vs_niche"], indent=2))
    print("Topic-level Growing vs Fading (pre->holdout ratio):", json.dumps(results["topic_level_growing_vs_fading_pre_to_hold"], indent=2))
    print("Post-level exclusive Growing vs Fading (rel vs niche):", json.dumps(results["post_level_exclusive_growing_vs_fading_rel"], indent=2))
    print("\nPer-topic table:")
    for r in topic_rows:
        print(f"  {r['topic']:<27} | {r['pre_stage']:<11} ({r['group']:<7}) | pre_n={r['pre_180d_posts']:>3} h_n={r['holdout_posts']:>3} | rel={str(r['holdout_rel_vs_niche']):>6} | pre->h={str(r['pre_to_holdout_view_ratio']):>6}")


if __name__ == "__main__":
    main()
