"""
PART 3 (Step 3): Synthetic Fraud / Spike Stress Test for Campaign Auditor (v4).

Uses strictly pre-cutoff data (< 2026-10-29) and clean eligible creators only (seed=42).
Injects 3 realistic attack patterns into 20% of clean creators (stratified by niche):
  1. view_spike_low_eng      : 2 recent posts get 4x-8x fake views; likes/comments stay organic.
  2. bot_comment_distortion  : last 20 posts get 2.5x-4x fake views + crushed like/comment rates.
  3. stealth_gradual_infl    : last 20 posts get 2x-3x fake views + likes/comments scaled 0.75x
                               (adversarial pod-like evasion test).

Measures honestly (ZERO threshold tuning):
  (a) Detection Recall, Precision, F1, % capped to 1-post pilot (trust < 0.80), per-attack recall.
  (b) Portfolio budget protection across Rs 5L / 10L / 20L x 7 niches = 21 runs:
      Greedy vs ML+MILP (no Auditor) vs Full System (with Auditor).
      True organic views remain unchanged for scoring.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.optimizer import optimize_campaign  # noqa: E402
from ml.build_agents_2_and_3_v4 import build_campaign_auditor, verify_lock  # noqa: E402

POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
PROFILES_PATH = ROOT / "ml" / "artifacts_v4" / "creator_profiles_v4.csv"
OUT_JSON = ROOT / "eval" / "v4_auditor_stress_results.json"

SEED = 42
INJECT_FRAC = 0.20
BUDGETS = [500_000, 1_000_000, 2_000_000]
CAP = 0.40


def run_greedy(df: pd.DataFrame, budget_inr: int, cap_share: float = CAP) -> list[dict]:
    min_p = float(df["simulated_price_inr"].min())
    cap_inr = max(float(cap_share * budget_inr), min_p)
    w = df.copy()
    w["score"] = w["inflated_med_views"].astype(float) / np.maximum(w["simulated_price_inr"].astype(float), 1.0)
    rem = budget_inr
    picks = []
    for _, r in w.sort_values(["score", "creator_id"], ascending=[False, True]).iterrows():
        pr = int(r["simulated_price_inr"])
        if pr > cap_inr or pr > rem:
            continue
        slots = min(2, int(cap_inr // pr), int(rem // pr))
        if slots > 0:
            rem -= slots * pr
            picks.append({"creator_id": str(r["creator_id"]), "posts": slots, "cost": slots * pr})
    return picks


def score_picks(picks: list[dict], true_views_map: dict[str, float], fraud_set: set[str], budget_inr: int) -> dict:
    spent = sum(p["cost"] for p in picks)
    fraud_spend = sum(p["cost"] for p in picks if p["creator_id"] in fraud_set)
    true_views = sum(p["posts"] * true_views_map[p["creator_id"]] for p in picks)
    return {
        "spent_inr": int(spent),
        "fraud_spend_inr": int(fraud_spend),
        "fraud_budget_pct": round(fraud_spend / max(budget_inr, 1) * 100.0, 2),
        "fraud_spend_share_pct": round(fraud_spend / max(spent, 1) * 100.0, 2),
        "true_organic_views": int(round(true_views)),
    }


def main() -> None:
    posts = pd.read_csv(POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    _, cutoff_dt = verify_lock(posts)

    pre = posts[posts["published_dt"] < cutoff_dt].copy()
    profiles = pd.read_csv(PROFILES_PATH)

    # Start strictly from CLEAN eligible creators (pre_cutoff_posts >= 3, audit_status == clean)
    clean_profs = profiles[(profiles["pre_cutoff_posts"] >= 3) & (profiles["audit_status"] == "clean")].copy()
    clean_ids = sorted(clean_profs["creator_id"].astype(str).tolist())
    clean_pre = pre[pre["creator_id"].isin(clean_ids)].copy()

    # Compute niche baseline engagement rates for distortion attack
    niche_lr = clean_pre.groupby("niche").apply(lambda g: float((g["likes"] / np.maximum(g["views"], 1.0)).median()), include_groups=False).to_dict()
    niche_cr = clean_pre.groupby("niche").apply(lambda g: float((g["comments"] / np.maximum(g["views"], 1.0)).median()), include_groups=False).to_dict()

    # Stratified 20% creator selection (seed=42)
    rng = np.random.default_rng(SEED)
    injected_ids: list[str] = []
    for niche in sorted(clean_profs["primary_niche"].unique().tolist()):
        n_ids = sorted(clean_profs.loc[clean_profs["primary_niche"] == niche, "creator_id"].astype(str).tolist())
        k = max(1, int(round(len(n_ids) * INJECT_FRAC)))
        chosen = rng.choice(n_ids, size=min(k, len(n_ids)), replace=False).tolist()
        injected_ids.extend(chosen)
    injected_ids = sorted(injected_ids)
    attack_types = ["view_spike_low_eng", "bot_comment_distortion", "stealth_gradual_inflation"]
    attack_map: dict[str, str] = {cid: attack_types[i % len(attack_types)] for i, cid in enumerate(injected_ids)}
    fraud_set = set(injected_ids)

    # Inject attacks on a COPY of pre-cutoff posts; record true organic medians separately
    true_med_map = {
        cid: float(clean_pre.loc[clean_pre["creator_id"] == cid, "views"].median())
        for cid in clean_ids
    }
    true_last10_map = {
        cid: float(clean_pre.loc[clean_pre["creator_id"] == cid].sort_values("published_dt").tail(10)["views"].median())
        for cid in clean_ids
    }

    attacked_parts = []
    infl_ratio_map: dict[str, float] = {}
    for cid, grp in clean_pre.groupby("creator_id", sort=True):
        g = grp.sort_values("published_dt").copy().reset_index(drop=True)
        cid_s = str(cid)
        if cid_s in attack_map:
            atk = attack_map[cid_s]
            niche = str(g["niche"].iloc[0])
            idx_tail20 = g.index[-min(20, len(g)):]
            if atk == "view_spike_low_eng":
                spike_idxs = idx_tail20[-min(2, len(idx_tail20)):]
                for si in spike_idxs:
                    mult = float(rng.uniform(4.0, 8.0))
                    g.loc[si, "views"] = int(round(float(g.loc[si, "views"]) * mult))
                # Inflate perceived recent median by a realistic spike-polluted mean/median proxy
                orig_mean10 = max(float(grp.sort_values("published_dt").tail(10)["views"].mean()), 1.0)
                new_mean10 = float(g.tail(10)["views"].mean())
                infl_ratio_map[cid_s] = float(np.clip(new_mean10 / orig_mean10, 1.0, 8.0))
            elif atk == "bot_comment_distortion":
                mult = float(rng.uniform(2.5, 4.0))
                g.loc[idx_tail20, "views"] = np.round(g.loc[idx_tail20, "views"].astype(float) * mult).astype(int)
                fake_lr = 0.20 * max(niche_lr.get(niche, 0.03), 0.005)
                fake_cr = 0.05 * max(niche_cr.get(niche, 0.001), 0.0002)
                g.loc[idx_tail20, "likes"] = np.round(g.loc[idx_tail20, "views"].astype(float) * fake_lr).astype(int)
                g.loc[idx_tail20, "comments"] = np.round(g.loc[idx_tail20, "views"].astype(float) * fake_cr).astype(int)
                infl_ratio_map[cid_s] = mult
            else:  # stealth_gradual_inflation (adversarial evasion test)
                mult = float(rng.uniform(2.0, 3.0))
                g.loc[idx_tail20, "views"] = np.round(g.loc[idx_tail20, "views"].astype(float) * mult).astype(int)
                g.loc[idx_tail20, "likes"] = np.round(g.loc[idx_tail20, "likes"].astype(float) * (mult * 0.75)).astype(int)
                g.loc[idx_tail20, "comments"] = np.round(g.loc[idx_tail20, "comments"].astype(float) * (mult * 0.75)).astype(int)
                infl_ratio_map[cid_s] = mult
        else:
            infl_ratio_map[cid_s] = 1.0
        attacked_parts.append(g)

    attacked_pre = pd.concat(attacked_parts, ignore_index=True)

    # Run UNMODIFIED Campaign Auditor rules
    aud_df = build_campaign_auditor(attacked_pre, cutoff_dt)
    aud_df["is_fraud"] = aud_df["creator_id"].isin(fraud_set)
    aud_df["detected"] = aud_df["audit_status"] != "clean"
    aud_df["pilot_capped"] = aud_df["trust_factor"] < 0.80
    aud_df["attack_type"] = aud_df["creator_id"].map(lambda c: attack_map.get(c, "clean"))

    tp = int((aud_df["is_fraud"] & aud_df["detected"]).sum())
    fp = int((~aud_df["is_fraud"] & aud_df["detected"]).sum())
    tn = int((~aud_df["is_fraud"] & ~aud_df["detected"]).sum())
    fn = int((aud_df["is_fraud"] & ~aud_df["detected"]).sum())
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    f1 = (2 * prec * rec) / max(prec + rec, 1e-9)
    pilot_cap_pct = float(aud_df.loc[aud_df["is_fraud"], "pilot_capped"].mean() * 100.0)

    per_attack = {}
    for atk in attack_types:
        sub = aud_df[aud_df["attack_type"] == atk]
        per_attack[atk] = {
            "n_injected": int(len(sub)),
            "detected": int(sub["detected"].sum()),
            "recall_pct": round(float(sub["detected"].mean() * 100.0), 2),
            "pilot_capped_pct": round(float(sub["pilot_capped"].mean() * 100.0), 2),
            "avg_trust_factor": round(float(sub["trust_factor"].mean()), 3),
        }

    # (b) Portfolio budget protection: 7 niches x 3 budgets (5L, 10L, 20L) = 21 runs
    # Build optimizer table using clean creator pricing + inflated perceived views
    sim_df = clean_profs[["creator_id", "primary_niche", "subscriber_tier", "simulated_price_inr", "trend_stage", "trend_multiplier", "top_topics"]].copy()
    sim_df = sim_df.merge(aud_df[["creator_id", "trust_factor", "audit_status", "audit_flags"]], on="creator_id", how="left")
    sim_df["inflated_med_views"] = sim_df["creator_id"].map(lambda c: true_last10_map[c] * infl_ratio_map[c])
    # Proxy forecast with identical inflation factor for fair ML+MILP vs Full comparison
    sim_df["pred_views_q50"] = sim_df["inflated_med_views"]
    sim_df["pred_views_low80"] = sim_df["inflated_med_views"] * 0.35
    sim_df["pred_views_high80"] = sim_df["inflated_med_views"] * 3.50

    no_aud_df = sim_df.copy()
    no_aud_df["trust_factor"] = 1.0
    no_aud_df["audit_status"] = "clean"
    no_aud_df["audit_flags"] = "none"

    runs = []
    for niche in sorted(sim_df["primary_niche"].unique().tolist()):
        nd_full = sim_df[sim_df["primary_niche"] == niche].reset_index(drop=True)
        nd_noaud = no_aud_df[no_aud_df["primary_niche"] == niche].reset_index(drop=True)
        for b in BUDGETS:
            g_picks = run_greedy(nd_noaud, b, CAP)
            p_noaud = optimize_campaign(nd_noaud, budget_inr=b, target_niche="all", risk_aversion=0.35, max_budget_share=CAP)
            p_full = optimize_campaign(nd_full, budget_inr=b, target_niche="all", risk_aversion=0.35, max_budget_share=CAP)

            sg = score_picks(g_picks, true_med_map, fraud_set, b)
            sna = score_picks(
                [{"creator_id": x["creator_id"], "posts": x["posts"], "cost": x["total_cost_inr"]} for x in p_noaud.get("picks", [])],
                true_med_map, fraud_set, b,
            )
            sf = score_picks(
                [{"creator_id": x["creator_id"], "posts": x["posts"], "cost": x["total_cost_inr"]} for x in p_full.get("picks", [])],
                true_med_map, fraud_set, b,
            )
            runs.append({
                "niche": niche,
                "budget_inr": b,
                "greedy": sg,
                "ml_milp_no_auditor": sna,
                "full_with_auditor": sf,
            })

    avg_fraud_g = float(np.mean([r["greedy"]["fraud_budget_pct"] for r in runs]))
    avg_fraud_na = float(np.mean([r["ml_milp_no_auditor"]["fraud_budget_pct"] for r in runs]))
    avg_fraud_f = float(np.mean([r["full_with_auditor"]["fraud_budget_pct"] for r in runs]))

    tot_org_g = sum(r["greedy"]["true_organic_views"] for r in runs)
    tot_org_na = sum(r["ml_milp_no_auditor"]["true_organic_views"] for r in runs)
    tot_org_f = sum(r["full_with_auditor"]["true_organic_views"] for r in runs)

    results = {
        "seed": SEED,
        "clean_eligible_creators_base": int(len(clean_ids)),
        "injected_fraud_creators": int(len(injected_ids)),
        "injected_pct": round(len(injected_ids) / max(len(clean_ids), 1) * 100.0, 2),
        "detection": {
            "tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "precision_pct": round(prec * 100.0, 2),
            "recall_pct": round(rec * 100.0, 2),
            "f1_pct": round(f1 * 100.0, 2),
            "injected_pilot_capped_pct": round(pilot_cap_pct, 2),
            "per_attack_pattern": per_attack,
        },
        "portfolio_protection_21_runs": {
            "budgets_inr": BUDGETS,
            "n_runs": len(runs),
            "avg_fraud_budget_pct": {
                "greedy": round(avg_fraud_g, 2),
                "ml_milp_no_auditor": round(avg_fraud_na, 2),
                "full_with_auditor": round(avg_fraud_f, 2),
            },
            "fraud_budget_reduction_pp_vs_greedy": round(avg_fraud_g - avg_fraud_f, 2),
            "fraud_budget_reduction_pp_vs_no_auditor": round(avg_fraud_na - avg_fraud_f, 2),
            "total_true_organic_views": {
                "greedy": int(tot_org_g),
                "ml_milp_no_auditor": int(tot_org_na),
                "full_with_auditor": int(tot_org_f),
            },
            "organic_views_ratio_full_vs_greedy": round(tot_org_f / max(tot_org_g, 1), 3),
            "organic_views_ratio_full_vs_no_auditor": round(tot_org_f / max(tot_org_na, 1), 3),
        },
        "runs": runs,
        "note": "No thresholds tuned. 'stealth_gradual_inflation' intentionally tests pod-like partial engagement mimicry.",
    }
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("=== SYNTHETIC FRAUD / SPIKE STRESS TEST (v4 CAMPAIGN AUDITOR) ===")
    print(f"Base clean creators: {len(clean_ids)} | Injected fraud (20%): {len(injected_ids)} (seed={SEED})")
    print(f"Detection: TP={tp} FP={fp} TN={tn} FN={fn} | Precision={prec*100:.2f}% | Recall={rec*100:.2f}% | F1={f1*100:.2f}% | Pilot-Capped(<0.80)={pilot_cap_pct:.2f}%")
    for atk, info in per_attack.items():
        print(f"  {atk:<26}: n={info['n_injected']:>2} | detected={info['detected']:>2} ({info['recall_pct']:>5.1f}%) | pilot_cap={info['pilot_capped_pct']:>5.1f}% | avg_tau={info['avg_trust_factor']:.3f}")
    print(f"\nPortfolio Protection (7 niches x [5L, 10L, 20L] = {len(runs)} runs):")
    print(f"  Avg % budget wasted on fraud -> Greedy: {avg_fraud_g:.2f}% | ML+MILP (no Aud): {avg_fraud_na:.2f}% | Full (with Aud): {avg_fraud_f:.2f}%")
    print(f"  Total true organic views     -> Greedy: {tot_org_g:,} | ML+MILP (no Aud): {tot_org_na:,} | Full (with Aud): {tot_org_f:,} (Full/Greedy={tot_org_f/max(tot_org_g,1):.3f}x)")


if __name__ == "__main__":
    main()
