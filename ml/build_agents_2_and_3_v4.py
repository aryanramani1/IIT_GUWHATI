"""
PART 3 (Steps 1 & 2): Adapt Agents 2 & 3 (Trend Scout & Campaign Auditor) to v4 Zero-Title Schema.

Strictly obeys:
- Blind Holdout SHA-256 lock verification before processing.
- Uses ONLY pre-cutoff data (< 2026-10-29T00:00:00Z).
- Reads ZERO raw titles or raw tags — consumes matched_topic_ids, matched_topic_scores,
  clickbait_flag, is_sponsored_signal, views, likes, comments, likes_hidden,
  comments_disabled, published_at, niche across all 7 niches.
- Mirrors ml/build_agents_2_and_3.py rules verbatim (no threshold tuning).
- Saves artifacts cleanly to ml/artifacts_v4/:
    - trend_scout_v4.json
    - campaign_auditor_v4.json
    - creator_intel_v4.json
    - creator_profiles_v4.csv
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
PRICING_PATH = ROOT / "data" / "creators_v4_pricing_simulated.csv"
LOCK_PATH = ROOT / "eval" / "blind_holdout_lock.json"
ARTIFACT_DIR = ROOT / "ml" / "artifacts_v4"

EXPECTED_HOLDOUT_SHA256 = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"

# Exact 20-topic taxonomy (12 original + 8 new niche topics from anonymize_v4_dataset.py)
TOPIC_NICHE_MAP: dict[str, str] = {
    "sunscreen_uv_care": "skincare_beauty",
    "acne_actives_serums": "skincare_beauty",
    "glow_hair_routine": "skincare_beauty",
    "protein_supplements": "fitness_nutrition",
    "fat_loss_diet": "fitness_nutrition",
    "home_gym_workout": "fitness_nutrition",
    "hostel_campus_life": "college_education",
    "study_productivity": "college_education",
    "budget_laptops": "tech_gadgets",
    "smartphones_cameras": "tech_gadgets",
    "student_gadgets_audio": "tech_gadgets",
    "ai_tools_software": "tech_gadgets",
    "personal_finance_investing": "finance_student",
    "student_money_budget": "finance_student",
    "indian_cooking_recipes": "cooking_food",
    "quick_street_food": "cooking_food",
    "healthy_meal_prep": "cooking_food",
    "exam_prep_careers": "college_education",
    "fashion_styling_haul": "fashion_lifestyle",
    "grooming_wardrobe_tips": "fashion_lifestyle",
}

FORBIDDEN_TEXT_COLS = {"title", "title_clean", "description", "tags", "tags_clean", "channel_title", "custom_url"}


def verify_lock(posts: pd.DataFrame) -> tuple[dict, pd.Timestamp]:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    cutoff_dt = pd.Timestamp(lock["cutoff_dates_utc"]["blind_holdout_start_inclusive"])
    holdout_ids = sorted(posts.loc[posts["published_dt"] >= cutoff_dt, "post_id"].astype(str).tolist())
    actual_sha = hashlib.sha256("\n".join(holdout_ids).encode("utf-8")).hexdigest()
    lock_sha = lock["sha256_locks"]["blind_holdout_post_ids_sha256"]
    if actual_sha != EXPECTED_HOLDOUT_SHA256 or actual_sha != lock_sha:
        raise RuntimeError(f"BLIND HOLDOUT LOCK MISMATCH: {actual_sha} != {EXPECTED_HOLDOUT_SHA256}")
    return lock, cutoff_dt


def parse_topic_ids(val: object) -> list[str]:
    if not isinstance(val, str):
        return []
    t = val.strip()
    if not t or t.lower() == "none":
        return []
    return [tok for tok in t.split("|") if tok in TOPIC_NICHE_MAP]


def build_trend_scout(pre_posts: pd.DataFrame, cutoff_dt: pd.Timestamp) -> tuple[dict, pd.DataFrame]:
    recent_start = cutoff_dt - pd.Timedelta(days=60)
    prior_start = cutoff_dt - pd.Timedelta(days=180)

    df = pre_posts.copy()
    assert not (set(df.columns) & FORBIDDEN_TEXT_COLS), "Raw text columns forbidden in zero-title v4 pipeline!"
    df["matched_topics"] = df["matched_topic_ids"].apply(parse_topic_ids)

    rec = df[df["published_dt"] >= recent_start]
    pri = df[(df["published_dt"] >= prior_start) & (df["published_dt"] < recent_start)]

    tot_rec = max(len(rec), 1)
    tot_pri = max(len(pri), 1)
    rec_base_v = max(float(rec["views"].median()), 1.0)
    pri_base_v = max(float(pri["views"].median()), 1.0)

    # Exact Trend Scout rules mirrored from ml/build_agents_2_and_3.py (no tuning)
    topics_summary: dict[str, dict] = {}
    for topic, niche in TOPIC_NICHE_MAP.items():
        r_sub = rec[rec["matched_topics"].apply(lambda lst: topic in lst)]
        p_sub = pri[pri["matched_topics"].apply(lambda lst: topic in lst)]

        r_share = (len(r_sub) + 1.0) / (tot_rec + 12.0)
        p_share = (len(p_sub) + 1.0) / (tot_pri + 12.0)
        share_ratio = r_share / p_share

        r_rel_v = (float(r_sub["views"].median()) / rec_base_v) if len(r_sub) >= 2 else 1.0
        p_rel_v = (float(p_sub["views"].median()) / pri_base_v) if len(p_sub) >= 2 else 1.0
        views_ratio = (
            float(np.clip((r_rel_v + 0.05) / (p_rel_v + 0.05), 0.35, 2.5))
            if (len(r_sub) >= 2 and len(p_sub) >= 2)
            else 1.0
        )

        momentum_score = float(0.60 * np.log(share_ratio) + 0.40 * np.log(views_ratio))

        if len(r_sub) < 3 and len(p_sub) < 3:
            stage, mult = "thin_signal", 0.98
        elif momentum_score >= 0.16 and share_ratio >= 1.10:
            stage, mult = "emerging", round(float(np.clip(1.0 + 0.25 * momentum_score, 1.05, 1.18)), 3)
        elif momentum_score >= 0.04:
            stage, mult = "peaking", round(float(np.clip(1.0 + 0.15 * momentum_score, 1.02, 1.07)), 3)
        elif momentum_score <= -0.14:
            stage, mult = "fading", round(float(np.clip(1.0 + 0.25 * momentum_score, 0.84, 0.94)), 3)
        else:
            stage, mult = "evergreen", 1.00

        topics_summary[topic] = {
            "niche": niche,
            "recent_60d_posts": int(len(r_sub)),
            "prior_120d_posts": int(len(p_sub)),
            "share_growth_ratio": round(float(share_ratio), 3),
            "rel_views_ratio": round(float(views_ratio), 3),
            "momentum_score": round(momentum_score, 3),
            "stage": stage,
            "trend_multiplier": mult,
        }

    niche_fallback = {}
    for niche, grp in df.groupby("niche"):
        rn = grp[grp["published_dt"] >= recent_start]
        pn = grp[(grp["published_dt"] >= prior_start) & (grp["published_dt"] < recent_start)]
        r_sh = (len(rn) + 1.0) / (tot_rec + 4.0)
        p_sh = (len(pn) + 1.0) / (tot_pri + 4.0)
        niche_fallback[str(niche)] = round(float(np.clip(1.0 + 0.15 * np.log(r_sh / p_sh), 0.90, 1.12)), 3)

    # Creator-level topic qualification (exact 29 Dec rule: >=3 recent posts AND >=10% share)
    creator_trend_rows = []
    for cid, grp in df.groupby("creator_id", sort=True):
        recent_grp = grp[grp["published_dt"] >= prior_start]
        if len(recent_grp) < 5:
            recent_grp = grp.tail(15)
        n_recent = len(recent_grp)
        counts: dict[str, int] = {}
        for lst in recent_grp["matched_topics"]:
            for t in lst:
                counts[t] = counts.get(t, 0) + 1
        qualifying = [(t, w) for t, w in counts.items() if w >= 3 and (w / max(n_recent, 1)) >= 0.10]
        top_topics = sorted(qualifying, key=lambda x: x[1], reverse=True)[:3]
        if top_topics:
            tot_w = sum(w for _, w in top_topics)
            c_mult = sum(topics_summary[t]["trend_multiplier"] * w for t, w in top_topics) / tot_w
            dom_stage = topics_summary[top_topics[0][0]]["stage"]
            topic_str = "|".join(t for t, _ in top_topics)
        else:
            niche = str(grp["niche"].iloc[0])
            c_mult = 1.00
            dom_stage = "thin_signal"
            topic_str = f"{niche}_general"

        creator_trend_rows.append(
            {
                "creator_id": str(cid),
                "top_topics": topic_str,
                "trend_stage": dom_stage,
                "trend_multiplier": round(float(c_mult), 3),
            }
        )

    trend_json = {
        "cutoff_utc": cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "recent_start_utc": recent_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prior_start_utc": prior_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "zero_title_mode": True,
        "topic_count": len(topics_summary),
        "niche_count": int(df["niche"].nunique()),
        "topics": topics_summary,
        "niche_fallback": niche_fallback,
    }
    return trend_json, pd.DataFrame(creator_trend_rows)


def build_campaign_auditor(pre_posts: pd.DataFrame, cutoff_dt: pd.Timestamp) -> pd.DataFrame:
    df = pre_posts.copy()
    assert not (set(df.columns) & FORBIDDEN_TEXT_COLS), "Raw text columns forbidden in zero-title v4 pipeline!"
    df["like_rate"] = df["likes"] / np.maximum(df["views"], 1.0)
    df["comment_rate"] = df["comments"] / np.maximum(df["views"], 1.0)

    niche_stats: dict[str, tuple[float, float, float, float]] = {}
    for niche, g in df.groupby("niche"):
        lr_med = float(g["like_rate"].median())
        lr_mad = max(float(np.median(np.abs(g["like_rate"] - lr_med))), 0.005)
        cr_med = float(g["comment_rate"].median())
        cr_mad = max(float(np.median(np.abs(g["comment_rate"] - cr_med))), 0.0005)
        niche_stats[str(niche)] = (lr_med, lr_mad, cr_med, cr_mad)

    # Exact Campaign Auditor rules mirrored from ml/build_agents_2_and_3.py (no tuning)
    audit_rows = []
    for cid, grp in df.groupby("creator_id", sort=True):
        g = grp.sort_values("published_dt")
        rec = g.tail(20)
        niche = str(g["niche"].iloc[0])
        lr_med_n, lr_mad_n, cr_med_n, cr_mad_n = niche_stats[niche]

        c_lr = float(rec["like_rate"].median())
        c_cr = float(rec["comment_rate"].median())
        lr_rz = (c_lr - lr_med_n) / (1.4826 * lr_mad_n)
        cr_rz = (c_cr - cr_med_n) / (1.4826 * cr_mad_n)

        med_v = max(float(rec["views"].median()), 1.0)
        low_eng_spikes = int(((rec["views"] >= 3.5 * med_v) & (rec["like_rate"] < 0.50 * max(c_lr, 0.005))).sum())
        vol_std = float(np.std(np.log1p(rec["views"].to_numpy(dtype=float))))

        age_days = (cutoff_dt - g["published_dt"]).dt.total_seconds() / 86400.0
        sp_30d = int(((age_days <= 30.0) & (g["is_sponsored_signal"] == 1)).sum())
        sp_90d = int(((age_days <= 90.0) & (g["is_sponsored_signal"] == 1)).sum())
        sp_v = g[g["is_sponsored_signal"] == 1]["views"].to_numpy(dtype=float)
        org_v = g[g["is_sponsored_signal"] == 0]["views"].to_numpy(dtype=float)
        sp_org_ratio = (
            float(np.clip(np.median(sp_v) / max(np.median(org_v), 1.0), 0.1, 3.0))
            if (len(sp_v) >= 2 and len(org_v) >= 2)
            else 1.0
        )

        hidden_rate = float(((rec["likes_hidden"] == 1) | (rec["comments_disabled"] == 1)).mean())
        clickbait_rate = float(rec["clickbait_flag"].to_numpy(dtype=float).mean())

        trust = 1.0
        flags: list[str] = []
        if low_eng_spikes >= 1 or lr_rz <= -1.50:
            trust -= 0.16
            flags.append("verify_engagement_ratio")
        if cr_rz <= -1.50 and c_cr < 0.0005:
            trust -= 0.08
            flags.append("low_comment_depth")
        if vol_std >= 1.50:
            trust -= 0.12
            flags.append("high_view_volatility")
        if sp_30d >= 3 or (len(sp_v) >= 2 and sp_org_ratio < 0.65):
            trust -= 0.10
            flags.append("ad_fatigue_watch")
        if hidden_rate >= 0.25:
            trust -= 0.10
            flags.append("restricted_metrics_visible")
        if clickbait_rate >= 0.20:
            trust -= 0.06
            flags.append("brand_tone_review")

        trust = round(float(np.clip(trust, 0.55, 1.00)), 3)
        status = "clean" if not flags else "verify_before_scaling"
        note = (
            "Engagement ratios, cadence, and tone align with niche norms."
            if not flags
            else "Worth verifying before full spend: " + ", ".join(flags).replace("_", " ") + "."
        )

        audit_rows.append(
            {
                "creator_id": str(cid),
                "median_like_rate": round(c_lr, 5),
                "median_comment_rate": round(c_cr, 5),
                "like_rate_robust_z": round(float(lr_rz), 2),
                "comment_rate_robust_z": round(float(cr_rz), 2),
                "view_volatility_log_std": round(vol_std, 3),
                "low_eng_spike_posts": low_eng_spikes,
                "sponsored_last_30d_pre": sp_30d,
                "sponsored_last_90d_pre": sp_90d,
                "sponsored_vs_organic_ratio": round(sp_org_ratio, 3),
                "clickbait_rate": round(clickbait_rate, 3),
                "trust_factor": trust,
                "audit_status": status,
                "audit_flags": "|".join(flags) if flags else "none",
                "pilot_capped": bool(trust < 0.80),
                "audit_note": note,
            }
        )
    return pd.DataFrame(audit_rows)


def main() -> None:
    posts = pd.read_csv(POSTS_PATH)
    pricing = pd.read_csv(PRICING_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)

    _, cutoff_dt = verify_lock(posts)
    pre_posts = posts[posts["published_dt"] < cutoff_dt].copy()
    assert pre_posts["published_dt"].max() < cutoff_dt, "LEAKAGE: Post-cutoff rows found!"
    assert not (set(pre_posts.columns) & FORBIDDEN_TEXT_COLS)

    trend_json, trend_df = build_trend_scout(pre_posts, cutoff_dt)
    auditor_df = build_campaign_auditor(pre_posts, cutoff_dt)

    profiles = (
        pricing.merge(trend_df, on="creator_id", how="left")
        .merge(auditor_df, on="creator_id", how="left")
    )
    assert int(profiles[["trend_multiplier", "trust_factor"]].isna().sum().sum()) == 0

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACT_DIR / "trend_scout_v4.json").write_text(json.dumps(trend_json, indent=2), encoding="utf-8")

    auditor_summary = {
        "cutoff_utc": cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "zero_title_mode": True,
        "creators_audited": int(len(auditor_df)),
        "clean_creators": int((auditor_df["audit_status"] == "clean").sum()),
        "flagged_creators": int((auditor_df["audit_status"] != "clean").sum()),
        "pilot_capped_creators": int((auditor_df["trust_factor"] < 0.80).sum()),
        "trust_min": float(auditor_df["trust_factor"].min()),
        "trust_max": float(auditor_df["trust_factor"].max()),
        "flag_counts": {
            fl: int(auditor_df["audit_flags"].str.contains(fl, regex=False).sum())
            for fl in [
                "verify_engagement_ratio", "low_comment_depth", "high_view_volatility",
                "ad_fatigue_watch", "restricted_metrics_visible", "brand_tone_review",
            ]
        },
        "creators": auditor_df.to_dict(orient="records"),
    }
    (ARTIFACT_DIR / "campaign_auditor_v4.json").write_text(json.dumps(auditor_summary, indent=2), encoding="utf-8")

    creator_intel = {
        "cutoff_utc": cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "blind_holdout_sha256_verified": EXPECTED_HOLDOUT_SHA256,
        "zero_title_mode": True,
        "raw_titles_read": 0,
        "niche_count": int(profiles["primary_niche"].nunique()),
        "creator_count": int(len(profiles)),
        "creators": profiles.to_dict(orient="records"),
    }
    (ARTIFACT_DIR / "creator_intel_v4.json").write_text(json.dumps(creator_intel, indent=2), encoding="utf-8")
    profiles.to_csv(ARTIFACT_DIR / "creator_profiles_v4.csv", index=False, encoding="utf-8")

    print("=== V4 AGENTS 2 & 3 BUILT (ZERO-TITLE, STRICTLY PRE-CUTOFF) ===")
    print(f"Blind Holdout SHA-256 verified: {EXPECTED_HOLDOUT_SHA256}")
    print(f"Max date used: {pre_posts['published_dt'].max()} (< {cutoff_dt})")
    print(f"Creators profiled: {len(profiles)} across {profiles['primary_niche'].nunique()} niches | Raw titles read: 0")
    print(f"Trend Scout topics: {len(trend_json['topics'])} | stage counts:",
          pd.Series([v["stage"] for v in trend_json["topics"].values()]).value_counts().to_dict())
    print(f"Campaign Auditor: clean={auditor_summary['clean_creators']} | flagged={auditor_summary['flagged_creators']} | pilot_capped(<0.80)={auditor_summary['pilot_capped_creators']}")
    print("Flag counts:", auditor_summary["flag_counts"])


if __name__ == "__main__":
    main()
