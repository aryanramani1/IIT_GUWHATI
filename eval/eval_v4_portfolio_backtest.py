"""
PART 3 (Step 5): v4 Portfolio Backtest + Downside Risk Floor (21 runs: 7 niches x 3 budgets).

- Reuses backend/optimizer.py optimize_campaign verbatim (40% cap, max 2 posts, 0.78 overlap, risk=0.35).
- Scores creators strictly from pre-cutoff data (< 2026-10-29) via frozen ml/artifacts_v4/
  (short/long blend weighted by recent 15 pre-cutoff posts — ZERO future metadata used!).
- Strict pre-cutoff candidate pool (pre_cutoff_posts >= 3; silent holdout creators score 0 views).
- Compares: Full System, ML+MILP (no A2/A3), Greedy (recent median views/INR), Most-Followed.
- Reports W/T/L, Median Ratio, Worst-Case (min / p10) Downside Ratio, and 10,000-draw bootstrap 95% CI.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.optimizer import optimize_campaign  # noqa: E402
from ml.build_agents_2_and_3_v4 import verify_lock  # noqa: E402

POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
PROFILES_PATH = ROOT / "ml" / "artifacts_v4" / "creator_profiles_v4.csv"
ARTIFACT_DIR = ROOT / "ml" / "artifacts_v4"

RUNS_CSV = ROOT / "eval" / "v4_portfolio_runs.csv"
RESULTS_JSON = ROOT / "eval" / "v4_portfolio_results.json"

BUDGETS = [600_000, 1_000_000, 1_500_000]
CAP = 0.40
RISK_AVERSION = 0.35
N_BOOT = 10_000
SEED = 42


def ewma_val(arr: np.ndarray, alpha: float = 0.35) -> float:
    val = float(arr[0])
    for x in arr[1:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


def build_feature_row(g: pd.DataFrame, prof: pd.Series, sh_flag: int, cutoff_dt: pd.Timestamp) -> dict:
    vp = g["views"].to_numpy(dtype=float)
    lp = g["likes"].to_numpy(dtype=float)
    cp = g["comments"].to_numpy(dtype=float)
    lv = np.log1p(vp)

    med_5 = float(np.median(vp[-5:]))
    med_10 = float(np.median(vp[-10:]))
    med_20 = float(np.median(vp[-20:]))
    mean_log_10 = float(np.mean(lv[-10:]))
    std_log_10 = float(np.std(lv[-10:]))
    overall_ewma = ewma_val(lv[-15:], alpha=0.35)
    overall_med_log = float(np.median(lv))

    st_g = g[g["is_short"] == sh_flag]
    st_n = len(st_g)
    if st_n >= 1:
        st_v = st_g["views"].to_numpy(dtype=float)
        st_lv = np.log1p(st_v)
        st_ewma = ewma_val(st_lv[-12:], alpha=0.35)
        st_anchor = float((st_n * st_ewma + 2.0 * overall_ewma) / (st_n + 2.0))
        st_std = float(np.std(st_lv[-10:])) if st_n >= 2 else std_log_10
        st_mom = float(np.log1p(np.median(st_v[-5:])) - np.log1p(np.median(st_v)))
        typ_dur = float(np.median(st_g["duration_sec"].to_numpy(dtype=float)))
    else:
        st_anchor, st_std, st_mom = overall_ewma, std_log_10, 0.0
        typ_dur = 45.0 if sh_flag == 1 else float(np.median(g["duration_sec"].to_numpy(dtype=float)))

    dom_fmt = str(g["content_format"].tail(15).mode().iloc[0])
    fmt_g = g[g["content_format"] == dom_fmt]
    fmt_lift = float(np.median(np.log1p(fmt_g["views"].to_numpy(dtype=float))) - overall_med_log) if len(fmt_g) >= 2 else 0.0

    days_prev = max(0.0, (cutoff_dt - g.iloc[-1]["published_dt"]).total_seconds() / 86400.0)
    gaps = g["published_dt"].diff().dt.total_seconds().dropna() / 86400.0
    med_gap = float(np.median(gaps)) if len(gaps) >= 1 else max(days_prev, 1.0)
    age_diff = (cutoff_dt - g["published_dt"]).dt.total_seconds() / 86400.0

    sp_v = g[g["is_sponsored_signal"] == 1]["views"].to_numpy(dtype=float)
    org_v = g[g["is_sponsored_signal"] == 0]["views"].to_numpy(dtype=float)
    sp_org = float(np.clip(np.median(sp_v) / max(np.median(org_v), 1.0), 0.1, 3.0)) if (len(sp_v) >= 2 and len(org_v) >= 2) else 1.0

    return {
        "creator_id": str(prof["creator_id"]),
        "niche": str(prof["primary_niche"]),
        "content_format": dom_fmt,
        "log_duration": float(np.log1p(typ_dur)),
        "is_short": sh_flag,
        "is_sponsored_signal": 1,
        "title_len": float(g["title_len"].tail(15).median()),
        "has_question": int(round(float(g["has_question"].tail(15).mean()))),
        "has_number": int(round(float(g["has_number"].tail(15).mean()))),
        "tag_count": float(g["tag_count"].tail(15).median()),
        "desc_len": float(g["desc_len"].tail(15).median()),
        "has_links": 1,
        "publish_hour": int(round(float(g["published_dt"].dt.hour.tail(15).median()))),
        "publish_dayofweek": int(cutoff_dt.day_of_week),
        "prior_post_count": len(g),
        "same_type_prior_count": st_n,
        "same_type_anchor_log": st_anchor,
        "same_type_std_log": st_std,
        "same_type_momentum": st_mom,
        "same_type_vs_overall_log": st_anchor - float(np.log1p(med_10)),
        "short_share_prior": float(g["is_short"].mean()),
        "dur_vs_same_type_med_log": 0.0,
        "overall_ewma_log": overall_ewma,
        "recent_std_log_views_10": std_log_10,
        "mean_minus_med_log_10": mean_log_10 - float(np.log1p(med_10)),
        "creator_momentum": float(np.log1p(med_5) - np.log1p(med_20)),
        "recent_like_rate_10": float(np.median(lp[-10:] / np.maximum(vp[-10:], 1.0))),
        "recent_comment_rate_10": float(np.median(cp[-10:] / np.maximum(vp[-10:], 1.0))),
        "recent_comm_to_like_10": float(np.median(cp[-10:] / np.maximum(lp[-10:], 1.0))),
        "format_prior_count": len(fmt_g),
        "format_lift_prior": fmt_lift,
        "days_since_prev_post": days_prev,
        "cadence_ratio": float(np.clip(days_prev / max(med_gap, 0.5), 0.05, 10.0)),
        "posts_last_30d": int((age_diff <= 30.0).sum()),
        "sponsored_last_30d": int(((age_diff <= 30.0) & (g["is_sponsored_signal"] == 1)).sum()),
        "sponsored_last_90d": int(((age_diff <= 90.0) & (g["is_sponsored_signal"] == 1)).sum()),
        "sponsored_vs_organic_ratio": sp_org,
    }


def score_creators_pre_cutoff(pre_posts: pd.DataFrame, profiles: pd.DataFrame, cutoff_dt: pd.Timestamp) -> pd.DataFrame:
    meta = json.loads((ARTIFACT_DIR / "intel_v4_meta.json").read_text(encoding="utf-8"))
    m10 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q10.txt"))
    m50 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q50.txt"))
    m90 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q90.txt"))
    q_hat = float(meta["cqr_q_hat"])

    rows_short, rows_long, shares = [], [], []
    for _, prof in profiles.iterrows():
        cid = str(prof["creator_id"])
        g = pre_posts[pre_posts["creator_id"] == cid].sort_values(["published_dt", "post_id"]).reset_index(drop=True)
        if len(g) < 3:
            continue
        rows_short.append(build_feature_row(g, prof, 1, cutoff_dt))
        rows_long.append(build_feature_row(g, prof, 0, cutoff_dt))
        shares.append(float(g["is_short"].tail(15).mean()))

    def predict_batch(rows_list: list[dict]) -> tuple[np.ndarray, np.ndarray]:
        fdf = pd.DataFrame(rows_list)
        X = fdf[meta["feature_cols"]].copy()
        for c in meta["cat_cols"]:
            X[c] = pd.Categorical(X[c].astype(str), categories=meta["cat_maps"][c])
        p10, p50, p90 = m10.predict(X), m50.predict(X), m90.predict(X)
        lo = np.minimum(p10, p50) - q_hat
        hi = np.maximum(p90, p50) + q_hat
        anc = fdf["same_type_anchor_log"].to_numpy(float)
        return np.clip(anc + lo, 0.0, 22.0), np.clip(anc + p50, 0.0, 22.0), np.clip(anc + hi, 0.0, 22.0)

    s_lo, s_50, s_hi = predict_batch(rows_short)
    l_lo, l_50, l_hi = predict_batch(rows_long)
    w = np.array(shares, dtype=float)
    b_lo = np.expm1(w * s_lo + (1.0 - w) * l_lo)
    b_50 = np.expm1(w * s_50 + (1.0 - w) * l_50)
    b_hi = np.expm1(w * s_hi + (1.0 - w) * l_hi)

    scored = pd.DataFrame({
        "creator_id": [r["creator_id"] for r in rows_short],
        "pred_views_q50": np.round(b_50, 1),
        "pred_views_low80": np.round(b_lo, 1),
        "pred_views_high80": np.round(b_hi, 1),
    })
    return profiles.merge(scored, on="creator_id", how="inner")


def run_greedy(df: pd.DataFrame, budget_inr: int, cap_share: float = CAP) -> list[dict]:
    cap_inr = max(float(cap_share * budget_inr), float(df["simulated_price_inr"].min()))
    w = df.copy()
    w["score"] = w["pre_cutoff_median_views"].astype(float) / np.maximum(w["simulated_price_inr"].astype(float), 1.0)
    rem = budget_inr
    picks = []
    for _, r in w.sort_values(["score", "pre_cutoff_median_views", "creator_id"], ascending=[False, False, True]).iterrows():
        pr = int(r["simulated_price_inr"])
        if pr > cap_inr or pr > rem:
            continue
        slots = min(2, int(cap_inr // pr), int(rem // pr))
        if slots > 0:
            rem -= slots * pr
            picks.append({"creator_id": str(r["creator_id"]), "posts": slots, "cost": slots * pr})
    return picks


def run_most_followed(df: pd.DataFrame, budget_inr: int, cap_share: float = CAP) -> list[dict]:
    cap_inr = max(float(cap_share * budget_inr), float(df["simulated_price_inr"].min()))
    rem = budget_inr
    picks = []
    for _, r in df.sort_values(["subscriber_count_snapshot", "creator_id"], ascending=[False, True]).iterrows():
        pr = int(r["simulated_price_inr"])
        if pr > cap_inr or pr > rem:
            continue
        slots = min(2, int(cap_inr // pr), int(rem // pr))
        if slots > 0:
            rem -= slots * pr
            picks.append({"creator_id": str(r["creator_id"]), "posts": slots, "cost": slots * pr})
    return picks


def realized(picks: list[dict], actual_map: dict[str, float]) -> int:
    return int(round(sum(p["posts"] * actual_map.get(p["creator_id"], 0.0) for p in picks)))


def summarize_pair(df: pd.DataFrame, a_col: str, b_col: str) -> dict:
    a = df[a_col].to_numpy(float)
    b = df[b_col].to_numpy(float)
    ratios = a / np.maximum(b, 1.0)
    wins = int((a > b).sum())
    ties = int((a == b).sum())
    losses = int((a < b).sum())
    rng = np.random.default_rng(SEED)
    draws = rng.choice(ratios, size=(N_BOOT, len(ratios)), replace=True)
    b_meds = np.median(draws, axis=1)
    return {
        "n_runs": int(len(df)),
        "wins": wins,
        "ties": ties,
        "losses": losses,
        "wtl": f"{wins} / {ties} / {losses}",
        "median_ratio": round(float(np.median(ratios)), 3),
        "median_ratio_ci95": [round(float(np.percentile(b_meds, 2.5)), 3), round(float(np.percentile(b_meds, 97.5)), 3)],
        "worst_min_ratio": round(float(np.min(ratios)), 3),
        "downside_p10_ratio": round(float(np.percentile(ratios, 10)), 3),
        "best_max_ratio": round(float(np.max(ratios)), 3),
        "worst_case": f"{df.iloc[int(np.argmin(ratios))]['niche']} / {int(df.iloc[int(np.argmin(ratios))]['budget_inr'])}",
    }


def main() -> None:
    posts = pd.read_csv(POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    _, cutoff_dt = verify_lock(posts)

    pre_posts = posts[posts["published_dt"] < cutoff_dt].copy()
    holdout_posts = posts[posts["published_dt"] >= cutoff_dt].copy()
    actual_map = holdout_posts.groupby("creator_id")["views"].median().to_dict()

    profiles = pd.read_csv(PROFILES_PATH)
    engine_df = score_creators_pre_cutoff(pre_posts, profiles, cutoff_dt)

    # Note: strictly pre-cutoff pool (silent holdout creators score 0 views)
    runs = []
    for niche in sorted(engine_df["primary_niche"].unique().tolist()):
        nd_full = engine_df[engine_df["primary_niche"] == niche].copy().reset_index(drop=True)
        nd_no23 = nd_full.copy()
        nd_no23["trend_multiplier"] = 1.0
        nd_no23["trend_stage"] = "evergreen"
        nd_no23["trust_factor"] = 1.0
        nd_no23["audit_status"] = "clean"
        nd_no23["audit_flags"] = "none"

        for b in BUDGETS:
            pf = optimize_campaign(nd_full, budget_inr=b, target_niche="all", risk_aversion=RISK_AVERSION, max_budget_share=CAP)
            pm = optimize_campaign(nd_no23, budget_inr=b, target_niche="all", risk_aversion=RISK_AVERSION, max_budget_share=CAP)
            gf = run_greedy(nd_full, b, CAP)
            mf = run_most_followed(nd_full, b, CAP)

            pf_picks = [{"creator_id": x["creator_id"], "posts": x["posts"], "cost": x["total_cost_inr"]} for x in pf.get("picks", [])]
            pm_picks = [{"creator_id": x["creator_id"], "posts": x["posts"], "cost": x["total_cost_inr"]} for x in pm.get("picks", [])]

            vf, vm, vg, vmf = realized(pf_picks, actual_map), realized(pm_picks, actual_map), realized(gf, actual_map), realized(mf, actual_map)
            runs.append({
                "niche": niche,
                "budget_inr": b,
                "full_views": vf,
                "ml_milp_no23_views": vm,
                "greedy_views": vg,
                "most_followed_views": vmf,
                "ratio_full_vs_greedy": round(vf / max(vg, 1), 3),
                "ratio_full_vs_mf": round(vf / max(vmf, 1), 3),
                "ratio_full_vs_no23": round(vf / max(vm, 1), 3),
                "full_picks": "|".join(f"{x['creator_id']}:{x['posts']}" for x in pf_picks),
                "greedy_picks": "|".join(f"{x['creator_id']}:{x['posts']}" for x in gf),
            })

    rdf = pd.DataFrame(runs)
    rdf.to_csv(RUNS_CSV, index=False, encoding="utf-8")

    summaries = {
        "full_vs_most_followed": summarize_pair(rdf, "full_views", "most_followed_views"),
        "full_vs_greedy": summarize_pair(rdf, "full_views", "greedy_views"),
        "full_vs_ml_milp_no23": summarize_pair(rdf, "full_views", "ml_milp_no23_views"),
        "ml_milp_no23_vs_greedy": summarize_pair(rdf, "ml_milp_no23_views", "greedy_views"),
        "greedy_vs_most_followed": summarize_pair(rdf, "greedy_views", "most_followed_views"),
    }

    results = {
        "blind_holdout_sha256_verified": "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb",
        "pool_note": "Strict pre-cutoff pool (pre_cutoff_posts >= 3); silent holdout creators score 0 views; single-niche filtered calls with target_niche='all' (unmodified backend/optimizer.py).",
        "config": {"niches": 7, "budgets_inr": BUDGETS, "cap": CAP, "risk_aversion": RISK_AVERSION, "max_posts": 2, "second_post_overlap_factor": 0.78, "n_runs": len(rdf)},
        "summaries": summaries,
        "runs": runs,
    }
    RESULTS_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("=== v4 PORTFOLIO BACKTEST (21 RUNS: 7 NICHES x [6L, 10L, 15L]) ===")
    for k, s in summaries.items():
        print(f"  {k:<24} | W/T/L={s['wtl']:<10} | Med={s['median_ratio']:.3f}x CI95={s['median_ratio_ci95']} | Min={s['worst_min_ratio']:.3f}x | P10={s['downside_p10_ratio']:.3f}x ({s['worst_case']})")
    print("\nPer-run highlights (worst 5 vs Greedy):")
    for _, r in rdf.sort_values("ratio_full_vs_greedy").head(5).iterrows():
        print(f"  {r['niche']:<18} Rs{int(r['budget_inr'])//100000:>2}L | Full={r['full_views']:>10,} | Greedy={r['greedy_views']:>10,} ({r['ratio_full_vs_greedy']:.3f}x) | No23={r['ml_milp_no23_views']:>10,} | MF={r['most_followed_views']:>10,}")


if __name__ == "__main__":
    main()
