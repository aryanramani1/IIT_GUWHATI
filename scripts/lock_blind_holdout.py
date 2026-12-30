"""
PART 1: Lock Blind Holdout Split for D:\\sir-v4.

Splits data/posts_v4_anonymized.csv strictly by publish date into:
- Train
- Calibration (45 days immediately prior to blind holdout)
- Blind Holdout (latest 56 days ending at max mature post date, within 45-60 day spec)

Eligibility: pre_cutoff_posts >= 3 strictly before blind holdout cutoff.
Saves eval/blind_holdout_lock.json with cutoff dates, exact counts, active/silent
creator counts in holdout, niche counts, and SHA-256 hashes of sorted IDs.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CREATORS_PATH = ROOT / "data" / "creators_v4_anonymized.csv"
POSTS_PATH = ROOT / "data" / "posts_v4_anonymized.csv"
LOCK_PATH = ROOT / "eval" / "blind_holdout_lock.json"

HOLDOUT_DAYS = 56  # 8 full weeks (inside 45-60 day requirement)
CALIB_DAYS = 45
MIN_PRE_CUTOFF_POSTS = 3


def sha256_lines(values: list[str]) -> str:
    payload = "\n".join(sorted(values)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def main() -> None:
    creators = pd.read_csv(CREATORS_PATH)
    posts = pd.read_csv(POSTS_PATH)
    posts["published_dt"] = pd.to_datetime(posts["published_at"], utc=True)

    max_dt = posts["published_dt"].max()
    min_dt = posts["published_dt"].min()
    snapshot_date = str(posts["snapshot_date"].iloc[0])

    # Inclusive 56-day blind holdout ending on max_dt's UTC date
    holdout_cutoff = max_dt.normalize() - pd.Timedelta(days=HOLDOUT_DAYS - 1)
    calib_start = holdout_cutoff - pd.Timedelta(days=CALIB_DAYS)

    train_df = posts[posts["published_dt"] < calib_start].copy()
    calib_df = posts[(posts["published_dt"] >= calib_start) & (posts["published_dt"] < holdout_cutoff)].copy()
    holdout_df = posts[posts["published_dt"] >= holdout_cutoff].copy()

    # Strict temporal boundary assertions
    assert len(train_df) > 0 and len(calib_df) > 0 and len(holdout_df) > 0
    assert train_df["published_dt"].max() < calib_df["published_dt"].min()
    assert calib_df["published_dt"].max() < holdout_df["published_dt"].min()
    assert len(train_df) + len(calib_df) + len(holdout_df) == len(posts)

    # Creator eligibility (strictly pre-cutoff posts >= 3)
    pre_cutoff_counts = posts[posts["published_dt"] < holdout_cutoff].groupby("creator_id").size().to_dict()
    holdout_counts = holdout_df.groupby("creator_id").size().to_dict()

    all_cids = sorted(creators["creator_id"].astype(str).tolist())
    eligible_cids = [cid for cid in all_cids if int(pre_cutoff_counts.get(cid, 0)) >= MIN_PRE_CUTOFF_POSTS]
    ineligible_cids = [cid for cid in all_cids if cid not in set(eligible_cids)]
    active_holdout_cids = [cid for cid in eligible_cids if int(holdout_counts.get(cid, 0)) >= 1]
    silent_holdout_cids = [cid for cid in eligible_cids if int(holdout_counts.get(cid, 0)) == 0]

    holdout_post_ids = sorted(holdout_df["post_id"].astype(str).tolist())
    calib_post_ids = sorted(calib_df["post_id"].astype(str).tolist())
    train_post_ids = sorted(train_df["post_id"].astype(str).tolist())

    lock = {
        "lock_version": "v4_part1",
        "snapshot_date": snapshot_date,
        "min_pre_cutoff_posts_required": MIN_PRE_CUTOFF_POSTS,
        "holdout_window_days": HOLDOUT_DAYS,
        "calib_window_days": CALIB_DAYS,
        "cutoff_dates_utc": {
            "data_min": min_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "train_end_exclusive": calib_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "calib_start_inclusive": calib_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "calib_end_exclusive": holdout_cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "blind_holdout_start_inclusive": holdout_cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data_max": max_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "row_counts": {
            "total_posts": int(len(posts)),
            "train_posts": int(len(train_df)),
            "calib_posts": int(len(calib_df)),
            "blind_holdout_posts": int(len(holdout_df)),
        },
        "creator_counts": {
            "total_creators": int(len(all_cids)),
            "eligible_pre_cutoff_creators": int(len(eligible_cids)),
            "ineligible_pre_cutoff_creators": int(len(ineligible_cids)),
            "active_holdout_creators_eligible": int(len(active_holdout_cids)),
            "silent_holdout_creators_eligible": int(len(silent_holdout_cids)),
        },
        "niche_counts": {
            "creators_by_niche": creators["primary_niche"].value_counts().sort_index().to_dict(),
            "posts_total_by_niche": posts["niche"].value_counts().sort_index().to_dict(),
            "posts_train_by_niche": train_df["niche"].value_counts().sort_index().to_dict(),
            "posts_calib_by_niche": calib_df["niche"].value_counts().sort_index().to_dict(),
            "posts_holdout_by_niche": holdout_df["niche"].value_counts().sort_index().to_dict(),
        },
        "sha256_locks": {
            "blind_holdout_post_ids_sha256": sha256_lines(holdout_post_ids),
            "blind_holdout_active_creator_ids_sha256": sha256_lines(active_holdout_cids),
            "blind_holdout_eligible_creator_ids_sha256": sha256_lines(eligible_cids),
            "calib_post_ids_sha256": sha256_lines(calib_post_ids),
            "train_post_ids_sha256": sha256_lines(train_post_ids),
        },
        "warning": "DO NOT inspect blind holdout metrics during model/feature/hyperparameter tuning.",
    }

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.write_text(json.dumps(lock, indent=2), encoding="utf-8")
    print("=== BLIND HOLDOUT LOCK CREATED ===")
    print(json.dumps(lock, indent=2))


if __name__ == "__main__":
    main()
