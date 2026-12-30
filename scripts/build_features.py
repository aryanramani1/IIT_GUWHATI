import json
import numpy as np
import pandas as pd

POSTS_PATH = "data/posts_anonymized.csv"
CREATORS_PATH = "data/creators_anonymized.csv"
CALIB_START = pd.Timestamp("2026-09-05T00:00:00Z")
TEST_CUTOFF = pd.Timestamp("2026-10-25T00:00:00Z")


def ewma_val(arr: np.ndarray, alpha: float = 0.35) -> float:
    val = float(arr[0])
    for x in arr[1:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


def extract_creator_features(group: pd.DataFrame) -> list[dict]:
    g = group.sort_values(["published_dt", "post_id"]).reset_index(drop=True)
    rows = []

    for i in range(len(g)):
        row = g.iloc[i]
        prior = g.iloc[:i]  # STRICTLY prior posts only (zero leakage)
        if len(prior) < 3:
            continue

        vp = prior["views"].to_numpy(dtype=float)
        lp = prior["likes"].to_numpy(dtype=float)
        cp = prior["comments"].to_numpy(dtype=float)
        dp = prior["duration_sec"].to_numpy(dtype=float)
        lv = np.log1p(vp)

        med_5 = float(np.median(vp[-5:]))
        med_10 = float(np.median(vp[-10:]))
        med_20 = float(np.median(vp[-20:]))
        mean_10 = float(np.mean(vp[-10:]))
        mean_log_10 = float(np.mean(lv[-10:]))
        std_log_10 = float(np.std(lv[-10:]))
        overall_ewma_log = ewma_val(lv[-15:], alpha=0.35)
        overall_med_log = float(np.median(lv))
        creator_momentum = float(np.log1p(med_5) - np.log1p(med_20))

        like_rate_10 = float(np.median(lp[-10:] / np.maximum(vp[-10:], 1.0)))
        comm_rate_10 = float(np.median(cp[-10:] / np.maximum(vp[-10:], 1.0)))
        comm_to_like_10 = float(np.median(cp[-10:] / np.maximum(lp[-10:], 1.0)))

        # Same-type (Short vs Long) leak-free stats + Bayesian shrinkage anchor
        sh_flag = int(row["is_short"])
        st_prior = prior[prior["is_short"] == sh_flag]
        st_n = int(len(st_prior))
        if st_n >= 1:
            st_v = st_prior["views"].to_numpy(dtype=float)
            st_lv = np.log1p(st_v)
            st_med_5 = float(np.median(st_v[-5:]))
            st_med_10 = float(np.median(st_v[-10:]))
            st_ewma_raw = ewma_val(st_lv[-12:], alpha=0.35)
            st_std_log = float(np.std(st_lv[-10:])) if st_n >= 2 else std_log_10
            st_momentum = float(np.log1p(st_med_5) - np.log1p(float(np.median(st_v))))
            st_med_dur_log = float(np.median(np.log1p(st_prior["duration_sec"].to_numpy(dtype=float))))
            # Smooth Bayesian shrinkage toward overall EWMA when same-type sample is tiny
            st_anchor_log = float((st_n * st_ewma_raw + 2.0 * overall_ewma_log) / (st_n + 2.0))
        else:
            st_med_5, st_med_10 = med_5, med_10
            st_std_log = std_log_10
            st_momentum = 0.0
            st_med_dur_log = float(np.median(np.log1p(dp)))
            st_anchor_log = overall_ewma_log

        st_vs_overall_log = float(st_anchor_log - np.log1p(med_10))
        short_share_prior = float(prior["is_short"].mean())

        # Format-specific prior lift
        fmt = row["content_format"]
        fmt_prior = prior[prior["content_format"] == fmt]
        fmt_n = int(len(fmt_prior))
        fmt_lift = (
            float(np.median(np.log1p(fmt_prior["views"].to_numpy(dtype=float))) - overall_med_log)
            if fmt_n >= 2
            else 0.0
        )

        # Cadence & Brand tie-up (sponsored) history strictly prior to post
        cur_dt = row["published_dt"]
        days_prev = max(0.0, (cur_dt - prior.iloc[-1]["published_dt"]).total_seconds() / 86400.0)
        gaps = prior["published_dt"].diff().dt.total_seconds().dropna() / 86400.0
        med_gap = float(np.median(gaps)) if len(gaps) >= 1 else max(days_prev, 1.0)
        cadence_ratio = float(np.clip(days_prev / max(med_gap, 0.5), 0.05, 10.0))

        age_diff = (cur_dt - prior["published_dt"]).dt.total_seconds() / 86400.0
        posts_30d = int((age_diff <= 30.0).sum())
        sp_30d = int(((age_diff <= 30.0) & (prior["is_sponsored_signal"] == 1)).sum())
        sp_90d = int(((age_diff <= 90.0) & (prior["is_sponsored_signal"] == 1)).sum())

        sp_v = prior[prior["is_sponsored_signal"] == 1]["views"].to_numpy(dtype=float)
        org_v = prior[prior["is_sponsored_signal"] == 0]["views"].to_numpy(dtype=float)
        sp_org_ratio = (
            float(np.clip(np.median(sp_v) / max(np.median(org_v), 1.0), 0.1, 3.0))
            if (len(sp_v) >= 2 and len(org_v) >= 2)
            else 1.0
        )

        split = "train" if cur_dt < CALIB_START else ("calib" if cur_dt < TEST_CUTOFF else "test")
        target_log_views = float(np.log1p(row["views"]))

        rows.append(
            {
                "post_id": row["post_id"],
                "creator_id": row["creator_id"],
                "niche": row["niche"],
                "published_at": row["published_at"],
                "split": split,
                "duration_sec": int(row["duration_sec"]),
                "is_short": sh_flag,
                "content_format": fmt,
                "is_sponsored_signal": int(row["is_sponsored_signal"]),
                "title_len": int(row["title_len"]),
                "has_question": int(row["has_question"]),
                "has_number": int(row["has_number"]),
                "tag_count": int(row["tag_count"]),
                "desc_len": int(row["desc_len"]),
                "has_links": int(row["has_links"]),
                "publish_hour": int(cur_dt.hour),
                "publish_dayofweek": int(cur_dt.day_of_week),
                "prior_post_count": int(len(prior)),
                "recent_mean_views_10": round(mean_10, 2),
                "recent_med_views_5": round(med_5, 2),
                "recent_med_views_10": round(med_10, 2),
                "recent_med_views_20": round(med_20, 2),
                "recent_mean_log_views_10": round(mean_log_10, 6),
                "recent_std_log_views_10": round(std_log_10, 6),
                "overall_ewma_log": round(overall_ewma_log, 6),
                "creator_momentum": round(creator_momentum, 6),
                "recent_like_rate_10": round(like_rate_10, 6),
                "recent_comment_rate_10": round(comm_rate_10, 6),
                "recent_comm_to_like_10": round(comm_to_like_10, 6),
                "same_type_prior_count": st_n,
                "same_type_med_views_5": round(st_med_5, 2),
                "same_type_med_views_10": round(st_med_10, 2),
                "same_type_anchor_log": round(st_anchor_log, 6),
                "same_type_std_log": round(st_std_log, 6),
                "same_type_momentum": round(st_momentum, 6),
                "same_type_vs_overall_log": round(st_vs_overall_log, 6),
                "short_share_prior": round(short_share_prior, 4),
                "dur_vs_same_type_med_log": round(float(np.log1p(row["duration_sec"]) - st_med_dur_log), 6),
                "format_prior_count": fmt_n,
                "format_lift_prior": round(fmt_lift, 6),
                "days_since_prev_post": round(days_prev, 2),
                "cadence_ratio": round(cadence_ratio, 4),
                "posts_last_30d": posts_30d,
                "sponsored_last_30d": sp_30d,
                "sponsored_last_90d": sp_90d,
                "sponsored_vs_organic_ratio": round(sp_org_ratio, 4),
                "baseline_recent_mean": round(mean_10, 2),
                "baseline_recent_med": round(med_10, 2),
                "actual_views": int(row["views"]),
                "actual_likes": int(row["likes"]),
                "actual_comments": int(row["comments"]),
                "target_log_views": round(target_log_views, 6),
                "target_resid_over_anchor": round(target_log_views - st_anchor_log, 6),
            }
        )
    return rows


def simulate_creator_price_inr(subs: int) -> int:
    # Smooth monotonic Indian YouTube agency rate card (Simulated — no artificial low ceiling)
    raw = 5_000.0 + 25.0 * (float(subs) ** 0.66)
    rounded = int(round(raw / 5_000.0) * 5_000)
    return int(np.clip(rounded, 15_000, 950_000))


def run_leakage_unit_test(posts_df: pd.DataFrame) -> bool:
    counts = posts_df["creator_id"].value_counts()
    cid = counts[counts >= 10].index[0]
    g_orig = posts_df[posts_df["creator_id"] == cid].copy()
    g_mut = g_orig.sort_values(["published_dt", "post_id"]).reset_index(drop=True)
    g_mut.loc[len(g_mut) - 1, "views"] = 999_999_999
    g_mut.loc[len(g_mut) - 1, "likes"] = 99_999_999

    f_orig = extract_creator_features(g_orig)[-1]
    f_mut = extract_creator_features(g_mut)[-1]
    for k in [
        "recent_mean_views_10",
        "recent_med_views_10",
        "overall_ewma_log",
        "same_type_anchor_log",
        "same_type_med_views_10",
        "same_type_std_log",
        "format_lift_prior",
        "sponsored_last_30d",
    ]:
        if f_orig[k] != f_mut[k]:
            raise AssertionError(f"LEAKAGE DETECTED in {k}: {f_orig[k]} != {f_mut[k]}")
    return True


def main():
    posts = pd.read_csv(POSTS_PATH)
    creators = pd.read_csv(CREATORS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)

    assert run_leakage_unit_test(posts), "Leakage unit test failed!"

    all_rows = []
    for _, grp in posts.groupby("creator_id", sort=True):
        all_rows.extend(extract_creator_features(grp))
    feat_df = pd.DataFrame(all_rows).sort_values(["published_at", "creator_id"]).reset_index(drop=True)

    dt = pd.to_datetime(feat_df["published_at"], utc=True)
    assert dt[feat_df["split"] == "train"].max() < dt[feat_df["split"] == "calib"].min()
    assert dt[feat_df["split"] == "calib"].max() < dt[feat_df["split"] == "test"].min()
    assert int(feat_df.isna().sum().sum()) == 0

    pre_posts = posts[posts["published_dt"] < TEST_CUTOFF]
    test_posts = posts[posts["published_dt"] >= TEST_CUTOFF]
    pricing_rows = []
    for _, c in creators.iterrows():
        cid = c["creator_id"]
        c_pre = pre_posts[pre_posts["creator_id"] == cid]
        c_test = test_posts[test_posts["creator_id"] == cid]
        pricing_rows.append(
            {
                "creator_id": cid,
                "primary_niche": c["primary_niche"],
                "subscriber_tier": c["subscriber_tier"],
                "subscriber_count_snapshot": int(c["subscriber_count_snapshot"]),
                "subscriber_snapshot_note": "Post-hoc snapshot (excluded from ML features)",
                "pre_cutoff_posts": int(len(c_pre)),
                "pre_cutoff_median_views": round(float(c_pre["views"].median()), 1) if len(c_pre) else 0.0,
                "test_window_posts": int(len(c_test)),
                "simulated_price_inr": simulate_creator_price_inr(int(c["subscriber_count_snapshot"])),
                "price_is_simulated": True,
                "price_label": "Simulated (Monotonic Subscriber-Tier Agency Formula)",
            }
        )
    pricing_df = pd.DataFrame(pricing_rows)
    feat_df.to_csv("data/features_model_ready.csv", index=False, encoding="utf-8")
    pricing_df.to_csv("data/creators_pricing_simulated.csv", index=False, encoding="utf-8")

    with open("data/split_metadata.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "simulated_today_cutoff_utc": "2026-10-24T23:59:59Z",
                "counts": feat_df["split"].value_counts().to_dict(),
                "leakage_unit_test_passed": True,
                "subscriber_count_in_ml_features": False,
                "pricing_formula": "round_5000(clip(5000 + 25 * subs^0.66, 15000, 950000)) [SIMULATED]",
            },
            f,
            indent=2,
        )

    print(
        f"STEP 3 v2 PASSED | Rows: {len(feat_df)} (0 NaNs) | Leakage Test: PASSED | "
        f"Prices: Rs {pricing_df['simulated_price_inr'].min():,} - Rs {pricing_df['simulated_price_inr'].max():,} (Simulated)"
    )


if __name__ == "__main__":
    main()