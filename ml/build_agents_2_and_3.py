import re
import json
import numpy as np
import pandas as pd

POSTS_PATH = "data/posts_anonymized.csv"
PRICING_PATH = "data/creators_pricing_simulated.csv"
TEST_CUTOFF = pd.Timestamp("2026-10-25T00:00:00Z")
RECENT_START = TEST_CUTOFF - pd.Timedelta(days=60)
PRIOR_START = TEST_CUTOFF - pd.Timedelta(days=180)

TOPIC_PATTERNS = {
    "sunscreen_uv_care": (r"\b(sunscreen|spf|uv|tan|sunblock|pa\+\+)\b", "skincare_beauty"),
    "acne_actives_serums": (r"\b(acne|pimple|serum|niacinamide|retinol|salicylic|vitamin c|moisturizer|face\s?wash)\b", "skincare_beauty"),
    "glow_hair_routine": (r"\b(skincare|glow|hair\s?fall|haircare|shampoo|routine|glass skin|dermatologist)\b", "skincare_beauty"),
    "protein_supplements": (r"\b(whey|protein|creatine|supplement|pre\s?workout|bcaa|lab\s?test)\b", "fitness_wellness"),
    "fat_loss_diet": (r"\b(fat\s?loss|weight\s?loss|diet|calories|bulk|cutting|high\s?protein|meal\s?prep)\b", "fitness_wellness"),
    "home_gym_workout": (r"\b(workout|gym|pushup|abs|bicep|chest|back|beginner|exercise|calisthenics)\b", "fitness_wellness"),
    "hostel_campus_life": (r"\b(hostel|campus|college|mess|room\s?tour|freshers|engineering|iit|nit)\b", "college_lifestyle"),
    "study_productivity": (r"\b(study|exam|placement|coding|internship|gate|jee|productivity|routine|cgpa)\b", "college_lifestyle"),
    "budget_laptops": (r"\b(laptop|macbook|gaming\s?laptop|coding\s?laptop|rtx|processor|ssd)\b", "tech_gadgets"),
    "smartphones_cameras": (r"\b(phone|smartphone|5g|iphone|samsung|camera|under\s?20000|under\s?15000)\b", "tech_gadgets"),
    "student_gadgets_audio": (r"\b(gadget|earbuds|tws|smartwatch|headphones|accessories|desk\s?setup|tech)\b", "tech_gadgets"),
    "ai_tools_software": (r"\b(ai|chatgpt|gemini|tool|app|software|extension|free\s?tools)\b", "tech_gadgets"),
}

CLICKBAIT_RE = re.compile(
    r"\b(shocking|exposed|scam|banned|destroyed|secret|never buy|worst ever|100% guaranteed)\b",
    re.IGNORECASE,
)


def match_topics(text: str) -> list[str]:
    return [t for t, (pat, _) in TOPIC_PATTERNS.items() if re.search(pat, text, re.IGNORECASE)]


