"""
Phase 3: Run the FROZEN winner ONCE on the 60 brand-new creators (N01..N60)
across the exact same 5 pre-cutoff rolling windows, budgets (6L, 10L, 15L),
40% cap, max 2 posts/creator, and simulated pricing formula.
Does NOT alter frozen_winner.json or run any extra variants / tuning.
Does NOT modify any file outside D:\\spend-it-right\\experiments\\.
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
import eval.run_evaluation as ev
import experiments.phase1_select_winner as p1

EXP_DIR = ROOT / "experiments"
HOLDOUT_HARD_STOP = pd.Timestamp("2026-10-25T00:00:00Z")


def main() -> None:
    t0 = time.perf_counter()
    frozen = json.load(open(EXP_DIR / "frozen_winner.json", encoding="utf-8"))
    winner = str(frozen["frozen_variant"])
    budgets = list(frozen["budgets_inr"])
    cap = float(frozen["cap"])
    cutoffs = [tuple(x) for x in frozen["roll_cutoffs"]]

    new_posts = pd.read_csv(EXP_DIR / "new_posts_anonymized.csv")
    new_posts["published_dt"] = pd.to_datetime(new_posts["published_at"], utc=True)
    # Match exact 5 pre-cutoff windows (do not load >= 2026-10-25)
    new_posts = new_posts[new_posts["published_dt"] < HOLDOUT_HARD_STOP].copy()
    new_creators = pd.read_csv(EXP_DIR / "new_creators_anonymized.csv")

    print(f"Phase 3 (ONE-SHOT TEST) | Frozen winner: {winner}")
    print(f"New creators: {len(new_creators)} | Pre-2026-10-25 posts: {len(new_posts)} | Max date: {new_posts['published_dt'].max()}")

    bundles = []
    for c_start, c_end in cutoffs:
        b = ev.refit_cutoff_bundle(new_posts, new_creators, c_start, c_end, is_holdout=False)
        bundles.append(b)
        print(
            f"  Refit {c_start}..{c_end} | tr={b['counts']['train_rows']} ca={b['counts']['calib_rows']} "
            f"te={b['counts']['test_post_rows']} ({b['counts']['active_test_creators']}/{b['counts']['eligible_creators']} creators) | "
            f"post CQR={b['post_cqr_stats']['coverage_pct']:.2f}% (w={b['post_cqr_stats']['median_width_ratio']}x)"
        )

    runs: list[dict[str, Any]] = []
    flat_rows: list[dict[str, Any]] = []
    for b in bundles:
        pool = b["engine_df"]  # Strict pre-cutoff pool (silent = 0 views)
        for budget in budgets:
            g_plan = ev.run_greedy_median_views_per_price(pool, budget_inr=budget, max_budget_share=cap)
            w_plan = p1.run_variant_plan(pool, winner, budget)
            f_plan = opt.optimize_campaign(pool, budget_inr=budget, target_niche="all", risk_aversion=p1.BASE_RISK, max_budget_share=cap)

            vg = ev.eval_picks_views(g_plan.get("picks", []), b["actual_map"])
            vw = ev.eval_picks_views(w_plan.get("picks", []), b["actual_map"])
            vf = ev.eval_picks_views(f_plan.get("picks", []), b["actual_map"])

            runs.append({
                "cutoff": b["cutoff"], "end": b["end"], "budget_inr": budget,
                "views": {"greedy": vg, winner: vw, "baseline_full_ref": vf},
            })
            flat_rows.append({
                "cutoff": b["cutoff"],
                "budget_inr": budget,
                "greedy_views": vg,
                f"{winner}_views": vw,
                f"{winner}_vs_greedy": round(vw / max(vg, 1), 4),
                "baseline_full_ref_views": vf,
                "baseline_full_ref_vs_greedy": round(vf / max(vg, 1), 4),
                f"{winner}_picks": "|".join(f"{p['creator_id']}:{p['posts']}" for p in w_plan.get("picks", [])),
                "greedy_picks": "|".join(f"{p['creator_id']}:{p['posts']}" for p in g_plan.get("picks", [])),
            })

    pd.DataFrame(flat_rows).to_csv(EXP_DIR / "phase3_new_creators_runs.csv", index=False, encoding="utf-8")

    w_sum = p1.summarize_against_greedy(runs, winner)
    f_sum = p1.summarize_against_greedy(runs, "baseline_full_ref")

    # Strict pass/fail evaluation on BOTH cutoff-aggregated (n=5) and run-level (n=15)
    pass_cutoffs = w_sum["cutoff_wins_of_5"] >= 4
    pass_med_cutoff = w_sum["cutoff_median_ratio"] >= 1.05
    pass_worst_cutoff = w_sum["cutoff_worst_ratio"] >= 0.85
    overall_pass_cutoff_level = bool(pass_cutoffs and pass_med_cutoff and pass_worst_cutoff)

    pass_med_15 = w_sum["median_ratio_15"] >= 1.05
    pass_worst_15 = w_sum["worst_ratio_15"] >= 0.85
    overall_pass_run_level = bool(pass_cutoffs and pass_med_15 and pass_worst_15)

    out = {
        "runtime_seconds": round(time.perf_counter() - t0, 2),
        "frozen_winner": winner,
        "new_creators_count": int(len(new_creators)),
        "new_pre_cutoff_posts": int(len(new_posts)),
        "winner_on_new_creators": w_sum,
        "baseline_full_ref_context_only": f_sum,
        "pass_check_cutoff_level": {
            "beats_greedy_4_of_5": pass_cutoffs,
            "cutoff_median_ratio_ge_1_05": pass_med_cutoff,
            "cutoff_worst_ratio_ge_0_85": pass_worst_cutoff,
            "OVERALL": "PASS" if overall_pass_cutoff_level else "FAIL",
        },
        "pass_check_run_level_15": {
            "beats_greedy_4_of_5": pass_cutoffs,
            "run_median_ratio_ge_1_05": pass_med_15,
            "run_worst_ratio_ge_0_85": pass_worst_15,
            "OVERALL": "PASS" if overall_pass_run_level else "FAIL",
        },
        "post_cqr_per_cutoff": [
            {
                "cutoff": b["cutoff"],
                "end": b["end"],
                **b["counts"],
                "post_cov_pct": b["post_cqr_stats"]["coverage_pct"],
                "post_med_width_ratio": b["post_cqr_stats"]["median_width_ratio"],
                "post_log_mae": b["post_cqr_stats"]["log_mae"],
                "post_bmed_log_mae": b["post_cqr_stats"]["baseline_med"]["log_mae"],
            }
            for b in bundles
        ],
    }

    with open(EXP_DIR / "phase3_results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

    print(f"\n=== PHASE 3 ONE-SHOT VERDICT ({winner} vs Greedy on 60 NEW creators) ===")
    print(f"Cutoff wins      : {w_sum['cutoff_wins_of_5']} / 5 (need >= 4)")
    print(f"Cutoff ratios    : median={w_sum['cutoff_median_ratio']:.4f}x | worst={w_sum['cutoff_worst_ratio']:.4f}x")
    print(f"Run-level (n=15) : W/T/L={w_sum['wins_15']}/{w_sum['ties_15']}/{w_sum['losses_15']} | median={w_sum['median_ratio_15']:.4f}x | worst={w_sum['worst_ratio_15']:.4f}x ({w_sum['worst_case']})")
    print(f"VERDICT (cutoff) : {out['pass_check_cutoff_level']['OVERALL']}")
    print(f"VERDICT (run-15) : {out['pass_check_run_level_15']['OVERALL']}")
    print(f"(Context ref — current Full System): cutoff_wins={f_sum['cutoff_wins_of_5']}/5 | W/T/L(15)={f_sum['wins_15']}/{f_sum['ties_15']}/{f_sum['losses_15']} | med15={f_sum['median_ratio_15']:.4f}x | worst15={f_sum['worst_ratio_15']:.4f}x")


if __name__ == "__main__":
    main()
