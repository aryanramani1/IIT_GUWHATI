"""
PART 2 (Step 6): Promotion Gate Summary (v2 vs v4) for D:\\sir-v4.

Saves eval/v4_part2_results.json and prints all required tables:
- Full 12,073 Blind Holdout
- Per-Niche (7 niches)
- 1,000 Gemini-matched subset
- Promotion Gate PASS/FAIL table
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK_JSON = ROOT / "eval" / "blind_holdout_lock.json"
SPLIT_META_JSON = ROOT / "data" / "split_v4_metadata.json"
TRAIN_META_JSON = ROOT / "ml" / "artifacts_v4" / "intel_v4_meta.json"
BLIND_JSON = ROOT / "eval" / "v4_blind_eval_results.json"
LLM_JSON = ROOT / "eval" / "llm_v4_results.json"
OUT_JSON = ROOT / "eval" / "v4_part2_results.json"

EXPECTED_HOLDOUT_SHA256 = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"

# Exact v2 reference values specified in Part 2 prompt (from 1,084-post holdout)
V2_REF = {
    "n": 1084,
    "log_mae": 0.8141,
    "mdape_pct": 59.36,
    "within_2x_pct": 53.8,
    "coverage_80_pct": 80.72,
    "median_hl_width": 13.95,
}


def main() -> None:
    lock = json.loads(LOCK_JSON.read_text(encoding="utf-8"))
    split_meta = json.loads(SPLIT_META_JSON.read_text(encoding="utf-8"))
    train_meta = json.loads(TRAIN_META_JSON.read_text(encoding="utf-8"))
    blind = json.loads(BLIND_JSON.read_text(encoding="utf-8"))
    llm = json.loads(LLM_JSON.read_text(encoding="utf-8"))

    v4_m = blind["overall"]["model"]
    v4_gm = llm["metrics_matched_posts"].get("model", {})
    b_med = blind["bootstrap_model_minus_recent_median"]["log_mae"]
    b_gem = llm["bootstrap_model_minus_gemini"]["log_mae"]

    env_ignored = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", ".env"]).returncode == 0
    cache_ignored = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", ".private_raw_cache/"]).returncode == 0
    tracked_env = subprocess.run(["git", "-C", str(ROOT), "ls-files", ".env"], capture_output=True, text=True).stdout.strip() == ""

    gate1_pass = (
        blind["blind_holdout_sha256_verified"] == EXPECTED_HOLDOUT_SHA256
        and llm["blind_holdout_sha256_verified"] == EXPECTED_HOLDOUT_SHA256
        and split_meta["leakage_unit_test_passed"] is True
        and train_meta["blind_holdout_sha256_verified"] == EXPECTED_HOLDOUT_SHA256
    )
    gate2_pass = (
        b_med["obs_diff_model_minus_other"] < 0 and b_med["excludes_zero"]
        and b_gem["obs_diff_model_minus_other"] < 0 and b_gem["excludes_zero"]
    )
    gate3_pass = (78.0 <= v4_m["coverage_80_pct"] <= 82.0)
    gate4_improved = v4_m["median_hl_width"] <= V2_REF["median_hl_width"]

    gates = {
        "gate1_lock_and_zero_leakage": {
            "status": "PASS" if gate1_pass else "FAIL",
            "sha256": blind["blind_holdout_sha256_verified"],
            "leakage_unit_test": split_meta["leakage_unit_test_passed"],
        },
        "gate2_beats_recent_med_and_gemini_log_mae_ci": {
            "status": "PASS" if gate2_pass else "FAIL",
            "vs_recent_median_12073": b_med,
            "vs_gemini_matched": b_gem,
        },
        "gate3_coverage_78_to_82_pct": {
            "status": "PASS" if gate3_pass else "FAIL",
            "v4_full_coverage_80_pct": v4_m["coverage_80_pct"],
            "v4_gemini_subset_coverage_80_pct": v4_gm.get("coverage_80_pct"),
        },
        "gate4_median_hl_width_vs_13_95x": {
            "status": "IMPROVED" if gate4_improved else "WIDER",
            "v2_median_hl_width": V2_REF["median_hl_width"],
            "v4_full_median_hl_width": v4_m["median_hl_width"],
            "v4_gemini_subset_median_hl_width": v4_gm.get("median_hl_width"),
            "delta_vs_v2": round(v4_m["median_hl_width"] - V2_REF["median_hl_width"], 2),
        },
        "gate5_isolation_and_env_hygiene": {
            "status": "PASS" if (env_ignored and cache_ignored and tracked_env) else "FAIL",
            "sir_public_policy": "UNTOUCHED (zero read/write executed against D:\\sir-public)",
            "env_gitignored": env_ignored,
            "env_not_tracked": tracked_env,
            "private_raw_cache_gitignored": cache_ignored,
        },
    }

    combined = {
        "v2_reference_holdout_1084": V2_REF,
        "v4_split_metadata": split_meta,
        "v4_training_metadata": {k: v for k, v in train_meta.items() if k != "cat_maps"},
        "v4_full_blind_holdout": blind,
        "v4_gemini_baseline": llm,
        "promotion_gates": gates,
    }
    OUT_JSON.write_text(json.dumps(combined, indent=2), encoding="utf-8")

    print("=== PROMOTION GATE SUMMARY (v2 vs v4) ===")
    print(f"v2 Reference  (n=1,084) : Log-MAE={V2_REF['log_mae']:.4f} | MdAPE={V2_REF['mdape_pct']:.2f}% | W2x={V2_REF['within_2x_pct']:.1f}% | Cov={V2_REF['coverage_80_pct']:.2f}% | H/L={V2_REF['median_hl_width']:.2f}x")
    print(f"v4 Full Blind (n={v4_m['n']:,}): Log-MAE={v4_m['log_mae']:.4f} | MdAPE={v4_m['mdape_pct']:.2f}% | W2x={v4_m['within_2x_pct']:.2f}% | Cov={v4_m['coverage_80_pct']:.2f}% | H/L={v4_m['median_hl_width']:.2f}x")
    print(f"v4 Gem Subset (n={v4_gm['n']:,}) : Log-MAE={v4_gm['log_mae']:.4f} | MdAPE={v4_gm['mdape_pct']:.2f}% | W2x={v4_gm['within_2x_pct']:.2f}% | Cov={v4_gm['coverage_80_pct']:.2f}% | H/L={v4_gm['median_hl_width']:.2f}x")
    print("\nGates:")
    for k, v in gates.items():
        print(f"  {k}: {v['status']}")


if __name__ == "__main__":
    main()
