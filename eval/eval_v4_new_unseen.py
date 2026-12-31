"""
Standalone, Non-Destructive New-Unseen Evaluation Workflow for Spend It Right v4.

Evaluates the FROZEN LightGBM + CQR model (ml/artifacts_v4/) on a NEW unseen data slice
WITHOUT modifying or overwriting:
  - eval/blind_holdout_lock.json
  - eval/v4_part2_results.json
  - eval/v4_part3_results.json
  - eval/v4_blind_eval_results.json
  - eval/v4_blind_predictions.csv
  - data/creators_v4_anonymized.csv / data/posts_v4_anonymized.csv / data/features_v4_model_ready.csv
  - ml/artifacts_v4/*
  - backend/, web-ui/, frontend/

Usage:
  1) Extract untouched unseen slice from local .private_raw_cache/ (zero-title) and evaluate:
       python eval/eval_v4_new_unseen.py --prepare-cache-unseen

  2) Evaluate any future zero-title unseen CSV slice (e.g., freshly scraped post-2026-12-30 data):
       python eval/eval_v4_new_unseen.py \
         --posts-csv path/to/new_posts_anonymized.csv \
         --creators-csv path/to/new_creators_anonymized.csv \
         [--history-posts-csv data/posts_v4_anonymized.csv]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.eval_v4_blind_holdout import (  # noqa: E402
    calc_metrics,
    creator_bootstrap_diff,
    encode_X,
    prep_df,
)
from scripts.anonymize_v4_dataset import (  # noqa: E402
    CLICKBAIT_RE,
    FORBIDDEN_COLS,
    PRIVACY_PATTERNS,
    SPONSOR_REGEX,
    compute_upper_ratio,
    detect_format,
    extract_topics,
    stable_hash,
    subscriber_tier,
)
from scripts.build_features_v4 import (  # noqa: E402
    EXPECTED_HOLDOUT_SHA256,
    extract_creator_features,
    run_leakage_unit_test,
)

LOCK_PATH = ROOT / "eval" / "blind_holdout_lock.json"
PART2_PATH = ROOT / "eval" / "v4_part2_results.json"
PART3_PATH = ROOT / "eval" / "v4_part3_results.json"
BLIND_RES_PATH = ROOT / "eval" / "v4_blind_eval_results.json"
BLIND_PREDS_PATH = ROOT / "eval" / "v4_blind_predictions.csv"

MAIN_POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
MAIN_FEATURES_PATH = ROOT / "data" / "features_v4_model_ready.csv"
ARTIFACT_DIR = ROOT / "ml" / "artifacts_v4"

CACHE_DIR = ROOT / ".private_raw_cache"
VIDEOS_DIR = CACHE_DIR / "videos_raw"
SELECTED_PATH = CACHE_DIR / "selected_creators.json"
LEDGER_PATH = CACHE_DIR / "quota_ledger.json"

DEFAULT_UNSEEN_CREATORS_OUT = ROOT / "data" / "unseen_cache_creators_v4.csv"
DEFAULT_UNSEEN_POSTS_OUT = ROOT / "data" / "unseen_cache_posts_v4.csv"
DEFAULT_RESULTS_OUT = ROOT / "eval" / "v4_new_unseen_results.json"
DEFAULT_PREDS_OUT = ROOT / "eval" / "v4_new_unseen_predictions.csv"

PROTECTED_PATHS = {
    LOCK_PATH.resolve(),
    PART2_PATH.resolve(),
    PART3_PATH.resolve(),
    BLIND_RES_PATH.resolve(),
    BLIND_PREDS_PATH.resolve(),
    MAIN_POSTS_PATH.resolve(),
    MAIN_FEATURES_PATH.resolve(),
    (ROOT / "data" / "creators_v4_anonymized.csv").resolve(),
    (ROOT / "data" / "creators_v4_pricing_simulated.csv").resolve(),
    (ROOT / "data" / "split_v4_metadata.json").resolve(),
}

MIN_MATURE_POSTS = 20
MIN_SPAN_DAYS = 60
ALL_7_NICHES = [
    "college_education",
    "cooking_food",
    "fashion_lifestyle",
    "finance_student",
    "fitness_nutrition",
    "skincare_beauty",
    "tech_gadgets",
]
REQUIRED_POST_COLS = {
    "post_id",
    "creator_id",
    "niche",
    "published_at",
    "duration_sec",
    "is_short",
    "content_format",
    "is_sponsored_signal",
    "title_len",
    "has_question",
    "has_number",
    "tag_count",
    "desc_len",
    "has_links",
    "views",
    "likes",
    "comments",
}
SUBSCRIBER_FEATURE_PAT = re.compile(r"subscrib|subs_", re.IGNORECASE)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_protected_hashes() -> dict[str, str]:
    out = {}
    for p in sorted(PROTECTED_PATHS):
        if p.exists():
            out[str(p.relative_to(ROOT)).replace("\\", "/")] = file_sha256(p)
    return out


def verify_locked_artifacts() -> dict[str, Any]:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    posts = pd.read_csv(MAIN_POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)
    holdout_cutoff = pd.Timestamp(lock["cutoff_dates_utc"]["blind_holdout_start_inclusive"])
    holdout_ids = sorted(posts.loc[posts["published_dt"] >= holdout_cutoff, "post_id"].astype(str).tolist())
    actual_sha = hashlib.sha256("\n".join(holdout_ids).encode("utf-8")).hexdigest()
    lock_sha = lock["sha256_locks"]["blind_holdout_post_ids_sha256"]
    if actual_sha != EXPECTED_HOLDOUT_SHA256 or actual_sha != lock_sha:
        raise RuntimeError(f"BLIND HOLDOUT LOCK MISMATCH: actual={actual_sha} expected={EXPECTED_HOLDOUT_SHA256}")
    return {
        "lock_verified": True,
        "blind_holdout_post_ids_sha256": actual_sha,
        "blind_holdout_posts_count": len(holdout_ids),
        "blind_holdout_window": {
            "start_inclusive": lock["cutoff_dates_utc"]["blind_holdout_start_inclusive"],
            "end_max": lock["cutoff_dates_utc"]["data_max"],
        },
        "protected_hashes_before": snapshot_protected_hashes(),
    }


def scan_df_privacy(df: pd.DataFrame, label: str) -> dict[str, Any]:
    bad_cols = sorted(c for c in df.columns if c.lower() in FORBIDDEN_COLS)
    if bad_cols:
        raise RuntimeError(f"PRIVACY VIOLATION ({label}): forbidden columns {bad_cols}")

    hits: dict[str, int] = {}
    str_cols = [c for c in df.columns if df[c].dtype == object or str(df[c].dtype).startswith("str")]
    for p_name, pat in PRIVACY_PATTERNS.items():
        total = 0
        for c in str_cols:
            total += int(df[c].fillna("").astype(str).apply(lambda s: len(pat.findall(s))).sum())
        if p_name != "phone":
            # Also scan numeric-casted text view? Only needed for string columns, plus CSV check below.
            pass
        hits[p_name] = total
        if total > 0:
            raise RuntimeError(f"PRIVACY VIOLATION ({label}): pattern {p_name} matched {total} times")

    return {"label": label, "forbidden_cols": 0, "pattern_hits": hits, "passed": True}


def scan_file_privacy(path: Path) -> dict[str, Any]:
    df_chk = pd.read_csv(path)
    res = scan_df_privacy(df_chk, path.name)
    raw_txt = path.read_text(encoding="utf-8")
    for p_name, pat in PRIVACY_PATTERNS.items():
        if p_name == "phone":
            continue
        cnt = len(pat.findall(raw_txt))
        if cnt > 0:
            raise RuntimeError(f"PRIVACY VIOLATION (raw file {path.name}): pattern {p_name} matched {cnt} times")
    return res


def extract_row_from_raw_video(
    v: dict[str, Any],
    niche: str,
    snap_str: str,
    snapshot_dt: datetime,
) -> tuple[dict[str, Any] | None, float | None]:
    pub_str = str(v.get("published_at", "")).strip()
    if not pub_str:
        return None, None
    try:
        pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
    except Exception:
        return None, None

    dur_sec = int(v.get("duration_sec", 0) or 0)
    views = int(v.get("views", 0) or 0)
    if dur_sec <= 0 or views <= 0:
        return None, None

    age_days = (snapshot_dt - pub_dt).total_seconds() / 86400.0
    likes_raw = v.get("likes_raw")
    comments_raw = v.get("comments_raw")
    likes = max(0, int(likes_raw)) if likes_raw is not None else 0
    comments = max(0, int(comments_raw)) if comments_raw is not None else 0

    # Extract strictly numeric/closed-taxonomy features in memory, then drop ALL raw text.
    raw_title = str(v.get("title", "") or "")
    raw_desc = str(v.get("description", "") or "")
    raw_tags = v.get("tags", []) or []
    tags_joined = " ".join(str(t) for t in raw_tags[:25])

    sp_hits = len(SPONSOR_REGEX.findall(f"{raw_title}\n{raw_desc}"))
    title_char_len = len(raw_title)
    row = {
        "niche": str(niche),
        "published_at": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "post_age_days": round(age_days, 1),
        "duration_sec": dur_sec,
        "is_short": int(dur_sec <= 65),
        "category_id": str(v.get("category_id", "0")),
        "content_format": detect_format(raw_title, tags_joined),
        "is_sponsored_signal": int(sp_hits > 0),
        "sponsor_keyword_hits": sp_hits,
        "title_len": title_char_len,
        "title_char_len": title_char_len,
        "title_word_count": len(raw_title.split()),
        "has_question": int("?" in raw_title),
        "has_number": int(bool(re.search(r"\d", raw_title))),
        "has_exclamation": int("!" in raw_title),
        "upper_ratio": compute_upper_ratio(raw_title),
        "tag_count": len(raw_tags),
        "desc_len": len(raw_desc),
        "has_links": int(bool(re.search(r"https?://", raw_desc))),
        "clickbait_flag": int(bool(CLICKBAIT_RE.search(raw_title))),
        "matched_topic_ids": extract_topics(raw_title, tags_joined)[0],
        "matched_topic_scores": extract_topics(raw_title, tags_joined)[1],
        "views": views,
        "likes": likes,
        "comments": comments,
        "likes_hidden": int(likes_raw is None),
        "comments_disabled": int(comments_raw is None),
        "snapshot_date": snap_str,
    }
    return row, age_days


def prepare_cache_unseen_slices(
    creators_out: Path,
    posts_out: Path,
    blind_max_dt: pd.Timestamp,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """
    Build isolated zero-title unseen data from untouched local .private_raw_cache/:
      1. Primary slice (saved cleanly to CSVs): 18 creators excluded in Part 1 (span_days < 60),
         strictly mature (age >= 7d) posts ONLY, zero creator/post overlap with the 402-creator dataset.
      2. Secondary diagnostic (in-memory only, NOT saved to CSVs): post-holdout immature (<7d)
         posts (2026-12-24..2026-12-30) from the 402 existing creators, strictly flagged immature.
    """
    if not SELECTED_PATH.exists():
        raise SystemExit("ERROR: .private_raw_cache/selected_creators.json missing.")

    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8")) if LEDGER_PATH.exists() else {}
    snap_str = str(ledger.get("snapshot_date_utc") or datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    snapshot_dt = datetime.fromisoformat(f"{snap_str}T23:59:59+00:00")
    selected = json.loads(SELECTED_PATH.read_text(encoding="utf-8"))

    # Recreate exact deterministic Part 1 anonymized creator mapping (in memory only) so
    # post-holdout <7d diagnostic rows align causally with existing C001..C402 history.
    main_eligible = []
    excluded_raw = []
    young_from_main_by_hash: dict[str, list[dict[str, Any]]] = {}

    for ch in selected:
        raw_cid = ch["channel_id"]
        vfile = VIDEOS_DIR / f"{raw_cid}.json"
        if not vfile.exists():
            continue
        payload = json.loads(vfile.read_text(encoding="utf-8"))
        mature_dts = []
        mature_rows_excl = []
        young_rows_main = []
        seen_vids: set[str] = set()

        for v in payload.get("videos", []):
            vid = str(v.get("video_id", ""))
            if not vid or vid in seen_vids:
                continue
            seen_vids.add(vid)
            row, age_days = extract_row_from_raw_video(v, str(ch["primary_niche"]), snap_str, snapshot_dt)
            if row is None or age_days is None:
                continue
            if age_days < 7.0:
                pub_dt = datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))
                if pd.Timestamp(pub_dt) > blind_max_dt:
                    r_young = dict(row)
                    r_young["_vid_hash"] = stable_hash(vid)
                    young_rows_main.append(r_young)
                continue
            pub_dt = datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))
            mature_dts.append(pub_dt)
            r_mat = dict(row)
            r_mat["_ch_key"] = raw_cid
            r_mat["_vid_hash"] = stable_hash(vid)
            mature_rows_excl.append(r_mat)

        span_days = int((max(mature_dts) - min(mature_dts)).days) if mature_dts else 0
        ch_sort_key = (str(ch["primary_niche"]), stable_hash(raw_cid))
        if len(mature_dts) >= MIN_MATURE_POSTS and span_days >= MIN_SPAN_DAYS:
            main_eligible.append((ch_sort_key, raw_cid))
            young_from_main_by_hash[raw_cid] = young_rows_main
        else:
            excluded_raw.append((ch_sort_key, ch, mature_rows_excl, span_days))

    # Exact Part 1 C001..C402 order
    main_eligible.sort(key=lambda t: t[0])
    width_c = max(3, len(str(len(main_eligible))))
    main_ch_to_anon = {raw_cid: f"C{i:0{width_c}d}" for i, (_, raw_cid) in enumerate(main_eligible, start=1)}

    # Isolated unseen excluded creators -> U001..U018
    excluded_raw.sort(key=lambda t: t[0])
    excl_creators: list[dict[str, Any]] = []
    excl_posts: list[dict[str, Any]] = []
    excl_ch_to_anon = {}
    for i, (_, ch, m_rows, span_days) in enumerate(excluded_raw, start=1):
        uid = f"U{i:03d}"
        excl_ch_to_anon[ch["channel_id"]] = uid
        excl_creators.append(
            {
                "creator_id": uid,
                "primary_niche": str(ch["primary_niche"]),
                "subscriber_count_snapshot": int(ch["subscriber_count_snapshot"]),
                "subscriber_tier": subscriber_tier(int(ch["subscriber_count_snapshot"])),
                "channel_video_count_snapshot": int(ch["channel_video_count_snapshot"]),
                "total_posts_collected": int(len(m_rows)),
                "date_span_days": int(span_days),
                "snapshot_date": snap_str,
                "cohort_note": "Excluded from v4 Part 1 (<60d span); zero overlap with 402-creator dataset",
            }
        )
        for r in m_rows:
            r_copy = dict(r)
            r_copy["creator_id"] = uid
            r_copy.pop("_ch_key", None)
            excl_posts.append(r_copy)

    creators_df = pd.DataFrame(excl_creators)
    posts_df = pd.DataFrame(excl_posts).sort_values(["published_at", "creator_id", "_vid_hash"]).reset_index(drop=True)
    posts_df = posts_df.drop(columns=["_vid_hash"])
    posts_df.insert(0, "post_id", [f"UP{i:06d}" for i in range(1, len(posts_df) + 1)])

    # Secondary post-holdout (<7d immature) rows aligned to C001..C402 (in memory only)
    young_rows_all: list[dict[str, Any]] = []
    for raw_cid, y_rows in young_from_main_by_hash.items():
        cid = main_ch_to_anon[raw_cid]
        for r in y_rows:
            rc = dict(r)
            rc["creator_id"] = cid
            young_rows_all.append(rc)
    young_df = pd.DataFrame(young_rows_all)
    if len(young_df):
        young_df = young_df.sort_values(["published_at", "creator_id", "_vid_hash"]).reset_index(drop=True)
        young_df = young_df.drop(columns=["_vid_hash"])
        young_df.insert(0, "post_id", [f"YP{i:06d}" for i in range(1, len(young_df) + 1)])

    # Verify strict zero-title privacy before saving anything to disk
    scan_df_privacy(creators_df, "unseen_cache_creators_v4")
    scan_df_privacy(posts_df, "unseen_cache_posts_v4")
    if len(young_df):
        scan_df_privacy(young_df, "immature_post_holdout_in_memory")

    # Safety: refuse to overwrite protected files
    if creators_out.resolve() in PROTECTED_PATHS or posts_out.resolve() in PROTECTED_PATHS:
        raise RuntimeError("Refusing to overwrite a protected dataset file!")

    creators_out.parent.mkdir(parents=True, exist_ok=True)
    creators_df.to_csv(creators_out, index=False, encoding="utf-8")
    posts_df.to_csv(posts_out, index=False, encoding="utf-8")
    scan_file_privacy(creators_out)
    scan_file_privacy(posts_out)

    meta = {
        "source": "local .private_raw_cache/ (18 excluded creators, zero-title extracted in memory; YOUTUBE_API_KEY not configured)",
        "snapshot_date_utc": snap_str,
        "unseen_creators_saved_to": str(creators_out.relative_to(ROOT)).replace("\\", "/"),
        "unseen_posts_saved_to": str(posts_out.relative_to(ROOT)).replace("\\", "/"),
        "unseen_creators_count": int(len(creators_df)),
        "unseen_mature_posts_count": int(len(posts_df)),
        "date_range_utc": [str(posts_df["published_at"].min()), str(posts_df["published_at"].max())],
        "span_days_min_max": [int(creators_df["date_span_days"].min()), int(creators_df["date_span_days"].max())],
        "niches_present": sorted(creators_df["primary_niche"].unique().tolist()),
        "niches_missing": sorted(set(ALL_7_NICHES) - set(creators_df["primary_niche"].unique().tolist())),
        "creator_overlap_with_402_cohort": 0,
        "post_overlap_with_locked_holdout": 0,
        "post_holdout_immature_lt7d_rows": int(len(young_df)),
        "post_holdout_immature_date_range_utc": (
            [str(young_df["published_at"].min()), str(young_df["published_at"].max())] if len(young_df) else []
        ),
        "cohort_shift_caveat": (
            "These 18 unseen creators were excluded from Part 1 because their ~150-180 collected videos "
            "spanned <60 days (2-55 days, high-frequency uploaders). Zero overlap in creators or posts "
            "with Train/Cal/Blind Holdout, but same calendar window (2026-10-29 to 2026-12-23) and "
            "missing fashion_lifestyle."
        ),
    }
    return creators_df, posts_df, young_df, meta


def build_causal_features_for_slice(
    posts_df: pd.DataFrame,
    history_df: pd.DataFrame | None,
    calib_start: pd.Timestamp,
    test_cutoff: pd.Timestamp,
) -> pd.DataFrame:
    target_ids = set(posts_df["post_id"].astype(str).tolist())
    if history_df is not None and len(history_df):
        target_cids = set(posts_df["creator_id"].astype(str).unique().tolist())
        hist_sub = history_df[history_df["creator_id"].astype(str).isin(target_cids)].copy()
        overlap = target_ids & set(hist_sub["post_id"].astype(str).tolist())
        if overlap:
            raise RuntimeError(f"Post ID overlap between unseen slice and history: {len(overlap)} posts")
        combined = pd.concat([hist_sub, posts_df], ignore_index=True, sort=False)
    else:
        combined = posts_df.copy()

    combined["published_dt"] = pd.to_datetime(combined["published_at"], utc=True)

    rows: list[dict[str, Any]] = []
    for _, grp in combined.groupby("creator_id", sort=True):
        rows.extend(extract_creator_features(grp, calib_start, test_cutoff))

    feat_all = pd.DataFrame(rows)
    if len(feat_all) == 0:
        raise RuntimeError("No causal feature rows could be built (need >=3 strictly prior posts per creator).")
    feat_target = (
        feat_all[feat_all["post_id"].astype(str).isin(target_ids)]
        .sort_values(["published_at", "creator_id", "post_id"])
        .reset_index(drop=True)
    )
    assert int(feat_target.isna().sum().sum()) == 0, "NaNs found in causal feature matrix!"
    return feat_target


def score_frozen_model(
    feat_df: pd.DataFrame,
    meta: dict[str, Any],
    m10: lgb.Booster,
    m50: lgb.Booster,
    m90: lgb.Booster,
    q_hat: float,
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    df = prep_df(feat_df)
    X = encode_X(df, meta["feature_cols"], meta["cat_cols"], meta["cat_maps"])
    t10, t50, t90 = m10.predict(X), m50.predict(X), m90.predict(X)
    t_lo_raw, t_hi_raw = np.minimum(t10, t50), np.maximum(t90, t50)
    t_lo, t_hi = t_lo_raw - q_hat, t_hi_raw + q_hat

    anchor = df["same_type_anchor_log"].to_numpy(float)
    actual = df["actual_views"].to_numpy(float)
    p50 = np.expm1(np.clip(anchor + t50, 0.0, 22.0))
    plo = np.expm1(np.clip(anchor + t_lo, 0.0, 22.0))
    phi = np.expm1(np.clip(anchor + t_hi, 0.0, 22.0))

    y_resid = df["target_resid_over_anchor"].to_numpy(float)
    nonconf = np.maximum(t_lo_raw - y_resid, y_resid - t_hi_raw)

    out = df[
        [
            "post_id",
            "creator_id",
            "niche",
            "published_at",
            "content_format",
            "is_short",
            "is_sponsored_signal",
            "same_type_std_log",
            "baseline_recent_mean",
            "baseline_recent_med",
            "actual_views",
        ]
    ].copy()
    out["pred_views_q50"] = np.round(p50, 1)
    out["pred_views_low80"] = np.round(plo, 1)
    out["pred_views_high80"] = np.round(phi, 1)
    out["in_80_range"] = ((actual >= plo) & (actual <= phi)).astype(int)
    return out, t_lo_raw, t_hi_raw, nonconf, anchor


def eval_q_hat_coverage(
    anchor: np.ndarray,
    actual: np.ndarray,
    t_lo_raw: np.ndarray,
    t_hi_raw: np.ndarray,
    q_val: float,
) -> dict[str, Any]:
    plo = np.expm1(np.clip(anchor + (t_lo_raw - q_val), 0.0, 22.0))
    phi = np.expm1(np.clip(anchor + (t_hi_raw + q_val), 0.0, 22.0))
    cov = float(np.mean((actual >= plo) & (actual <= phi)) * 100.0)
    width = float(np.median((phi + 1.0) / np.maximum(plo + 1.0, 1.0)))
    return {
        "q_hat": round(float(q_val), 6),
        "coverage_pct": round(cov, 2),
        "median_hl_width": round(width, 2),
    }


def smallest_q_for_target_cov(nonconf: np.ndarray, target_cov: float) -> float:
    n = len(nonconf)
    q_lvl = min(1.0, np.ceil(target_cov * (n + 1)) / n)
    return max(0.0, float(np.quantile(nonconf, q_lvl, method="higher")))


def build_calibration_qhat_check(
    meta: dict[str, Any],
    m10: lgb.Booster,
    m50: lgb.Booster,
    m90: lgb.Booster,
    unseen_anchor: np.ndarray,
    unseen_actual: np.ndarray,
    unseen_t_lo_raw: np.ndarray,
    unseen_t_hi_raw: np.ndarray,
    unseen_nonconf: np.ndarray,
    locked_holdout_ref: dict[str, Any],
) -> dict[str, Any]:
    feat_all = pd.read_csv(MAIN_FEATURES_PATH)
    calib_df = prep_df(feat_all[feat_all["split"] == "calib"].reset_index(drop=True))
    X_cal = encode_X(calib_df, meta["feature_cols"], meta["cat_cols"], meta["cat_maps"])
    c10, c50, c90 = m10.predict(X_cal), m50.predict(X_cal), m90.predict(X_cal)
    c_lo_raw, c_hi_raw = np.minimum(c10, c50), np.maximum(c90, c50)
    y_cal = calib_df["target_resid_over_anchor"].to_numpy(float)
    cal_anchor = calib_df["same_type_anchor_log"].to_numpy(float)
    cal_actual = calib_df["actual_views"].to_numpy(float)
    cal_nonconf = np.maximum(c_lo_raw - y_cal, y_cal - c_hi_raw)

    frozen_q = float(meta["cqr_q_hat"])
    recomputed_q80 = smallest_q_for_target_cov(cal_nonconf, 0.80)
    cal_q78 = smallest_q_for_target_cov(cal_nonconf, 0.78)
    unseen_q78 = smallest_q_for_target_cov(unseen_nonconf, 0.78)
    unseen_q80 = smallest_q_for_target_cov(unseen_nonconf, 0.80)

    sweep_levels = [0.78, 0.79, 0.80, 0.81, 0.82, 0.83, 0.84, 0.85, 0.86, 0.88, 0.90]
    sweep = []
    for lvl in sweep_levels:
        q_lvl_val = smallest_q_for_target_cov(cal_nonconf, lvl)
        sweep.append(
            {
                "calib_target_level_pct": round(lvl * 100.0, 1),
                "q_hat_from_calib": round(q_lvl_val, 6),
                "calib_result": eval_q_hat_coverage(cal_anchor, cal_actual, c_lo_raw, c_hi_raw, q_lvl_val),
                "new_unseen_result": eval_q_hat_coverage(
                    unseen_anchor, unseen_actual, unseen_t_lo_raw, unseen_t_hi_raw, q_lvl_val
                ),
            }
        )

    # What calib quantile level would correspond to unseen_q78 / unseen_q80?
    unseen_q78_cal_pct = round(float(np.mean(cal_nonconf <= unseen_q78) * 100.0), 2)
    unseen_q80_cal_pct = round(float(np.mean(cal_nonconf <= unseen_q80) * 100.0), 2)

    return {
        "separate_post_lock_check": True,
        "does_not_modify_locked_holdout_77_57_pct": True,
        "locked_holdout_reference_read_only": {
            "n_posts": locked_holdout_ref["overall"]["model"]["n"],
            "frozen_q_hat": frozen_q,
            "coverage_80_pct": locked_holdout_ref["overall"]["model"]["coverage_80_pct"],
            "median_hl_width": locked_holdout_ref["overall"]["model"]["median_hl_width"],
            "note": "Read from eval/v4_part2_results.json without modification.",
        },
        "calib_split_rows": int(len(calib_df)),
        "frozen_q_hat_matches_calib_80pct": bool(abs(recomputed_q80 - frozen_q) < 1e-4),
        "raw_pre_cqr_q0": {
            "calib": eval_q_hat_coverage(cal_anchor, cal_actual, c_lo_raw, c_hi_raw, 0.0),
            "new_unseen": eval_q_hat_coverage(unseen_anchor, unseen_actual, unseen_t_lo_raw, unseen_t_hi_raw, 0.0),
        },
        "frozen_deployed_q_hat": {
            "q_hat": round(frozen_q, 6),
            "calib": eval_q_hat_coverage(cal_anchor, cal_actual, c_lo_raw, c_hi_raw, frozen_q),
            "new_unseen": eval_q_hat_coverage(unseen_anchor, unseen_actual, unseen_t_lo_raw, unseen_t_hi_raw, frozen_q),
        },
        "min_q_hat_for_78pct_on_calib": {
            "q_hat": round(cal_q78, 6),
            "calib": eval_q_hat_coverage(cal_anchor, cal_actual, c_lo_raw, c_hi_raw, cal_q78),
            "new_unseen": eval_q_hat_coverage(unseen_anchor, unseen_actual, unseen_t_lo_raw, unseen_t_hi_raw, cal_q78),
        },
        "min_q_hat_for_78pct_on_new_unseen_diagnostic": {
            "post_hoc_diagnostic_only": True,
            "q_hat": round(unseen_q78, 6),
            "corresponding_calib_coverage_pct": unseen_q78_cal_pct,
            "calib": eval_q_hat_coverage(cal_anchor, cal_actual, c_lo_raw, c_hi_raw, unseen_q78),
            "new_unseen": eval_q_hat_coverage(unseen_anchor, unseen_actual, unseen_t_lo_raw, unseen_t_hi_raw, unseen_q78),
        },
        "min_q_hat_for_80pct_on_new_unseen_diagnostic": {
            "post_hoc_diagnostic_only": True,
            "q_hat": round(unseen_q80, 6),
            "corresponding_calib_coverage_pct": unseen_q80_cal_pct,
            "calib": eval_q_hat_coverage(cal_anchor, cal_actual, c_lo_raw, c_hi_raw, unseen_q80),
            "new_unseen": eval_q_hat_coverage(unseen_anchor, unseen_actual, unseen_t_lo_raw, unseen_t_hi_raw, unseen_q80),
        },
        "calib_target_level_sweep": sweep,
    }


def evaluate_predictions_summary(out_df: pd.DataFrame) -> dict[str, Any]:
    actual = out_df["actual_views"].to_numpy(float)
    p50 = out_df["pred_views_q50"].to_numpy(float)
    plo = out_df["pred_views_low80"].to_numpy(float)
    phi = out_df["pred_views_high80"].to_numpy(float)
    b_mean = out_df["baseline_recent_mean"].to_numpy(float)
    b_med = out_df["baseline_recent_med"].to_numpy(float)

    overall = {
        "model": calc_metrics(actual, p50, plo, phi),
        "recent_average": calc_metrics(actual, b_mean),
        "recent_median": calc_metrics(actual, b_med),
    }

    ly = np.log1p(np.maximum(actual, 0.0))
    ae_m = np.abs(ly - np.log1p(np.maximum(p50, 0.0)))
    ae_med = np.abs(ly - np.log1p(np.maximum(b_med, 0.0)))
    w2_m = ((p50 >= actual * 0.5) & (p50 <= actual * 2.0)).astype(float) * 100.0
    w2_med = ((b_med >= actual * 0.5) & (b_med <= actual * 2.0)).astype(float) * 100.0

    boot = {
        "log_mae": creator_bootstrap_diff(out_df["creator_id"], ae_m, ae_med, lower_is_better=True),
        "within_2x_pp": creator_bootstrap_diff(out_df["creator_id"], w2_m, w2_med, lower_is_better=False),
    }

    per_niche: dict[str, Any] = {}
    for niche in sorted(out_df["niche"].unique().tolist()):
        sub = out_df[out_df["niche"] == niche]
        per_niche[niche] = {
            "n_posts": int(len(sub)),
            "n_creators": int(sub["creator_id"].nunique()),
            "model": calc_metrics(
                sub["actual_views"].to_numpy(float),
                sub["pred_views_q50"].to_numpy(float),
                sub["pred_views_low80"].to_numpy(float),
                sub["pred_views_high80"].to_numpy(float),
            ),
            "recent_average": calc_metrics(
                sub["actual_views"].to_numpy(float),
                sub["baseline_recent_mean"].to_numpy(float),
            ),
            "recent_median": calc_metrics(
                sub["actual_views"].to_numpy(float),
                sub["baseline_recent_med"].to_numpy(float),
            ),
        }

    return {"overall": overall, "bootstrap_model_minus_recent_median": boot, "per_niche": per_niche}


def main() -> None:
    parser = argparse.ArgumentParser(description="Standalone non-destructive v4 unseen evaluation.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--prepare-cache-unseen",
        action="store_true",
        help="Extract isolated zero-title unseen slice from untouched .private_raw_cache/ and evaluate it.",
    )
    mode.add_argument(
        "--posts-csv",
        type=Path,
        help="Path to an external zero-title anonymized unseen posts CSV.",
    )
    parser.add_argument("--creators-csv", type=Path, default=None, help="Optional zero-title creators CSV.")
    parser.add_argument(
        "--history-posts-csv",
        type=Path,
        default=None,
        help="Optional prior-history zero-title posts CSV for causal features on existing creators.",
    )
    parser.add_argument("--unseen-creators-out", type=Path, default=DEFAULT_UNSEEN_CREATORS_OUT)
    parser.add_argument("--unseen-posts-out", type=Path, default=DEFAULT_UNSEEN_POSTS_OUT)
    parser.add_argument("--output-json", type=Path, default=DEFAULT_RESULTS_OUT)
    parser.add_argument("--output-preds", type=Path, default=DEFAULT_PREDS_OUT)
    args = parser.parse_args()

    os.chdir(ROOT)
    if args.output_json.resolve() in PROTECTED_PATHS or args.output_preds.resolve() in PROTECTED_PATHS:
        raise RuntimeError("Refusing to overwrite a protected artifact file!")

    # 1) Verify locked artifacts before doing anything
    lock_info = verify_locked_artifacts()
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    part2_ref = json.loads(PART2_PATH.read_text(encoding="utf-8"))
    calib_start = pd.Timestamp(lock["cutoff_dates_utc"]["calib_start_inclusive"])
    test_cutoff = pd.Timestamp(lock["cutoff_dates_utc"]["blind_holdout_start_inclusive"])
    blind_max_dt = pd.Timestamp(lock["cutoff_dates_utc"]["data_max"])

    # 2) Load frozen v4 model and assert subscriber_count_in_ml_features = false
    meta = json.loads((ARTIFACT_DIR / "intel_v4_meta.json").read_text(encoding="utf-8"))
    sub_feats = [c for c in meta["feature_cols"] if SUBSCRIBER_FEATURE_PAT.search(c)]
    if sub_feats:
        raise RuntimeError(f"Subscriber feature found in ML feature_cols: {sub_feats}")
    m10 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q10.txt"))
    m50 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q50.txt"))
    m90 = lgb.Booster(model_file=str(ARTIFACT_DIR / "lgb_q90.txt"))
    frozen_q = float(meta["cqr_q_hat"])

    # 3) Run existing leakage unit test on the main v4 dataset first
    main_posts = pd.read_csv(MAIN_POSTS_PATH)
    main_posts["published_dt"] = pd.to_datetime(main_posts["published_at"], utc=True)
    main_leak_ok = bool(run_leakage_unit_test(main_posts, calib_start, test_cutoff))

    # 4) Load or extract isolated unseen slice
    immature_df = pd.DataFrame()
    if args.prepare_cache_unseen:
        creators_df, unseen_posts, immature_df, source_meta = prepare_cache_unseen_slices(
            args.unseen_creators_out,
            args.unseen_posts_out,
            blind_max_dt,
        )
        history_df = None
        privacy_reports = [
            scan_file_privacy(args.unseen_creators_out),
            scan_file_privacy(args.unseen_posts_out),
        ]
    else:
        unseen_posts = pd.read_csv(args.posts_csv)
        missing_cols = sorted(REQUIRED_POST_COLS - set(unseen_posts.columns))
        if missing_cols:
            raise RuntimeError(f"Unseen posts CSV missing required columns: {missing_cols}")
        privacy_reports = [scan_file_privacy(args.posts_csv)]
        creators_df = pd.read_csv(args.creators_csv) if args.creators_csv else pd.DataFrame()
        if args.creators_csv:
            privacy_reports.append(scan_file_privacy(args.creators_csv))
        history_df = pd.read_csv(args.history_posts_csv) if args.history_posts_csv else None
        if args.history_posts_csv:
            privacy_reports.append(scan_file_privacy(args.history_posts_csv))

        # Check zero overlap with locked Blind Holdout posts
        locked_holdout_ids = set(
            main_posts.loc[main_posts["published_dt"] >= test_cutoff, "post_id"].astype(str).tolist()
        )
        overlap_ids = locked_holdout_ids & set(unseen_posts["post_id"].astype(str).tolist())
        if overlap_ids:
            raise RuntimeError(f"Unseen slice overlaps {len(overlap_ids)} locked Blind Holdout post_ids!")
        source_meta = {
            "source": str(args.posts_csv),
            "creators_csv": str(args.creators_csv) if args.creators_csv else None,
            "history_posts_csv": str(args.history_posts_csv) if args.history_posts_csv else None,
            "unseen_creators_count": int(unseen_posts["creator_id"].nunique()),
            "unseen_mature_posts_count": int(len(unseen_posts)),
            "date_range_utc": [str(unseen_posts["published_at"].min()), str(unseen_posts["published_at"].max())],
            "niches_present": sorted(unseen_posts["niche"].astype(str).unique().tolist()),
            "niches_missing": sorted(set(ALL_7_NICHES) - set(unseen_posts["niche"].astype(str).unique().tolist())),
            "post_overlap_with_locked_holdout": 0,
        }

    # 5) Run existing leakage unit test directly on the unseen slice as well
    unseen_for_leak = unseen_posts.copy()
    unseen_for_leak["published_dt"] = pd.to_datetime(unseen_for_leak["published_at"], utc=True)
    unseen_leak_ok = bool(run_leakage_unit_test(unseen_for_leak, calib_start, test_cutoff))

    # 6) Compute strictly causal features & score frozen model (single pass)
    feat_unseen = build_causal_features_for_slice(unseen_posts, history_df, calib_start, test_cutoff)
    preds_df, t_lo_raw, t_hi_raw, nonconf_unseen, anchor_unseen = score_frozen_model(
        feat_unseen, meta, m10, m50, m90, frozen_q
    )
    preds_df.to_csv(args.output_preds, index=False, encoding="utf-8")
    privacy_reports.append(scan_file_privacy(args.output_preds))

    eval_summary = evaluate_predictions_summary(preds_df)
    unseen_actual = preds_df["actual_views"].to_numpy(float)

    # 7) Optional secondary diagnostic: post-holdout (<7d immature) slice from 402 creators
    immature_diag: dict[str, Any] | None = None
    if len(immature_df):
        feat_imm = build_causal_features_for_slice(
            immature_df,
            main_posts.drop(columns=["published_dt"]),
            calib_start,
            test_cutoff,
        )
        imm_preds, imm_tlo, imm_thi, _, imm_anchor = score_frozen_model(
            feat_imm, meta, m10, m50, m90, frozen_q
        )
        age_map = dict(zip(immature_df["post_id"].astype(str), immature_df["post_age_days"].astype(float)))
        imm_preds["post_age_days"] = imm_preds["post_id"].astype(str).map(age_map)
        imm_overall = {
            "model": calc_metrics(
                imm_preds["actual_views"].to_numpy(float),
                imm_preds["pred_views_q50"].to_numpy(float),
                imm_preds["pred_views_low80"].to_numpy(float),
                imm_preds["pred_views_high80"].to_numpy(float),
            ),
            "recent_average": calc_metrics(
                imm_preds["actual_views"].to_numpy(float),
                imm_preds["baseline_recent_mean"].to_numpy(float),
            ),
            "recent_median": calc_metrics(
                imm_preds["actual_views"].to_numpy(float),
                imm_preds["baseline_recent_med"].to_numpy(float),
            ),
        }
        buckets = {}
        for b_name, mask in [
            ("age_4_to_6_9_days", imm_preds["post_age_days"] >= 4.0),
            ("age_2_to_3_9_days", (imm_preds["post_age_days"] >= 2.0) & (imm_preds["post_age_days"] < 4.0)),
            ("age_lt_2_days", imm_preds["post_age_days"] < 2.0),
        ]:
            sub = imm_preds[mask]
            if len(sub):
                buckets[b_name] = {
                    "n_posts": int(len(sub)),
                    "n_creators": int(sub["creator_id"].nunique()),
                    "model": calc_metrics(
                        sub["actual_views"].to_numpy(float),
                        sub["pred_views_q50"].to_numpy(float),
                        sub["pred_views_low80"].to_numpy(float),
                        sub["pred_views_high80"].to_numpy(float),
                    ),
                    "recent_median": calc_metrics(
                        sub["actual_views"].to_numpy(float),
                        sub["baseline_recent_med"].to_numpy(float),
                    ),
                }
        immature_diag = {
            "is_mature_7d": False,
            "comparable_to_mature_holdout": False,
            "warning": (
                "IMMATURE POSTS (<7 days old at 2026-12-30 snapshot). Views are still accumulating, "
                "which systematically biases actual views below mature 7d+ predictions. Reported solely "
                "as a separate diagnostic; NOT included in headline metrics or saved CSVs."
            ),
            "n_posts": int(len(imm_preds)),
            "n_creators": int(imm_preds["creator_id"].nunique()),
            "date_range_utc": [str(imm_preds["published_at"].min()), str(imm_preds["published_at"].max())],
            "overall": imm_overall,
            "by_age_bucket": buckets,
        }

    # 8) Calibration q_hat check (read-only, separate from locked holdout 77.57%)
    qhat_check = build_calibration_qhat_check(
        meta=meta,
        m10=m10,
        m50=m50,
        m90=m90,
        unseen_anchor=anchor_unseen,
        unseen_actual=unseen_actual,
        unseen_t_lo_raw=t_lo_raw,
        unseen_t_hi_raw=t_hi_raw,
        unseen_nonconf=nonconf_unseen,
        locked_holdout_ref=part2_ref["v4_full_blind_holdout"],
    )

    # 9) Verify protected files remained bit-for-bit untouched
    hashes_after = snapshot_protected_hashes()
    protected_unchanged = hashes_after == lock_info["protected_hashes_before"]
    if not protected_unchanged:
        raise RuntimeError("ERROR: One or more protected files changed during execution!")

    raw_cov = float(
        np.mean(
            (unseen_actual >= np.expm1(np.clip(anchor_unseen + t_lo_raw, 0.0, 22.0)))
            & (unseen_actual <= np.expm1(np.clip(anchor_unseen + t_hi_raw, 0.0, 22.0)))
        )
        * 100.0
    )

    results = {
        "evaluation_type": "standalone_new_unseen_slice_v4",
        "run_timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_model_dir": "ml/artifacts_v4",
        "locked_holdout_preservation": {
            "blind_holdout_post_ids_sha256": lock_info["blind_holdout_post_ids_sha256"],
            "blind_holdout_posts_count": lock_info["blind_holdout_posts_count"],
            "blind_holdout_window": lock_info["blind_holdout_window"],
            "all_protected_files_bit_identical": protected_unchanged,
            "protected_files_checked": len(hashes_after),
        },
        "privacy_and_leakage_checks": {
            "subscriber_count_in_ml_features": False,
            "subscriber_cols_in_feature_cols": sub_feats,
            "leakage_unit_test_main_402_passed": main_leak_ok,
            "leakage_unit_test_new_unseen_passed": unseen_leak_ok,
            "zero_title_privacy_reports": privacy_reports,
        },
        "unseen_slice_metadata": source_meta,
        "feature_ready_counts": {
            "raw_posts": int(len(unseen_posts)),
            "evaluated_feature_ready_posts": int(len(preds_df)),
            "dropped_first_3_prior_posts_per_creator": int(len(unseen_posts) - len(preds_df)),
            "evaluated_creators": int(preds_df["creator_id"].nunique()),
            "predictions_saved_to": str(args.output_preds.relative_to(ROOT)).replace("\\", "/"),
        },
        "new_unseen_mature_evaluation": {
            "cqr_q_hat_frozen": round(frozen_q, 6),
            "raw_quantile_cov_pct": round(raw_cov, 2),
            **eval_summary,
        },
        "calibration_q_hat_check": qhat_check,
        "immature_post_holdout_diagnostic": immature_diag,
    }

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    # Verify the output JSON itself contains zero privacy leaks
    out_txt = args.output_json.read_text(encoding="utf-8")
    for p_name, pat in PRIVACY_PATTERNS.items():
        if p_name == "phone":
            continue
        cnt = len(pat.findall(out_txt))
        if cnt > 0:
            raise RuntimeError(f"PRIVACY VIOLATION ({args.output_json.name}): {p_name} hits={cnt}")

    print("=== STANDALONE NEW-UNSEEN EVALUATION COMPLETE ===")
    print(f"Protected files bit-identical : {protected_unchanged} ({len(hashes_after)} files)")
    print(f"Blind Holdout SHA-256 verified: {lock_info['blind_holdout_post_ids_sha256']}")
    print(f"subscriber_count_in_ml_features: False | leakage_unit_test: main={main_leak_ok}, unseen={unseen_leak_ok}")
    print(f"Unseen slice: n_raw={len(unseen_posts)}, n_eval={len(preds_df)}, creators={preds_df['creator_id'].nunique()}")
    print("\n--- NEW UNSEEN MATURE SLICE METRICS (frozen q_hat=0.083451) ---")
    for label, key in [
        ("LightGBM + CQR (v4)", "model"),
        ("Recent Average (10)", "recent_average"),
        ("Recent Median (10)", "recent_median"),
    ]:
        m = eval_summary["overall"][key]
        cov_s = f"{m['coverage_80_pct']:.2f}% (H/L {m['median_hl_width']}x)" if m["coverage_80_pct"] is not None else "N/A"
        print(
            f"  {label:<20} | n={m['n']:>4} | Log-MAE={m['log_mae']:.4f} | "
            f"MdAPE={m['mdape_pct']:.2f}% | W2x={m['within_2x_pct']:.2f}% | Cov={cov_s}"
        )
    print(f"  Raw pre-CQR coverage: {raw_cov:.2f}%")
    print(f"  Bootstrap Model - Recent Med Log-MAE: {eval_summary['bootstrap_model_minus_recent_median']['log_mae']}")
    print("\n--- CALIBRATION q_hat CHECK (SEPARATE POST-LOCK CHECK) ---")
    print(f"  Locked Holdout ref (read-only): cov={qhat_check['locked_holdout_reference_read_only']['coverage_80_pct']}% at q_hat={frozen_q:.6f}")
    print(f"  Frozen q_hat={frozen_q:.6f} -> calib={qhat_check['frozen_deployed_q_hat']['calib']['coverage_pct']}% (H/L {qhat_check['frozen_deployed_q_hat']['calib']['median_hl_width']}x) | unseen={qhat_check['frozen_deployed_q_hat']['new_unseen']['coverage_pct']}% (H/L {qhat_check['frozen_deployed_q_hat']['new_unseen']['median_hl_width']}x)")
    c78 = qhat_check["min_q_hat_for_78pct_on_calib"]
    print(f"  Min q_hat for >=78% on calib: q_hat={c78['q_hat']:.6f} -> calib={c78['calib']['coverage_pct']}% (H/L {c78['calib']['median_hl_width']}x) | unseen={c78['new_unseen']['coverage_pct']}% (H/L {c78['new_unseen']['median_hl_width']}x)")
    u78 = qhat_check["min_q_hat_for_78pct_on_new_unseen_diagnostic"]
    print(f"  Min q_hat for >=78% on unseen (diag only): q_hat={u78['q_hat']:.6f} (calib eq={u78['corresponding_calib_coverage_pct']}%) -> calib={u78['calib']['coverage_pct']}% | unseen={u78['new_unseen']['coverage_pct']}% (H/L {u78['new_unseen']['median_hl_width']}x)")
    if immature_diag:
        im = immature_diag["overall"]["model"]
        print(f"\n--- IMMATURE <7d POST-HOLDOUT DIAGNOSTIC (NOT COMPARABLE TO 7d+ HOLDOUT) ---")
        print(f"  n={im['n']} ({immature_diag['n_creators']}c) | {immature_diag['date_range_utc'][0]} to {immature_diag['date_range_utc'][1]}")
        print(f"  Model: Log-MAE={im['log_mae']:.4f} | MdAPE={im['mdape_pct']:.2f}% | W2x={im['within_2x_pct']:.2f}% | Cov={im['coverage_80_pct']:.2f}% | H/L={im['median_hl_width']}x")
    print(f"\nSaved JSON: {args.output_json}")
    print(f"Saved Preds: {args.output_preds}")


if __name__ == "__main__":
    main()
