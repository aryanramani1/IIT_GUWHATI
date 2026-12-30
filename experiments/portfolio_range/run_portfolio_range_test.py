"""
Pre-registered reliability test for Spend It Right's 80% PORTFOLIO range (Monte Carlo P10-P90).

Scope:
- Writes outputs strictly inside D:\\spend-it-right\\experiments\\portfolio_range\\.
- Does NOT modify backend\\, ml\\, data\\, scripts\\, frontend\\, web-ui\\, eval\\, or existing experiments\\ files.
- Hard-guards against loading any post >= 2026-10-25 (holdout never touched).

Design (fixed before running; NO tuning after seeing results):
- 5 pre-cutoff rolling windows (28-30 days each):
  2026-06-05..2026-07-03, 2026-07-03..2026-07-31, 2026-07-31..2026-08-28,
  2026-08-28..2026-09-25, 2026-09-25..2026-10-25
- 2 creator sets:
  - set55: data/creators_anonymized.csv + data/posts_anonymized.csv (original 55 creators)
  - set60: experiments/new_creators_anonymized.csv + experiments/new_posts_anonymized.csv (fresh 60 creators)
- Budgets: [600_000, 1_000_000, 1_500_000] INR, max_budget_share=0.40, max_posts_per_creator=2,
  same simulated prices bf.simulate_creator_price_inr(subs), strict pre-cutoff pool (pre_cutoff_posts >= 3).
- Portfolios per (creator_set, window): 206 total
  - 3 Greedy (1 per budget) via eval.run_evaluation.run_greedy_median_views_per_price
  - 3 Full system (1 per budget) via backend.optimizer.optimize_campaign (risk_aversion=0.35)
  - 200 distinct random feasible portfolios (67 at 6L, 67 at 10L, 66 at 15L) using fixed seeds
- Bands compared (n_sims=2000 for both):
  - MC: backend.optimizer.simulate_portfolio_monte_carlo(picks, n_sims=2000, rho_market=0.25, seed=42) -> [P10, P90]
  - Naive: 2,000-draw empirical bootstrap resampling `posts` view counts with replacement from each picked
    creator's strictly pre-cutoff posts, summing across picks, taking [P10, P90].
- Ground truth (primary, exact repo convention):
  y = sum(posts * median_actual_views_in_window(creator_id)), scoring 0 for silent creators.
- Primary Interval Score (Winkler score, alpha=0.20, lower is better):
  IS(l, u; y) = (u - l) + 10.0 * max(0, l - y) + 10.0 * max(0, y - u)
- Secondary diagnostics (reported separately, do NOT affect pass/fail):
  log1p Winkler score, median Winkler score, first-k realized post views, active-only subset (0 silent picks).
- Fixed Pass Rule:
  For BOTH creator sets (set55 and set60), in at least 4 of 5 windows:
    (70.0 <= mc_coverage_pct <= 90.0) AND (mc_mean_interval_score < naive_mean_interval_score).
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

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import backend.optimizer as opt
import eval.run_evaluation as ev

OUT_DIR = Path(__file__).resolve().parent
OUT_DIR.mkdir(parents=True, exist_ok=True)

HOLDOUT_HARD_STOP = pd.Timestamp("2026-10-25T00:00:00Z")
ROLLING_WINDOWS = [
    ("2026-06-05", "2026-07-03"),
    ("2026-07-03", "2026-07-31"),
    ("2026-07-31", "2026-08-28"),
    ("2026-08-28", "2026-09-25"),
    ("2026-09-25", "2026-10-25"),
]
BUDGETS = [600_000, 1_000_000, 1_500_000]
RANDOM_COUNTS_BY_BUDGET = {600_000: 67, 1_000_000: 67, 1_500_000: 66}  # sum = 200 per window
MAX_BUDGET_SHARE = 0.40
MAX_POSTS_PER_CREATOR = 2
RISK_AVERSION = 0.35
N_SIMS = 2000
ALPHA = 0.20  # 80% prediction interval -> penalty multiplier 2/alpha = 10.0

CREATOR_SETS = [
    {
        "key": "set55",
        "label": "Original 55 creators (C01..C55)",
        "creators_path": ROOT / "data" / "creators_anonymized.csv",
        "posts_path": ROOT / "data" / "posts_anonymized.csv",
    },
    {
        "key": "set60",
        "label": "Fresh 60 creators (N01..N60)",
        "creators_path": ROOT / "experiments" / "new_creators_anonymized.csv",
        "posts_path": ROOT / "experiments" / "new_posts_anonymized.csv",
    },
]


def interval_score(lo: float, hi: float, y: float, alpha: float = ALPHA) -> float:
    pen = 2.0 / alpha
    return float((hi - lo) + pen * max(0.0, lo - y) + pen * max(0.0, y - hi))


def make_pick_dict(row: pd.Series, slots: int, budget_inr: int) -> dict[str, Any]:
    """Match backend.optimizer.optimize_campaign pick scaling identically."""
    unit_price = int(row["simulated_price_inr"])
    cost = int(slots * unit_price)
    return {
        "creator_id": str(row["creator_id"]),
        "posts": int(slots),
        "unit_price_inr": unit_price,
        "total_cost_inr": cost,
        "budget_share_pct": round(cost / max(budget_inr, 1) * 100.0, 1),
        "pred_views_q50": int(round(slots * float(row["pred_views_q50"]))),
        "pred_views_low80": int(round(slots * float(row["pred_views_low80"]))),
        "pred_views_high80": int(round(slots * float(row["pred_views_high80"]))),
    }


def enrich_greedy_picks(raw_picks: list[dict[str, Any]], row_map: dict[str, pd.Series], budget_inr: int) -> list[dict[str, Any]]:
    return [make_pick_dict(row_map[str(p["creator_id"])], int(p["posts"]), budget_inr) for p in raw_picks]


def portfolio_signature(budget_inr: int, picks: list[dict[str, Any]]) -> tuple[int, tuple[tuple[str, int], ...]]:
    return (int(budget_inr), tuple(sorted((str(p["creator_id"]), int(p["posts"])) for p in picks)))


def generate_random_feasible_portfolios(
    engine_df: pd.DataFrame,
    seed: int,
) -> list[tuple[int, list[dict[str, Any]]]]:
    """Generate 200 distinct random feasible portfolios per window (67/67/66 across 6L/10L/15L)."""
    rng = np.random.default_rng(seed)
    prices_all = engine_df["simulated_price_inr"].to_numpy(dtype=float)
    min_price = float(np.min(prices_all))
    all_rows = [engine_df.iloc[i] for i in range(len(engine_df))]

    results: list[tuple[int, list[dict[str, Any]]]] = []
    seen: set[tuple[int, tuple[tuple[str, int], ...]]] = set()

    for budget_inr in BUDGETS:
        target_n = RANDOM_COUNTS_BY_BUDGET[budget_inr]
        cap_inr = max(float(MAX_BUDGET_SHARE * budget_inr), min_price)
        eligible = [
            r for r in all_rows
            if int(r["simulated_price_inr"]) <= cap_inr and int(r["simulated_price_inr"]) <= budget_inr
        ]
        if not eligible:
            raise RuntimeError(f"No eligible creators for budget={budget_inr}, cap={cap_inr}")

        built = 0
        attempts = 0
        while built < target_n and attempts < 15_000:
            attempts += 1
            order = rng.permutation(len(eligible))
            rem = int(budget_inr)
            picks: list[dict[str, Any]] = []
            for idx in order:
                r = eligible[int(idx)]
                pr = int(r["simulated_price_inr"])
                if pr > rem or pr > cap_inr:
                    continue
                max_slots = min(MAX_POSTS_PER_CREATOR, int(cap_inr // pr), int(rem // pr))
                if max_slots <= 0:
                    continue
                slots = int(rng.integers(1, max_slots + 1))
                rem -= slots * pr
                picks.append(make_pick_dict(r, slots, budget_inr))
            if not picks:
                continue
            sig = portfolio_signature(budget_inr, picks)
            if sig in seen:
                continue
            seen.add(sig)
            results.append((budget_inr, picks))
            built += 1

        if built < target_n:
            raise RuntimeError(f"Only generated {built}/{target_n} unique random portfolios for budget={budget_inr}")

    return results


def naive_bootstrap_band(
    picks: list[dict[str, Any]],
    pre_views_map: dict[str, np.ndarray],
    seed: int,
    n_sims: int = N_SIMS,
) -> tuple[float, float, float]:
    """Empirical bootstrap from each picked creator's strictly pre-cutoff posts."""
    rng = np.random.default_rng(seed)
    totals = np.zeros(n_sims, dtype=float)
    for p in picks:
        cid = str(p["creator_id"])
        slots = int(p["posts"])
        hist = pre_views_map[cid]
        if len(hist) == 0:
            continue
        idx = rng.integers(0, len(hist), size=(n_sims, slots))
        totals += hist[idx].sum(axis=1)
    p10, p50, p90 = np.percentile(totals, [10, 50, 90])
    return float(p10), float(p50), float(p90)


