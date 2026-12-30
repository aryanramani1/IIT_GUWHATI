"""
Phase 1: Test ONLY Variants A, B, C, D vs Greedy on the 5 pre-cutoff rolling windows.
Strictly NEVER touches >= 2026-10-25 holdout data for selection.
Does NOT edit any file outside D:\\spend-it-right\\experiments\\.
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
from scipy.optimize import Bounds, LinearConstraint, milp

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import backend.optimizer as opt
import eval.run_evaluation as ev

EXP_DIR = ROOT / "experiments"
EXP_DIR.mkdir(parents=True, exist_ok=True)

BUDGETS = [600_000, 1_000_000, 1_500_000]
CAP = 0.40
BASE_RISK = 0.35
ROLLING_CUTOFFS = [
    ("2026-06-05", "2026-07-03"),
    ("2026-07-03", "2026-07-31"),
    ("2026-07-31", "2026-08-28"),
    ("2026-08-28", "2026-09-25"),
    ("2026-09-25", "2026-10-25"),
]
HOLDOUT_HARD_STOP = pd.Timestamp("2026-10-25T00:00:00Z")
Z_80 = 1.28155


def optimize_variant_c_caps_only(
    creators_df: pd.DataFrame,
    budget_inr: int,
    max_budget_share: float = CAP,
    risk_aversion: float = BASE_RISK,
    max_posts_per_creator: int = 2,
    second_post_overlap_factor: float = 0.78,
) -> dict[str, Any]:
    """
    Variant C: keep Agent 2/3 flags & pilot caps via opt.resolve_agent_conflict(r),
    but remove trend_multiplier and trust_factor from the objective view score.
    """
    df = creators_df.copy().reset_index(drop=True)
    n = len(df)
    if n == 0 or budget_inr <= 0:
        return {"success": False, "error": "No eligible creators"}

    prices = df["simulated_price_inr"].to_numpy(dtype=float)
    cap_inr = max(float(max_budget_share * budget_inr), float(np.min(prices)))

    c_obj = np.zeros(2 * n, dtype=float)
    lb = np.zeros(2 * n, dtype=float)
    ub = np.zeros(2 * n, dtype=float)

    for i, r in df.iterrows():
        price = float(r["simulated_price_inr"])
        v50 = float(r["pred_views_q50"])
        vlo = float(r["pred_views_low80"])

        # NO trend_multiplier, NO trust_factor in objective value (niche_fit=1.0 for target_niche="all")
        u_i = (1.0 - risk_aversion) * v50 + risk_aversion * vlo
        c_obj[i] = -u_i
        c_obj[n + i] = -(u_i * second_post_overlap_factor)

        # Agent flags & caps STILL enforced identically via imported resolve_agent_conflict
        conf = opt.resolve_agent_conflict(r)
        if price > budget_inr or price > cap_inr:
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
    rhs = np.zeros(1 + n, dtype=float)
    rhs[0] = float(budget_inr)

    res = milp(
        c=c_obj,
        integrality=np.ones(2 * n, dtype=int),
        bounds=Bounds(lb=lb, ub=ub),
        constraints=LinearConstraint(A, -np.inf, rhs),
    )
    if not res.success or res.x is None:
        return {"success": False, "error": str(res.message)}

    sol = np.round(res.x).astype(int)
    picks = []
    spent = 0
    for i in range(n):
        slots = int(sol[i] + sol[n + i])
        if slots <= 0:
            continue
        r = df.iloc[i]
        cost = int(slots * r["simulated_price_inr"])
        spent += cost
        picks.append({"creator_id": str(r["creator_id"]), "posts": slots, "cost_inr": cost})
    return {"success": True, "picks": picks, "spent_inr": spent, "creators_backed": len(picks)}


def make_variant_df(pool_df: pd.DataFrame, variant: str) -> pd.DataFrame:
    df = pool_df.copy()
    if variant == "A_expected_mean":
        q50 = np.maximum(df["pred_views_q50"].to_numpy(dtype=float), 1.0)
        lo = np.maximum(df["pred_views_low80"].to_numpy(dtype=float), 1.0)
        hi = np.maximum(df["pred_views_high80"].to_numpy(dtype=float), q50 + 1.0)
        mu = np.log(q50)
        raw_sigma = (np.log(hi) - np.log(lo)) / (2.0 * Z_80)
        # Same sigma clip as backend/optimizer.py simulate_portfolio_monte_carlo
        sigma = np.clip(raw_sigma, 0.12, 1.45)
        mean_views = np.exp(np.clip(mu + 0.5 * (sigma ** 2), 0.0, 22.0))
        # Replace q50 used in objective with log-normal expected (mean) views; keep low80 unchanged
        df["pred_views_q50"] = mean_views
        return df
    if variant == "B_blend_50_50":
        q50 = np.maximum(df["pred_views_q50"].to_numpy(dtype=float), 1.0)
        med = np.maximum(df["pre_cutoff_median_views"].to_numpy(dtype=float), 0.0)
        blended = 0.5 * q50 + 0.5 * med
        scale = blended / q50
        df["pred_views_q50"] = blended
        df["pred_views_low80"] = df["pred_views_low80"].to_numpy(dtype=float) * scale
        df["pred_views_high80"] = df["pred_views_high80"].to_numpy(dtype=float) * scale
        return df
    return df


def run_variant_plan(pool_df: pd.DataFrame, variant: str, budget_inr: int) -> dict[str, Any]:
    if variant == "greedy":
        return ev.run_greedy_median_views_per_price(pool_df, budget_inr=budget_inr, max_budget_share=CAP)
    if variant == "C_caps_only_no_mult":
        return optimize_variant_c_caps_only(pool_df, budget_inr=budget_inr, max_budget_share=CAP, risk_aversion=BASE_RISK)
    if variant == "D_risk_zero":
        return opt.optimize_campaign(pool_df, budget_inr=budget_inr, target_niche="all", risk_aversion=0.0, max_budget_share=CAP)
    vdf = make_variant_df(pool_df, variant)
    return opt.optimize_campaign(vdf, budget_inr=budget_inr, target_niche="all", risk_aversion=BASE_RISK, max_budget_share=CAP)


def summarize_against_greedy(runs: list[dict[str, Any]], variant: str) -> dict[str, Any]:
    ratios_15: list[float] = []
    wins_15 = ties_15 = losses_15 = 0
    cases: list[tuple[float, str]] = []
    per_cutoff: dict[str, dict[str, Any]] = {}

    for cutoff, _ in ROLLING_CUTOFFS:
        sub = [r for r in runs if r["cutoff"] == cutoff]
        tot_v = sum(r["views"][variant] for r in sub)
        tot_g = sum(r["views"]["greedy"] for r in sub)
        c_ratio = tot_v / max(tot_g, 1)
        per_cutoff[cutoff] = {
            "variant_total_views": int(tot_v),
            "greedy_total_views": int(tot_g),
            "cutoff_ratio": round(float(c_ratio), 4),
            "beats_greedy": bool(tot_v > tot_g),
        }
        for r in sub:
            vv = r["views"][variant]
            vg = r["views"]["greedy"]
            rat = vv / max(vg, 1)
            ratios_15.append(rat)
            cases.append((rat, f"{r['cutoff']}|B={r['budget_inr']//100000}L"))
            if vv > vg:
                wins_15 += 1
            elif vv < vg:
                losses_15 += 1
            else:
                ties_15 += 1

    cases.sort(key=lambda x: x[0])
    cutoff_wins = sum(1 for c in per_cutoff.values() if c["beats_greedy"])
    cutoff_ratios = [c["cutoff_ratio"] for c in per_cutoff.values()]
    med_15 = float(np.median(ratios_15))
    worst_15 = float(cases[0][0])
    passes_pre = bool(cutoff_wins >= 4 and med_15 >= 1.05 and worst_15 >= 0.85)

    return {
        "variant": variant,
        "cutoff_wins_of_5": cutoff_wins,
        "cutoff_median_ratio": round(float(np.median(cutoff_ratios)), 4),
        "cutoff_worst_ratio": round(float(min(cutoff_ratios)), 4),
        "wins_15": wins_15,
        "ties_15": ties_15,
        "losses_15": losses_15,
        "median_ratio_15": round(med_15, 4),
        "mean_ratio_15": round(float(np.mean(ratios_15)), 4),
        "worst_ratio_15": round(worst_15, 4),
        "worst_case": cases[0][1],
        "best_ratio_15": round(float(cases[-1][0]), 4),
        "best_case": cases[-1][1],
        "meets_bar_on_selection": passes_pre,
        "per_cutoff": per_cutoff,
    }


def main() -> None:
    t0 = time.perf_counter()
    posts = pd.read_csv(ROOT / "data" / "posts_anonymized.csv")
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    # HARD GUARD: never load holdout >= 2026-10-25 in Phase 1!
    posts = posts[posts["published_dt"] < HOLDOUT_HARD_STOP].copy()
    assert posts["published_dt"].max() < HOLDOUT_HARD_STOP, "HOLDOUT VIOLATION!"

    creators = pd.read_csv(ROOT / "data" / "creators_anonymized.csv")
    print(f"Phase 1: loaded {len(posts)} strictly pre-2026-10-25 posts across {creators['creator_id'].nunique()} creators.")
    print(f"Max post date accessible in Phase 1: {posts['published_dt'].max()}")

    bundles = []
    for c_start, c_end in ROLLING_CUTOFFS:
        b = ev.refit_cutoff_bundle(posts, creators, c_start, c_end, is_holdout=False)
        bundles.append(b)
        print(f"  Refit {c_start}..{c_end} | tr={b['counts']['train_rows']} ca={b['counts']['calib_rows']} te={b['counts']['test_post_rows']} | eligible={b['counts']['eligible_creators']}")

    variants = ["A_expected_mean", "B_blend_50_50", "C_caps_only_no_mult", "D_risk_zero"]
    all_eval_names = ["greedy", "baseline_full_ref"] + variants

    runs: list[dict[str, Any]] = []
    flat_rows: list[dict[str, Any]] = []

    for b in bundles:
        pool = b["engine_df"]  # Strict pre-cutoff pool (silent creators = 0 views)
        for budget in BUDGETS:
            views_map: dict[str, int] = {}
            picks_map: dict[str, str] = {}
            for name in all_eval_names:
                if name == "baseline_full_ref":
                    plan = opt.optimize_campaign(pool, budget_inr=budget, target_niche="all", risk_aversion=BASE_RISK, max_budget_share=CAP)
                else:
                    plan = run_variant_plan(pool, name, budget)
                v = ev.eval_picks_views(plan.get("picks", []), b["actual_map"])
                views_map[name] = v
                picks_map[name] = "|".join(f"{p['creator_id']}:{p['posts']}" for p in plan.get("picks", []))

            runs.append({"cutoff": b["cutoff"], "end": b["end"], "budget_inr": budget, "views": views_map, "picks": picks_map})
            row: dict[str, Any] = {"cutoff": b["cutoff"], "budget_inr": budget}
            for name in all_eval_names:
                row[f"{name}_views"] = views_map[name]
                if name != "greedy":
                    row[f"{name}_vs_greedy"] = round(views_map[name] / max(views_map["greedy"], 1), 4)
            flat_rows.append(row)

    pd.DataFrame(flat_rows).to_csv(EXP_DIR / "phase1_runs.csv", index=False, encoding="utf-8")

    summaries = {v: summarize_against_greedy(runs, v) for v in variants}
    ref_summary = summarize_against_greedy(runs, "baseline_full_ref")

    # Pre-registered selection rule (ONLY among A, B, C, D — strictly on 5 pre-cutoff windows):
    # 1) cutoff_wins_of_5, 2) median_ratio_15, 3) worst_ratio_15
    ranked = sorted(
        summaries.values(),
        key=lambda s: (s["cutoff_wins_of_5"], s["median_ratio_15"], s["worst_ratio_15"]),
        reverse=True,
    )
    winner = ranked[0]

    print("\n=== PHASE 1 RESULTS (5 Pre-Cutoff Windows ONLY; 2026-10-25 Holdout NOT LOADED) ===")
    print(f"Reference (current Full System): cutoff_wins={ref_summary['cutoff_wins_of_5']}/5 | W/T/L(15)={ref_summary['wins_15']}/{ref_summary['ties_15']}/{ref_summary['losses_15']} | med={ref_summary['median_ratio_15']:.4f}x | worst={ref_summary['worst_ratio_15']:.4f}x ({ref_summary['worst_case']})")
    for s in ranked:
        print(
            f"  {s['variant']:22s} | cutoff_wins={s['cutoff_wins_of_5']}/5 (c_med={s['cutoff_median_ratio']:.3f}x, c_min={s['cutoff_worst_ratio']:.3f}x) "
            f"| W/T/L(15)={s['wins_15']}/{s['ties_15']}/{s['losses_15']} | med15={s['median_ratio_15']:.4f}x | worst15={s['worst_ratio_15']:.4f}x ({s['worst_case']}) | bar={s['meets_bar_on_selection']}"
        )
    print(f"\nFROZEN WINNER (selected from A/B/C/D only): {winner['variant']}")

    phase1_out = {
        "runtime_seconds": round(time.perf_counter() - t0, 2),
        "holdout_loaded": False,
        "max_post_date_used": str(posts["published_dt"].max()),
        "selection_rule": "Rank A/B/C/D by (cutoff_wins_of_5, median_ratio_15, worst_ratio_15) on 5 pre-cutoff windows only",
        "baseline_full_ref": ref_summary,
        "variants": summaries,
        "ranked_order": [s["variant"] for s in ranked],
        "frozen_winner": winner["variant"],
        "winner_summary": winner,
    }
    with open(EXP_DIR / "phase1_results.json", "w", encoding="utf-8") as f:
        json.dump(phase1_out, f, indent=2)

    frozen_spec = {
        "frozen_variant": winner["variant"],
        "frozen_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "selection_data_max_date": str(posts["published_dt"].max()),
        "holdout_touched": False,
        "definition": {
            "A_expected_mean": "pred_views_q50 replaced by exp(log(q50) + 0.5 * clip((log(hi80)-log(lo80))/(2*1.28155), 0.12, 1.45)^2); low80 unchanged; risk_aversion=0.35; cap=0.40",
            "B_blend_50_50": "blended = 0.5*pred_views_q50 + 0.5*pre_cutoff_median_views; low80/high80 scaled by blended/q50; risk_aversion=0.35; cap=0.40",
            "C_caps_only_no_mult": "resolve_agent_conflict flags & 1-post pilot caps preserved; objective u_i = (1-0.35)*q50 + 0.35*low80 (no trend_multiplier, no trust_factor); cap=0.40",
            "D_risk_zero": "exact opt.optimize_campaign(..., risk_aversion=0.0, max_budget_share=0.40)",
        }[winner["variant"]],
        "budgets_inr": BUDGETS,
        "cap": CAP,
        "roll_cutoffs": ROLLING_CUTOFFS,
        "pass_criteria": "beats Greedy in >= 4 of 5 cutoffs AND median ratio >= 1.05 AND worst ratio >= 0.85",
    }
    with open(EXP_DIR / "frozen_winner.json", "w", encoding="utf-8") as f:
        json.dump(frozen_spec, f, indent=2)
    print(f"Saved experiments/phase1_results.json, experiments/phase1_runs.csv, experiments/frozen_winner.json ({phase1_out['runtime_seconds']}s)")


if __name__ == "__main__":
    main()