def build_trend_scout(pre_posts: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    df = pre_posts.copy()
    df["text_blob"] = (df["title_clean"].fillna("") + " " + df["tags_clean"].fillna("")).str.lower()
    df["matched_topics"] = df["text_blob"].apply(match_topics)

    rec = df[df["published_dt"] >= RECENT_START]
    pri = df[(df["published_dt"] >= PRIOR_START) & (df["published_dt"] < RECENT_START)]

    tot_rec = max(len(rec), 1)
    tot_pri = max(len(pri), 1)
    rec_base_v = max(float(rec["views"].median()), 1.0)
    pri_base_v = max(float(pri["views"].median()), 1.0)

    topics_summary = {}
    for topic, (_, niche) in TOPIC_PATTERNS.items():
        r_sub = rec[rec["matched_topics"].apply(lambda lst: topic in lst)]
        p_sub = pri[pri["matched_topics"].apply(lambda lst: topic in lst)]

        # Share-normalized growth removes sampling recency bias
        r_share = (len(r_sub) + 1.0) / (tot_rec + 12.0)
        p_share = (len(p_sub) + 1.0) / (tot_pri + 12.0)
        share_ratio = r_share / p_share

        # Relative views momentum normalized against each window's overall median
        r_rel_v = (float(r_sub["views"].median()) / rec_base_v) if len(r_sub) >= 2 else 1.0
        p_rel_v = (float(p_sub["views"].median()) / pri_base_v) if len(p_sub) >= 2 else 1.0
        views_ratio = float(np.clip((r_rel_v + 0.05) / (p_rel_v + 0.05), 0.35, 2.5)) if (len(r_sub) >= 2 and len(p_sub) >= 2) else 1.0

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
            "share_growth_ratio": round(float(share_ratio), 2),
            "rel_views_ratio": round(float(views_ratio), 2),
            "momentum_score": round(momentum_score, 3),
            "stage": stage,
            "trend_multiplier": mult,
        }

    niche_mult = {}
    for niche, grp in df.groupby("niche"):
        rn = grp[grp["published_dt"] >= RECENT_START]
        pn = grp[(grp["published_dt"] >= PRIOR_START) & (grp["published_dt"] < RECENT_START)]
        r_sh = (len(rn) + 1.0) / (tot_rec + 4.0)
        p_sh = (len(pn) + 1.0) / (tot_pri + 4.0)
        niche_mult[niche] = round(float(np.clip(1.0 + 0.15 * np.log(r_sh / p_sh), 0.90, 1.12)), 3)

    creator_trend_rows = []
    for cid, grp in df.groupby("creator_id", sort=True):
        recent_grp = grp[grp["published_dt"] >= PRIOR_START]
        if len(recent_grp) < 5:
            recent_grp = grp.tail(15)
        n_recent = len(recent_grp)
        counts = {}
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
            niche = grp["niche"].iloc[0]
            c_mult = 1.00
            dom_stage = "thin_signal"
            topic_str = f"{niche}_general"

        creator_trend_rows.append(
            {
                "creator_id": cid,
                "top_topics": topic_str,
                "trend_stage": dom_stage,
                "trend_multiplier": round(float(c_mult), 3),
            }
        )

    return {"topics": topics_summary, "niche_fallback": niche_mult}, pd.DataFrame(creator_trend_rows)


def build_campaign_auditor(pre_posts: pd.DataFrame) -> pd.DataFrame:
    df = pre_posts.copy()
    df["like_rate"] = df["likes"] / np.maximum(df["views"], 1.0)
    df["comment_rate"] = df["comments"] / np.maximum(df["views"], 1.0)

    niche_stats = {}
    for niche, g in df.groupby("niche"):
        lr_med = float(g["like_rate"].median())
        lr_mad = max(float(np.median(np.abs(g["like_rate"] - lr_med))), 0.005)
        cr_med = float(g["comment_rate"].median())
        cr_mad = max(float(np.median(np.abs(g["comment_rate"] - cr_med))), 0.0005)
        niche_stats[niche] = (lr_med, lr_mad, cr_med, cr_mad)

    audit_rows = []
    for cid, grp in df.groupby("creator_id", sort=True):
        g = grp.sort_values("published_dt")
        rec = g.tail(20)
        niche = g["niche"].iloc[0]
        lr_med_n, lr_mad_n, cr_med_n, cr_mad_n = niche_stats[niche]

        c_lr = float(rec["like_rate"].median())
        c_cr = float(rec["comment_rate"].median())
        lr_rz = (c_lr - lr_med_n) / (1.4826 * lr_mad_n)
        cr_rz = (c_cr - cr_med_n) / (1.4826 * cr_mad_n)

        med_v = max(float(rec["views"].median()), 1.0)
        low_eng_spikes = int(((rec["views"] >= 3.5 * med_v) & (rec["like_rate"] < 0.50 * max(c_lr, 0.005))).sum())
        vol_std = float(np.std(np.log1p(rec["views"].to_numpy(dtype=float))))

        age_days = (TEST_CUTOFF - g["published_dt"]).dt.total_seconds() / 86400.0
        sp_30d = int(((age_days <= 30.0) & (g["is_sponsored_signal"] == 1)).sum())
        sp_90d = int(((age_days <= 90.0) & (g["is_sponsored_signal"] == 1)).sum())
        sp_v = g[g["is_sponsored_signal"] == 1]["views"].to_numpy(dtype=float)
        org_v = g[g["is_sponsored_signal"] == 0]["views"].to_numpy(dtype=float)
        sp_org_ratio = float(np.clip(np.median(sp_v) / max(np.median(org_v), 1.0), 0.1, 3.0)) if (len(sp_v) >= 2 and len(org_v) >= 2) else 1.0

        hidden_rate = float(((rec["likes_hidden"] == 1) | (rec["comments_disabled"] == 1)).mean())
        clickbait_rate = float(rec["title_clean"].fillna("").apply(lambda t: bool(CLICKBAIT_RE.search(t))).mean())

        trust = 1.0
        flags = []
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
                "creator_id": cid,
                "median_like_rate": round(c_lr, 5),
                "median_comment_rate": round(c_cr, 5),
                "like_rate_robust_z": round(float(lr_rz), 2),
                "view_volatility_log_std": round(vol_std, 3),
                "low_eng_spike_posts": low_eng_spikes,
                "sponsored_last_30d_pre": sp_30d,
                "sponsored_last_90d_pre": sp_90d,
                "sponsored_vs_organic_ratio": round(sp_org_ratio, 3),
                "clickbait_rate": round(clickbait_rate, 3),
                "trust_factor": trust,
                "audit_status": status,
                "audit_flags": "|".join(flags) if flags else "none",
                "audit_note": note,
            }
        )
    return pd.DataFrame(audit_rows)