def summarize_subset(df: pd.DataFrame) -> dict[str, Any]:
    if len(df) == 0:
        return {"n": 0}
    mc_cov = float(df["mc_covered"].mean() * 100.0)
    nv_cov = float(df["naive_covered"].mean() * 100.0)
    mc_is_mean = float(df["mc_is"].mean())
    nv_is_mean = float(df["naive_is"].mean())
    mc_is_med = float(df["mc_is"].median())
    nv_is_med = float(df["naive_is"].median())
    mc_log_is_mean = float(df["mc_log_is"].mean())
    nv_log_is_mean = float(df["naive_log_is"].mean())
    return {
        "n": int(len(df)),
        "mc_cov_pct": round(mc_cov, 2),
        "naive_cov_pct": round(nv_cov, 2),
        "mc_miss_low_pct": round(float(df["mc_miss_low"].mean() * 100.0), 2),
        "mc_miss_high_pct": round(float(df["mc_miss_high"].mean() * 100.0), 2),
        "naive_miss_low_pct": round(float(df["naive_miss_low"].mean() * 100.0), 2),
        "naive_miss_high_pct": round(float(df["naive_miss_high"].mean() * 100.0), 2),
        "mc_mean_width": round(float(df["mc_width"].mean()), 1),
        "naive_mean_width": round(float(df["naive_width"].mean()), 1),
        "mc_median_width_ratio": round(float(df["mc_width_ratio"].median()), 2),
        "naive_median_width_ratio": round(float(df["naive_width_ratio"].median()), 2),
        "mc_mean_log_width": round(float(df["mc_log_width"].mean()), 4),
        "naive_mean_log_width": round(float(df["naive_log_width"].mean()), 4),
        "mc_mean_is": round(mc_is_mean, 1),
        "naive_mean_is": round(nv_is_mean, 1),
        "mc_is_ratio_vs_naive": round(mc_is_mean / max(nv_is_mean, 1e-9), 4),
        "mc_beats_naive_is": bool(mc_is_mean < nv_is_mean),
        "mc_median_is": round(mc_is_med, 1),
        "naive_median_is": round(nv_is_med, 1),
        "mc_beats_naive_median_is": bool(mc_is_med < nv_is_med),
        "mc_mean_log_is": round(mc_log_is_mean, 4),
        "naive_mean_log_is": round(nv_log_is_mean, 4),
        "mc_beats_naive_log_is": bool(mc_log_is_mean < nv_log_is_mean),
        "silent_portfolio_pct": round(float((df["silent_picks"] > 0).mean() * 100.0), 2),
        "mc_cov_fk_pct": round(float(df["mc_covered_fk"].mean() * 100.0), 2),
        "naive_cov_fk_pct": round(float(df["naive_covered_fk"].mean() * 100.0), 2),
        "mc_mean_is_fk": round(float(df["mc_is_fk"].mean()), 1),
        "naive_mean_is_fk": round(float(df["naive_is_fk"].mean()), 1),
    }


