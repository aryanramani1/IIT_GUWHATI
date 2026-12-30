"""
PART 2 (Steps 1 & 2): Verify Blind Holdout SHA-256 Lock + Strictly Causal Features for v4.

Does NOT touch D:\\sir-public, legacy data/features_model_ready.csv, ml/, backend/, web-ui/, or frontend/.
Outputs:
- data/features_v4_model_ready.csv
- data/creators_v4_pricing_simulated.csv
- data/split_v4_metadata.json
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CREATORS_PATH = ROOT / "data" / "creators_v4_anonymized.csv"
POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
LOCK_PATH = ROOT / "eval" / "blind_holdout_lock.json"

FEATURES_OUT = ROOT / "data" / "features_v4_model_ready.csv"
PRICING_OUT = ROOT / "data" / "creators_v4_pricing_simulated.csv"
META_OUT = ROOT / "data" / "split_v4_metadata.json"

EXPECTED_HOLDOUT_SHA256 = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"


def verify_blind_holdout_lock() -> dict:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    posts = pd.read_csv(POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    holdout_cutoff = pd.Timestamp(lock["cutoff_dates_utc"]["blind_holdout_start_inclusive"])
    holdout_ids = sorted(posts.loc[posts["published_dt"] >= holdout_cutoff, "post_id"].astype(str).tolist())
    actual_sha = hashlib.sha256("\n".join(holdout_ids).encode("utf-8")).hexdigest()
    lock_sha = lock["sha256_locks"]["blind_holdout_post_ids_sha256"]
    if actual_sha != EXPECTED_HOLDOUT_SHA256 or actual_sha != lock_sha:
        raise RuntimeError(
            f"BLIND HOLDOUT LOCK MISMATCH! actual={actual_sha} expected={EXPECTED_HOLDOUT_SHA256} lock={lock_sha}"
        )
    print(f"LOCK VERIFIED: {actual_sha} (n_holdout={len(holdout_ids)})")
    return lock


def ewma_val(arr: np.ndarray, alpha: float = 0.35) -> float:
    val = float(arr[0])
    for x in arr[1:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


def extract_creator_features(group: pd.DataFrame, calib_start: pd.Timestamp, test_cutoff: pd.Timestamp) -> list[dict]:
    g = group.sort_values(["published_dt", "post_id"]).reset_index(drop=True)
    n = len(g)
    rows: list[dict] = []

    views_arr = g["views"].to_numpy(dtype=float)
    likes_arr = g["likes"].to_numpy(dtype=float)
    comms_arr = g["comments"].to_numpy(dtype=float)
    dur_arr = g["duration_sec"].to_numpy(dtype=float)
    short_arr = g["is_short"].to_numpy(dtype=int)
    sp_arr = g["is_sponsored_signal"].to_numpy(dtype=int)
    fmt_arr = g["content_format"].astype(str).to_numpy()
    ts_sec = g["published_dt"].astype("int64").to_numpy(dtype=np.int64) / 1e9
    lv_all = np.log1p(views_arr)
    ld_all = np.log1p(dur_arr)

    post_ids = g["post_id"].astype(str).tolist()
    creator_ids = g["creator_id"].astype(str).tolist()
    niches = g["niche"].astype(str).tolist()
    pub_strs = g["published_at"].astype(str).tolist()
    pub_dts = g["published_dt"].tolist()
    title_lens = g["title_len"].to_numpy(dtype=int)
    has_q = g["has_question"].to_numpy(dtype=int)
    has_num = g["has_number"].to_numpy(dtype=int)
    tag_cnts = g["tag_count"].to_numpy(dtype=int)
    desc_lens = g["desc_len"].to_numpy(dtype=int)
    has_lnks = g["has_links"].to_numpy(dtype=int)

    for i in range(n):
        if i < 3:  # STRICTLY prior posts only: require >= 3 prior posts
            continue

        vp = views_arr[:i]
        lp = likes_arr[:i]
        cp = comms_arr[:i]
        lv = lv_all[:i]
        sh_p = short_arr[:i]
        sp_p = sp_arr[:i]
        fmt_p = fmt_arr[:i]
        ts_p = ts_sec[:i]
        ld_p = ld_all[:i]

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
        sh_flag = int(short_arr[i])
        st_mask = sh_p == sh_flag
        st_n = int(st_mask.sum())
        if st_n >= 1:
            st_v = vp[st_mask]
            st_lv = lv[st_mask]
            st_med_5 = float(np.median(st_v[-5:]))
            st_med_10 = float(np.median(st_v[-10:]))
            st_ewma_raw = ewma_val(st_lv[-12:], alpha=0.35)
            st_std_log = float(np.std(st_lv[-10:])) if st_n >= 2 else std_log_10
            st_momentum = float(np.log1p(st_med_5) - np.log1p(float(np.median(st_v))))
            st_med_dur_log = float(np.median(ld_p[st_mask]))
            st_anchor_log = float((st_n * st_ewma_raw + 2.0 * overall_ewma_log) / (st_n + 2.0))
        else:
            st_med_5, st_med_10 = med_5, med_10
            st_std_log = std_log_10
            st_momentum = 0.0
            st_med_dur_log = float(np.median(ld_p))
            st_anchor_log = overall_ewma_log

        st_vs_overall_log = float(st_anchor_log - np.log1p(med_10))
        short_share_prior = float(sh_p.mean())

        fmt = fmt_arr[i]
        fmt_mask = fmt_p == fmt
        fmt_n = int(fmt_mask.sum())
        fmt_lift = float(np.median(lv[fmt_mask]) - overall_med_log) if fmt_n >= 2 else 0.0

        cur_ts = ts_sec[i]
        days_prev = max(0.0, (cur_ts - ts_p[-1]) / 86400.0)
        if i >= 2:
            gaps = np.diff(ts_p) / 86400.0
            med_gap = float(np.median(gaps))
        else:
            med_gap = max(days_prev, 1.0)
        cadence_ratio = float(np.clip(days_prev / max(med_gap, 0.5), 0.05, 10.0))

        age_diff = (cur_ts - ts_p) / 86400.0
        posts_30d = int((age_diff <= 30.0).sum())
        sp_30d = int(((age_diff <= 30.0) & (sp_p == 1)).sum())
        sp_90d = int(((age_diff <= 90.0) & (sp_p == 1)).sum())

        sp_mask = sp_p == 1
        org_mask = sp_p == 0
        if int(sp_mask.sum()) >= 2 and int(org_mask.sum()) >= 2:
            sp_org_ratio = float(np.clip(np.median(vp[sp_mask]) / max(np.median(vp[org_mask]), 1.0), 0.1, 3.0))
        else:
            sp_org_ratio = 1.0

        cur_dt = pub_dts[i]
        split = "train" if cur_dt < calib_start else ("calib" if cur_dt < test_cutoff else "test")
        target_log_views = float(lv_all[i])

        rows.append(
            {
                "post_id": post_ids[i],
                "creator_id": creator_ids[i],
                "niche": niches[i],
                "published_at": pub_strs[i],
                "split": split,
                "duration_sec": int(dur_arr[i]),
                "is_short": sh_flag,
                "content_format": fmt,
                "is_sponsored_signal": int(sp_arr[i]),
                "title_len": int(title_lens[i]),
                "has_question": int(has_q[i]),
                "has_number": int(has_num[i]),
                "tag_count": int(tag_cnts[i]),
                "desc_len": int(desc_lens[i]),
                "has_links": int(has_lnks[i]),
                "publish_hour": int(cur_dt.hour),
                "publish_dayofweek": int(cur_dt.day_of_week),
                "prior_post_count": int(i),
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
                "dur_vs_same_type_med_log": round(float(ld_all[i] - st_med_dur_log), 6),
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
                "actual_views": int(views_arr[i]),
                "actual_likes": int(likes_arr[i]),
                "actual_comments": int(comms_arr[i]),
                "target_log_views": round(target_log_views, 6),
                "target_resid_over_anchor": round(target_log_views - st_anchor_log, 6),
            }
        )
    return rows


def simulate_creator_price_inr(subs: int) -> int:
    raw = 5_000.0 + 25.0 * (float(subs) ** 0.66)
    rounded = int(round(raw / 5_000.0) * 5_000)
    return int(np.clip(rounded, 15_000, 950_000))


def run_leakage_unit_test(posts_df: pd.DataFrame, calib_start: pd.Timestamp, test_cutoff: pd.Timestamp) -> bool:
    counts = posts_df["creator_id"].value_counts()
    cid = str(counts[counts >= 10].index[0])
    g_orig = posts_df[posts_df["creator_id"] == cid].copy()
    g_mut = g_orig.sort_values(["published_dt", "post_id"]).reset_index(drop=True)
    g_mut.loc[len(g_mut) - 1, "views"] = 999_999_999
    g_mut.loc[len(g_mut) - 1, "likes"] = 99_999_999

    f_orig = extract_creator_features(g_orig, calib_start, test_cutoff)[-1]
    f_mut = extract_creator_features(g_mut, calib_start, test_cutoff)[-1]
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


def main() -> None:
    lock = verify_blind_holdout_lock()
    calib_start = pd.Timestamp(lock["cutoff_dates_utc"]["calib_start_inclusive"])
    test_cutoff = pd.Timestamp(lock["cutoff_dates_utc"]["blind_holdout_start_inclusive"])

    posts = pd.read_csv(POSTS_PATH)
    creators = pd.read_csv(CREATORS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)

    assert run_leakage_unit_test(posts, calib_start, test_cutoff), "Leakage unit test failed!"

    all_rows: list[dict] = []
    for _, grp in posts.groupby("creator_id", sort=True):
        all_rows.extend(extract_creator_features(grp, calib_start, test_cutoff))
    feat_df = pd.DataFrame(all_rows).sort_values(["published_at", "creator_id", "post_id"]).reset_index(drop=True)

    # Confirm zero raw text columns and zero NaNs
    forbidden_cols = {"title", "title_clean", "description", "tags", "tags_clean", "channel_id", "video_id"}
    assert not (set(feat_df.columns) & forbidden_cols)
    assert int(feat_df.isna().sum().sum()) == 0

    dt = pd.to_datetime(feat_df["published_at"], utc=True)
    assert dt[feat_df["split"] == "train"].max() < dt[feat_df["split"] == "calib"].min()
    assert dt[feat_df["split"] == "calib"].max() < dt[feat_df["split"] == "test"].min()

    # Confirm ALL 12,073 locked Blind Holdout posts are present with exact SHA-256 match
    test_ids = sorted(feat_df.loc[feat_df["split"] == "test", "post_id"].astype(str).tolist())
    test_sha = hashlib.sha256("\n".join(test_ids).encode("utf-8")).hexdigest()
    assert test_sha == EXPECTED_HOLDOUT_SHA256, f"Feature test split SHA mismatch: {test_sha}"

    # Build pricing table (simulated monotonic formula; subscriber_count_snapshot excluded from ML FEATURE_COLS)
    pre_posts = posts[posts["published_dt"] < test_cutoff]
    test_posts = posts[posts["published_dt"] >= test_cutoff]
    pricing_rows = []
    for _, c in creators.iterrows():
        cid = str(c["creator_id"])
        c_pre = pre_posts[pre_posts["creator_id"] == cid]
        c_test = test_posts[test_posts["creator_id"] == cid]
        pricing_rows.append(
            {
                "creator_id": cid,
                "primary_niche": str(c["primary_niche"]),
                "subscriber_tier": str(c["subscriber_tier"]),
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

    feat_df.to_csv(FEATURES_OUT, index=False, encoding="utf-8")
    pricing_df.to_csv(PRICING_OUT, index=False, encoding="utf-8")

    counts = feat_df["split"].value_counts().to_dict()
    meta = {
        "lock_sha256_verified": EXPECTED_HOLDOUT_SHA256,
        "calib_start_inclusive": calib_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "blind_holdout_start_inclusive": test_cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "raw_row_counts": lock["row_counts"],
        "feature_ready_row_counts": {k: int(v) for k, v in counts.items()},
        "feature_ready_total": int(len(feat_df)),
        "dropped_first_3_prior_posts_per_creator": int(len(posts) - len(feat_df)),
        "leakage_unit_test_passed": True,
        "subscriber_count_in_ml_features": False,
        "zero_nans": True,
    }
    META_OUT.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("=== V4 CAUSAL FEATURES BUILT ===")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