def main():
    posts = pd.read_csv(POSTS_PATH)
    pricing = pd.read_csv(PRICING_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)

    pre_posts = posts[posts["published_dt"] < TEST_CUTOFF].copy()
    assert pre_posts["published_dt"].max() < TEST_CUTOFF, "LEAKAGE: Post-cutoff rows found!"

    trend_json, creator_trend_df = build_trend_scout(pre_posts)
    auditor_df = build_campaign_auditor(pre_posts)

    profiles = (
        pricing.merge(creator_trend_df, on="creator_id", how="left")
        .merge(auditor_df, on="creator_id", how="left")
    )
    assert int(profiles[["trend_multiplier", "trust_factor"]].isna().sum().sum()) == 0

    conflicts = profiles[
        ((profiles["trend_multiplier"] >= 1.03) & (profiles["trust_factor"] <= 0.88))
        | ((profiles["trend_multiplier"] <= 0.94) & (profiles["trust_factor"] >= 0.95))
    ].sort_values("trust_factor")

    with open("data/trend_scout_topics.json", "w", encoding="utf-8") as f:
        json.dump(trend_json, f, indent=2)
    profiles.to_csv("data/creator_agent_profiles.csv", index=False, encoding="utf-8")

    print("STEP 5 v2 AUDIT — SHARE-NORMALIZED TREND SCOUT + CAMPAIGN AUDITOR")
    print("=" * 72)
    print(f"Temporal Leak Check : PASSED (Max date used: {pre_posts['published_dt'].max().strftime('%Y-%m-%d')} < 2026-10-25)")
    print(f"Creators Profiled   : {len(profiles)} / {len(pricing)} (0 NaNs)")
    print("-" * 72)
    print("1. TREND SCOUT — SHARE-NORMALIZED TOPIC LIFECYCLE (Zero Recency Bias)")
    for t, info in sorted(trend_json["topics"].items(), key=lambda kv: kv[1]["trend_multiplier"], reverse=True):
        print(
            f"   - {t:22s} | {info['stage']:11s} | mult={info['trend_multiplier']:.3f} "
            f"| share={info['share_growth_ratio']:.2f}x | rel_v={info['rel_views_ratio']:.2f}x"
        )
    print("-" * 72)
    n_clean = int((profiles["audit_status"] == "clean").sum())
    n_flag = int((profiles["audit_status"] != "clean").sum())
    print(f"2. CAMPAIGN AUDITOR — Clean: {n_clean} | Verify-Before-Scaling: {n_flag} | Trust: {profiles['trust_factor'].min():.2f}–{profiles['trust_factor'].max():.2f}")
    print("-" * 72)
    print(f"3. REAL MULTI-AGENT CONFLICTS DETECTED ({len(conflicts)} creators):")
    for _, r in conflicts.head(6).iterrows():
        print(
            f"   - {r['creator_id']} ({r['primary_niche']:17s}) | Trend={r['trend_stage']:9s} ({r['trend_multiplier']:.2f}x) "
            f"VS Auditor tau={r['trust_factor']:.2f} [{r['audit_flags']}]"
        )
    print("=" * 72)


if __name__ == "__main__":
    main()