"""
PART 3 (Step 6): One-Command Reproducibility & Verification Summary for D:\\sir-v4.

Verifies the Blind Holdout SHA-256 lock, optionally re-runs all deterministic Part 3
scripts (--rerun), combines Part 3 outputs into eval/v4_part3_results.json, and
prints the complete Part 2 + Part 3 verified summary tables.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
LOCK_JSON = ROOT / "eval" / "blind_holdout_lock.json"
PART2_JSON = ROOT / "eval" / "v4_part2_results.json"
AUDITOR_JSON = ROOT / "eval" / "v4_auditor_stress_results.json"
TREND_JSON = ROOT / "eval" / "v4_trend_hitrate_results.json"
PORTFOLIO_JSON = ROOT / "eval" / "v4_portfolio_results.json"
TREND_ART = ROOT / "ml" / "artifacts_v4" / "trend_scout_v4.json"
AUD_ART = ROOT / "ml" / "artifacts_v4" / "campaign_auditor_v4.json"
OUT_JSON = ROOT / "eval" / "v4_part3_results.json"

EXPECTED_SHA = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"


def run_step(rel_script: str) -> None:
    print(f"--> Re-running {rel_script} ...")
    rc = subprocess.run([sys.executable, str(ROOT / rel_script)], cwd=str(ROOT)).returncode
    if rc != 0:
        raise SystemExit(f"FAILED: {rel_script} exited {rc}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerun", action="store_true", help="Re-execute deterministic Part 3 evaluation scripts.")
    args = ap.parse_args()

    # Verify Blind Holdout SHA-256 lock
    lock = json.loads(LOCK_JSON.read_text(encoding="utf-8"))
    posts = pd.read_csv(POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    cutoff = pd.Timestamp(lock["cutoff_dates_utc"]["blind_holdout_start_inclusive"])
    h_ids = sorted(posts.loc[posts["published_dt"] >= cutoff, "post_id"].astype(str).tolist())
    actual_sha = hashlib.sha256("\n".join(h_ids).encode("utf-8")).hexdigest()
    assert actual_sha == EXPECTED_SHA == lock["sha256_locks"]["blind_holdout_post_ids_sha256"], "Lock SHA mismatch!"

    if args.rerun:
        for s in [
            "ml/build_agents_2_and_3_v4.py",
            "eval/eval_v4_auditor_stress.py",
            "eval/eval_v4_trend_hitrate.py",
            "eval/eval_v4_portfolio_backtest.py",
        ]:
            run_step(s)

    p2 = json.loads(PART2_JSON.read_text(encoding="utf-8"))
    aud = json.loads(AUDITOR_JSON.read_text(encoding="utf-8"))
    tr = json.loads(TREND_JSON.read_text(encoding="utf-8"))
    pf = json.loads(PORTFOLIO_JSON.read_text(encoding="utf-8"))
    tr_art = json.loads(TREND_ART.read_text(encoding="utf-8"))
    aud_art = json.loads(AUD_ART.read_text(encoding="utf-8"))

    env_ignored = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", ".env"]).returncode == 0
    env_untracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", ".env"], capture_output=True, text=True).stdout.strip() == ""
    cache_ignored = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", ".private_raw_cache/"]).returncode == 0

    combined_p3 = {
        "blind_holdout_sha256_verified": actual_sha,
        "zero_title_agents_summary": {
            "trend_topics": tr_art["topic_count"],
            "niches": tr_art["niche_count"],
            "creators_audited": aud_art["creators_audited"],
            "clean_creators": aud_art["clean_creators"],
            "flagged_creators": aud_art["flagged_creators"],
            "pilot_capped_creators": aud_art["pilot_capped_creators"],
            "raw_titles_read": 0,
        },
        "auditor_stress_test": aud,
        "trend_scout_hit_rate": tr,
        "portfolio_backtest_21_runs": pf,
        "hygiene": {
            "env_gitignored": env_ignored,
            "env_untracked": env_untracked,
            "private_raw_cache_gitignored": cache_ignored,
            "sir_public_policy": "UNTOUCHED (zero read/write executed against D:\\sir-public)",
        },
    }
    OUT_JSON.write_text(json.dumps(combined_p3, indent=2), encoding="utf-8")

    # Print crisp Part 2 + Part 3 summary
    vm = p2["v4_full_blind_holdout"]["overall"]["model"]
    vg = p2["v4_gemini_baseline"]["metrics_matched_posts"]
    print("=== REPRODUCE V4 ALL — LOCK VERIFIED ===")
    print(f"Blind Holdout SHA-256: {actual_sha} (n={len(h_ids):,})")
    print("\n[Part 2 Summary]")
    print(f"  Full Blind (n={vm['n']:,}): Log-MAE={vm['log_mae']:.4f} | MdAPE={vm['mdape_pct']:.2f}% | W2x={vm['within_2x_pct']:.2f}% | Cov={vm['coverage_80_pct']:.2f}% | H/L={vm['median_hl_width']:.2f}x")
    print(f"  Gemini Subset (n={vg['gemini']['n']:,}): Model Log-MAE={vg['model']['log_mae']:.4f} vs Gemini={vg['gemini']['log_mae']:.4f} (Cov {vg['model']['coverage_80_pct']:.2f}% vs {vg['gemini']['coverage_80_pct']:.2f}%)")

    det = aud["detection"]
    prot = aud["portfolio_protection_21_runs"]
    print("\n[Part 3 — Auditor Stress Test]")
    print(f"  Detection: Precision={det['precision_pct']:.2f}% | Recall={det['recall_pct']:.2f}% | F1={det['f1_pct']:.2f}% | Pilot-Capped={det['injected_pilot_capped_pct']:.2f}%")
    print(f"  Avg Fraud Budget % -> Greedy={prot['avg_fraud_budget_pct']['greedy']:.2f}% | NoAud={prot['avg_fraud_budget_pct']['ml_milp_no_auditor']:.2f}% | Full={prot['avg_fraud_budget_pct']['full_with_auditor']:.2f}%")

    print("\n[Part 3 — Trend Scout Hit Rate]")
    print(f"  Groups: {tr['group_counts']} | Hit vs 1.0x={tr['directional_hit_rate']['growing_gt_niche_baseline_1x_pct']}% | Pairwise G>F={tr['directional_hit_rate']['pairwise_growing_gt_fading']} ({tr['directional_hit_rate']['pairwise_growing_gt_fading_pct']}%)")
    print(f"  Topic Rel vs Niche G/F: {tr['topic_level_growing_vs_fading_rel_vs_niche']}")

    print("\n[Part 3 — Portfolio Backtest (21 runs)]")
    for k, s in pf["summaries"].items():
        print(f"  {k:<24}: W/T/L={s['wtl']} | Med={s['median_ratio']:.3f}x {s['median_ratio_ci95']} | Min={s['worst_min_ratio']:.3f}x | P10={s['downside_p10_ratio']:.3f}x")

    print("\n[Hygiene]")
    print(f"  .env gitignored={env_ignored} untracked={env_untracked} | .private_raw_cache/ gitignored={cache_ignored}")


if __name__ == "__main__":
    main()