def evaluate_pass_rule(window_rows: list[dict[str, Any]], set_df: pd.DataFrame) -> dict[str, Any]:
    cov_ok_wins = sum(1 for w in window_rows if 70.0 <= w["mc_cov_pct"] <= 90.0)
    is_win_wins = sum(1 for w in window_rows if w["mc_beats_naive_is"])
    both_wins = sum(1 for w in window_rows if (70.0 <= w["mc_cov_pct"] <= 90.0) and w["mc_beats_naive_is"])
    overall_cov = float(set_df["mc_covered"].mean() * 100.0)
    # Secondary (non-verdict) views
    med_is_wins = sum(1 for w in window_rows if w["mc_beats_naive_median_is"])
    log_is_wins = sum(1 for w in window_rows if w["mc_beats_naive_log_is"])
    return {
        "cov_ok_windows_of_5": int(cov_ok_wins),
        "is_win_windows_of_5": int(is_win_wins),
        "both_pass_windows_of_5": int(both_wins),
        "overall_mc_cov_pct": round(overall_cov, 2),
        "overall_naive_cov_pct": round(float(set_df["naive_covered"].mean() * 100.0), 2),
        "SET_PASS_STRICT": bool(both_wins >= 4),
        "SET_PASS_OVERALL_COV_AND_4OF5_IS": bool((70.0 <= overall_cov <= 90.0) and is_win_wins >= 4),
        "secondary_median_is_wins_of_5": int(med_is_wins),
        "secondary_log_is_wins_of_5": int(log_is_wins),
    }


def main() -> None:
    t0 = time.perf_counter()
    print("=== PORTFOLIO 80% RANGE RELIABILITY TEST (PRE-REGISTERED, NO TUNING) ===")
    print(f"Windows: {len(ROLLING_WINDOWS)} | Holdout hard-stop: < {HOLDOUT_HARD_STOP}")
    print(f"Budgets: {BUDGETS} | Cap: {MAX_BUDGET_SHARE:.0%} | Max posts/creator: {MAX_POSTS_PER_CREATOR} | n_sims={N_SIMS}")

    all_portfolio_rows: list[dict[str, Any]] = []
    all_window_rows: list[dict[str, Any]] = []
    set_summaries: dict[str, Any] = {}

    for set_idx, spec in enumerate(CREATOR_SETS):
        s_key = spec["key"]
        creators = pd.read_csv(spec["creators_path"])
        posts = pd.read_csv(spec["posts_path"])
        posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
        # Hard guard: NEVER load holdout rows >= 2026-10-25
        posts = posts[posts["published_dt"] < HOLDOUT_HARD_STOP].copy()
        assert posts["published_dt"].max() < HOLDOUT_HARD_STOP, f"LEAKAGE in {s_key}"
        print(f"\n--- Creator Set: {spec['label']} | pre-2026-10-25 posts={len(posts)} | max={posts['published_dt'].max()} ---")

        set_window_rows: list[dict[str, Any]] = []
        set_portfolio_start = len(all_portfolio_rows)

        for win_idx, (c_start, c_end) in enumerate(ROLLING_WINDOWS):
            cutoff_ts = pd.Timestamp(f"{c_start}T00:00:00Z")
            bundle = ev.refit_cutoff_bundle(posts, creators, c_start, c_end, is_holdout=False)
            engine_df = bundle["engine_df"].reset_index(drop=True)
            actual_map = bundle["actual_map"]
            first_k_map = bundle["first_k_map"]

            # Strictly pre-cutoff empirical post views lookup for naive bootstrap
            pre_posts = posts[posts["published_dt"] < cutoff_ts]
            assert pre_posts["published_dt"].max() < cutoff_ts, "LEAKAGE in pre_posts"
            pre_views_map = {
                str(cid): grp["views"].to_numpy(dtype=float)
                for cid, grp in pre_posts.groupby("creator_id")
            }
            row_map = {str(engine_df.iloc[i]["creator_id"]): engine_df.iloc[i] for i in range(len(engine_df))}

            # Assemble 206 portfolios: 3 Greedy + 3 Full + 200 Random feasible
            portfolios: list[tuple[str, int, list[dict[str, Any]]]] = []
            for budget in BUDGETS:
                gr = ev.run_greedy_median_views_per_price(engine_df, budget_inr=budget, max_budget_share=MAX_BUDGET_SHARE)
                gr_picks = enrich_greedy_picks(gr["picks"], row_map, budget)
                portfolios.append(("greedy", budget, gr_picks))

                fl = opt.optimize_campaign(
                    engine_df, budget_inr=budget, target_niche="all",
                    risk_aversion=RISK_AVERSION, max_budget_share=MAX_BUDGET_SHARE,
                )
                if not fl.get("success"):
                    raise RuntimeError(f"Full system infeasible: {s_key} {c_start} B={budget}: {fl.get('error')}")
                portfolios.append(("full", budget, fl["picks"]))

            rand_seed = 7000 + set_idx * 100 + win_idx * 10
            rand_ports = generate_random_feasible_portfolios(engine_df, seed=rand_seed)
            for budget, r_picks in rand_ports:
                portfolios.append(("random", budget, r_picks))

            assert len(portfolios) == 206, f"Expected 206 portfolios, got {len(portfolios)}"

            win_rows_start = len(all_portfolio_rows)
            for p_idx, (ptype, budget, picks) in enumerate(portfolios):
                y_med = float(ev.eval_picks_views(picks, actual_map))
                y_fk = float(ev.eval_picks_first_k_actual(picks, first_k_map))
                silent_picks = sum(1 for p in picks if str(p["creator_id"]) not in actual_map)
                spent = sum(int(p["total_cost_inr"]) for p in picks)
                n_creators = len(picks)
                n_posts = sum(int(p["posts"]) for p in picks)

                # Verify portfolio feasibility strictly
                cap_inr = max(MAX_BUDGET_SHARE * budget, float(engine_df["simulated_price_inr"].min()))
                assert spent <= budget, f"Budget exceeded: {spent} > {budget}"
                for p in picks:
                    assert 1 <= int(p["posts"]) <= MAX_POSTS_PER_CREATOR
                    assert int(p["total_cost_inr"]) <= cap_inr + 1e-6

                # 1. Existing Monte Carlo P10-P90 band (exact repo defaults)
                mc = opt.simulate_portfolio_monte_carlo(picks, n_sims=N_SIMS, rho_market=0.25, seed=42)
                mc_lo = float(mc["portfolio_p10"])
                mc_p50 = float(mc["portfolio_p50"])
                mc_hi = float(mc["portfolio_p90"])

                # 2. Naive empirical bootstrap P10-P90 band from pre-cutoff posts
                nv_seed = 90_000 + set_idx * 10_000 + win_idx * 1_000 + p_idx
                nv_lo, nv_p50, nv_hi = naive_bootstrap_band(picks, pre_views_map, seed=nv_seed, n_sims=N_SIMS)

                all_portfolio_rows.append({
                    "creator_set": s_key,
                    "cutoff": c_start,
                    "end": c_end,
                    "portfolio_type": ptype,
                    "budget_inr": int(budget),
                    "spent_inr": int(spent),
                    "utilization_pct": round(spent / max(budget, 1) * 100.0, 2),
                    "creators_backed": int(n_creators),
                    "total_posts": int(n_posts),
                    "silent_picks": int(silent_picks),
                    "actual_views": y_med,
                    "actual_first_k_views": y_fk,
                    "mc_p10": round(mc_lo, 1),
                    "mc_p50": round(mc_p50, 1),
                    "mc_p90": round(mc_hi, 1),
                    "mc_covered": int(mc_lo <= y_med <= mc_hi),
                    "mc_miss_low": int(y_med < mc_lo),
                    "mc_miss_high": int(y_med > mc_hi),
                    "mc_width": round(mc_hi - mc_lo, 1),
                    "mc_width_ratio": round((max(mc_hi, 0.0) + 1.0) / (max(mc_lo, 0.0) + 1.0), 4),
                    "mc_log_width": round(float(np.log1p(max(mc_hi, 0.0)) - np.log1p(max(mc_lo, 0.0))), 4),
                    "mc_is": round(interval_score(mc_lo, mc_hi, y_med), 1),
                    "mc_log_is": round(interval_score(float(np.log1p(max(mc_lo, 0.0))), float(np.log1p(max(mc_hi, 0.0))), float(np.log1p(max(y_med, 0.0)))), 4),
                    "mc_covered_fk": int(mc_lo <= y_fk <= mc_hi),
                    "mc_is_fk": round(interval_score(mc_lo, mc_hi, y_fk), 1),
                    "naive_p10": round(nv_lo, 1),
                    "naive_p50": round(nv_p50, 1),
                    "naive_p90": round(nv_hi, 1),
                    "naive_covered": int(nv_lo <= y_med <= nv_hi),
                    "naive_miss_low": int(y_med < nv_lo),
                    "naive_miss_high": int(y_med > nv_hi),
                    "naive_width": round(nv_hi - nv_lo, 1),
                    "naive_width_ratio": round((max(nv_hi, 0.0) + 1.0) / (max(nv_lo, 0.0) + 1.0), 4),
                    "naive_log_width": round(float(np.log1p(max(nv_hi, 0.0)) - np.log1p(max(nv_lo, 0.0))), 4),
                    "naive_is": round(interval_score(nv_lo, nv_hi, y_med), 1),
                    "naive_log_is": round(interval_score(float(np.log1p(max(nv_lo, 0.0))), float(np.log1p(max(nv_hi, 0.0))), float(np.log1p(max(y_med, 0.0)))), 4),
                    "naive_covered_fk": int(nv_lo <= y_fk <= nv_hi),
                    "naive_is_fk": round(interval_score(nv_lo, nv_hi, y_fk), 1),
                    "picks": "|".join(f"{p['creator_id']}:{p['posts']}" for p in picks),
                })

            win_df = pd.DataFrame(all_portfolio_rows[win_rows_start:])
            w_all = summarize_subset(win_df)
            cov_ok = 70.0 <= w_all["mc_cov_pct"] <= 90.0
            is_win = w_all["mc_beats_naive_is"]
            win_rec = {
                "creator_set": s_key,
                "cutoff": c_start,
                "end": c_end,
                "eligible_creators": int(bundle["counts"]["eligible_creators"]),
                "active_test_creators": int(bundle["counts"]["active_test_creators"]),
                "silent_creators": int(bundle["counts"]["silent_creators"]),
                "post_cqr_cov_pct": bundle["post_cqr_stats"]["coverage_pct"],
                "post_cqr_width_ratio": bundle["post_cqr_stats"]["median_width_ratio"],
                "creator_cqr_cov_pct": bundle["creator_cqr_stats"]["coverage_pct"],
                "creator_cqr_width_ratio": bundle["creator_cqr_stats"]["median_width_ratio"],
                "random_mean_util_pct": round(float(win_df[win_df["portfolio_type"] == "random"]["utilization_pct"].mean()), 2),
                **w_all,
                "cov_in_70_90": bool(cov_ok),
                "window_pass": bool(cov_ok and is_win),
                "by_type": {
                    t: summarize_subset(win_df[win_df["portfolio_type"] == t])
                    for t in ("greedy", "full", "random")
                },
                "active_only": summarize_subset(win_df[win_df["silent_picks"] == 0]),
            }
            all_window_rows.append(win_rec)
            set_window_rows.append(win_rec)

            print(
                f"  {c_start}..{c_end} | elig={win_rec['eligible_creators']} silent={win_rec['silent_creators']} | "
                f"MC cov={win_rec['mc_cov_pct']:5.1f}% (wR={win_rec['mc_median_width_ratio']:5.2f}x, IS={win_rec['mc_mean_is']:,.0f}) | "
                f"Naive cov={win_rec['naive_cov_pct']:5.1f}% (wR={win_rec['naive_median_width_ratio']:5.2f}x, IS={win_rec['naive_mean_is']:,.0f}) | "
                f"covOK={cov_ok} ISwin={is_win} PASS={win_rec['window_pass']}"
            )

        set_df = pd.DataFrame(all_portfolio_rows[set_portfolio_start:])
        pass_info = evaluate_pass_rule(set_window_rows, set_df)
        set_summaries[s_key] = {
            "label": spec["label"],
            "pass_rule": pass_info,
            "overall_all_206x5": summarize_subset(set_df),
            "overall_by_type": {
                t: summarize_subset(set_df[set_df["portfolio_type"] == t])
                for t in ("greedy", "full", "random")
            },
            "overall_active_only": summarize_subset(set_df[set_df["silent_picks"] == 0]),
            "overall_by_budget": {
                f"{b // 100_000}L": summarize_subset(set_df[set_df["budget_inr"] == b])
                for b in BUDGETS
            },
            "windows": set_window_rows,
        }
        print(
            f"  => {s_key} SUMMARY: covOK={pass_info['cov_ok_windows_of_5']}/5 | ISwin={pass_info['is_win_windows_of_5']}/5 | "
            f"BOTH={pass_info['both_pass_windows_of_5']}/5 | overall_MC_cov={pass_info['overall_mc_cov_pct']:.2f}% | "
            f"VERDICT={'PASS' if pass_info['SET_PASS_STRICT'] else 'FAIL'}"
        )

    # Save flat CSVs
    port_df = pd.DataFrame(all_portfolio_rows)
    port_df.to_csv(OUT_DIR / "portfolio_range_per_portfolio.csv", index=False, encoding="utf-8")

    flat_win_rows = [
        {k: v for k, v in w.items() if k not in ("by_type", "active_only")}
        for w in all_window_rows
    ]
    pd.DataFrame(flat_win_rows).to_csv(OUT_DIR / "portfolio_range_per_window.csv", index=False, encoding="utf-8")

    overall_pass_strict = bool(
        set_summaries["set55"]["pass_rule"]["SET_PASS_STRICT"]
        and set_summaries["set60"]["pass_rule"]["SET_PASS_STRICT"]
    )
    overall_pass_alt = bool(
        set_summaries["set55"]["pass_rule"]["SET_PASS_OVERALL_COV_AND_4OF5_IS"]
        and set_summaries["set60"]["pass_rule"]["SET_PASS_OVERALL_COV_AND_4OF5_IS"]
    )

    payload = {
        "runtime_seconds": round(time.perf_counter() - t0, 2),
        "design": {
            "windows": [list(w) for w in ROLLING_WINDOWS],
            "holdout_excluded_gte": "2026-10-25T00:00:00Z",
            "budgets_inr": BUDGETS,
            "random_counts_by_budget": RANDOM_COUNTS_BY_BUDGET,
            "max_budget_share": MAX_BUDGET_SHARE,
            "max_posts_per_creator": MAX_POSTS_PER_CREATOR,
            "risk_aversion_full_system": RISK_AVERSION,
            "n_sims": N_SIMS,
            "mc_params": {"rho_market": 0.25, "seed": 42, "source": "backend.optimizer.simulate_portfolio_monte_carlo"},
            "naive_params": {"method": "empirical bootstrap resampling `posts` views with replacement from strictly pre-cutoff posts", "n_sims": N_SIMS},
            "ground_truth_primary": "sum(posts * median_actual_views_in_window), silent creator = 0",
            "interval_score_formula": "(hi - lo) + 10 * max(0, lo - y) + 10 * max(0, y - hi) [alpha=0.20, lower is better]",
            "pass_rule": "For BOTH set55 and set60: at least 4 of 5 windows satisfy (70.0 <= mc_cov_pct <= 90.0) AND (mc_mean_is < naive_mean_is).",
        },
        "overall_verdict": {
            "STRICT_VERDICT": "PASS" if overall_pass_strict else "FAIL",
            "OVERALL_COV_PLUS_4OF5_IS_VERDICT": "PASS" if overall_pass_alt else "FAIL",
            "set55_strict": "PASS" if set_summaries["set55"]["pass_rule"]["SET_PASS_STRICT"] else "FAIL",
            "set60_strict": "PASS" if set_summaries["set60"]["pass_rule"]["SET_PASS_STRICT"] else "FAIL",
        },
        "creator_sets": set_summaries,
    }
    with open(OUT_DIR / "portfolio_range_results.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print("\n=== FINAL VERDICT ===")
    print(f"set55 STRICT : {payload['overall_verdict']['set55_strict']}")
    print(f"set60 STRICT : {payload['overall_verdict']['set60_strict']}")
    print(f"OVERALL      : {payload['overall_verdict']['STRICT_VERDICT']}")
    print(f"Runtime      : {payload['runtime_seconds']}s | Outputs saved to {OUT_DIR}")


if __name__ == "__main__":
    main()
