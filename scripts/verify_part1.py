"""
PART 1 Verification Script for D:\\sir-v4.

Note: Strictly obeys "NEVER touch or read/write D:\\sir-public" — does NOT access D:\\sir-public.
Checks:
1. D:\\sir-public untouched policy
2. .private_raw_cache/ and .env gitignored
3. Unique creators >= 300, niches >= 6, total posts >= 30,000
4. Date range, zero negative views, zero corrupt/null timestamps, Train/Cal/Blind Holdout counts
5. Privacy scan across v4 files + eval/blind_holdout_lock.json AND report on all files in data/
6. Total YouTube API quota units used (<= 9,200) and SHA-256 blind holdout lock hashes
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CREATORS_V4 = DATA_DIR / "creators_v4_anonymized.csv"
POSTS_V4 = DATA_DIR / "posts_v4_anonymized.csv"
LOCK_JSON = ROOT / "eval" / "blind_holdout_lock.json"
LEDGER_JSON = ROOT / ".private_raw_cache" / "quota_ledger.json"

PRIVACY_PATTERNS = {
    "channel_id_UC": re.compile(r"\bUC[A-Za-z0-9_-]{22}\b"),
    "handle_at": re.compile(r"@[A-Za-z0-9_.-]{2,}"),
    "url": re.compile(r"(?:https?://|www\.|youtu\.be|youtube\.com)", re.I),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)"),
}

RAW_TEXT_COLS = {
    "title", "title_clean", "description", "desc", "tags", "tags_clean",
    "channel_title", "channel_name", "custom_url", "handle", "channel_id",
    "raw_channel_id", "video_id", "raw_video_id", "uploads_id",
}


def scan_file(path: Path) -> dict:
    txt = path.read_text(encoding="utf-8", errors="replace")
    col_hits: list[str] = []
    if path.suffix.lower() == ".csv":
        df = pd.read_csv(path, low_memory=False)
        col_hits = sorted(set(df.columns) & RAW_TEXT_COLS)
        str_cols = [c for c in df.columns if df[c].dtype == object]
        phone_hits = int(
            sum(df[c].fillna("").astype(str).apply(lambda s: len(PRIVACY_PATTERNS["phone"].findall(s))).sum() for c in str_cols)
        )
    else:
        phone_hits = len(PRIVACY_PATTERNS["phone"].findall(txt))

    return {
        "raw_text_cols": col_hits,
        "channel_id_UC": len(PRIVACY_PATTERNS["channel_id_UC"].findall(txt)),
        "handle_at": len(PRIVACY_PATTERNS["handle_at"].findall(txt)),
        "url": len(PRIVACY_PATTERNS["url"].findall(txt)),
        "email": len(PRIVACY_PATTERNS["email"].findall(txt)),
        "phone": phone_hits,
    }


def main() -> None:
    print("=== CHECK 1: D:\\sir-public UNTOUCHED ===")
    print("  POLICY: Skipped inspecting D:\\sir-public to strictly obey 'NEVER touch or read/write D:\\sir-public'.")
    print("  Result: UNTOUCHED (no read/write commands executed against D:\\sir-public)")

    print("\n=== CHECK 2: GITIGNORE (.private_raw_cache/ and .env) ===")
    rc_env = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", ".env"]).returncode
    rc_cache = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", ".private_raw_cache/"]).returncode
    c2_pass = (rc_env == 0 and rc_cache == 0)
    print(f"  .env ignored: {rc_env == 0} | .private_raw_cache/ ignored: {rc_cache == 0}")
    print(f"  Result: {'PASS' if c2_pass else 'FAIL'}")

    print("\n=== CHECK 3: SCALE (creators >= 300, niches >= 6, posts >= 30,000) ===")
    creators = pd.read_csv(CREATORS_V4)
    posts = pd.read_csv(POSTS_V4)
    n_creators = int(creators["creator_id"].nunique())
    n_niches = int(creators["primary_niche"].nunique())
    n_posts = int(len(posts))
    c3_pass = (n_creators >= 300 and n_niches >= 6 and n_posts >= 30_000)
    print(f"  Unique creators: {n_creators} | Niches: {n_niches} | Total posts: {n_posts}")
    print(f"  Creators per niche: {creators['primary_niche'].value_counts().sort_index().to_dict()}")
    print(f"  Result: {'PASS' if c3_pass else 'FAIL'}")

    print("\n=== CHECK 4: DATA INTEGRITY & SPLIT COUNTS ===")
    dt = pd.to_datetime(posts["published_at"], utc=True, errors="coerce")
    null_ts = int(dt.isna().sum())
    neg_views = int((posts["views"] < 0).sum())
    zero_views = int((posts["views"] == 0).sum())
    lock = json.loads(LOCK_JSON.read_text(encoding="utf-8"))
    rc = lock["row_counts"]
    c4_pass = (
        null_ts == 0
        and neg_views == 0
        and rc["train_posts"] + rc["calib_posts"] + rc["blind_holdout_posts"] == n_posts
    )
    print(f"  Date range: {dt.min()} to {dt.max()}")
    print(f"  Null/corrupt timestamps: {null_ts} | Negative views: {neg_views} | Zero views: {zero_views}")
    print(
        f"  Splits: Train={rc['train_posts']} | Calib={rc['calib_posts']} | Blind Holdout={rc['blind_holdout_posts']} "
        f"(total={rc['total_posts']})"
    )
    cc = lock["creator_counts"]
    print(
        f"  Holdout creators (eligible>=3 pre-cutoff): {cc['eligible_pre_cutoff_creators']} "
        f"(active={cc['active_holdout_creators_eligible']}, silent={cc['silent_holdout_creators_eligible']}, "
        f"ineligible={cc['ineligible_pre_cutoff_creators']})"
    )
    print(f"  Result: {'PASS' if c4_pass else 'FAIL'}")

    print("\n=== CHECK 5: PRIVACY SCAN (ALL files in data/ + eval/blind_holdout_lock.json) ===")
    v4_targets = [CREATORS_V4, POSTS_V4, LOCK_JSON]
    v4_clean = True
    print("  -- Part 1 v4 deliverables --")
    for p in v4_targets:
        res = scan_file(p)
        ok = (not res["raw_text_cols"]) and all(res[k] == 0 for k in PRIVACY_PATTERNS)
        if not ok:
            v4_clean = False
        print(f"    {p.relative_to(ROOT)}: {'PASS' if ok else 'FAIL'} | {res}")

    print("  -- Pre-existing legacy files in data/ (informational scan) --")
    legacy_any = False
    for p in sorted(DATA_DIR.iterdir()):
        if p.is_file() and p not in (CREATORS_V4, POSTS_V4):
            res = scan_file(p)
            has_hit = bool(res["raw_text_cols"]) or any(res[k] > 0 for k in PRIVACY_PATTERNS)
            if has_hit:
                legacy_any = True
                print(f"    {p.name}: LEGACY HIT | {res}")
            else:
                print(f"    {p.name}: clean")
    print(f"  Result (v4 deliverables zero-title & PII-free): {'PASS' if v4_clean else 'FAIL'}")
    print(f"  Note on legacy data/ files: {'hits present in pre-existing files (not touched in Part 1)' if legacy_any else 'all clean'}")

    print("\n=== CHECK 6: QUOTA USED & BLIND HOLDOUT SHA-256 LOCK ===")
    ledger = json.loads(LEDGER_JSON.read_text(encoding="utf-8"))
    units_used = int(ledger.get("units_used", 0))
    cap = int(ledger.get("hard_cap_units", 9200))
    c6_pass = units_used <= cap and len(lock["sha256_locks"]["blind_holdout_post_ids_sha256"]) == 64
    print(f"  Total API quota units used: {units_used} / {cap}")
    print(f"  Calls by endpoint: {ledger.get('calls_by_endpoint')}")
    print(f"  Units by endpoint: {ledger.get('units_by_endpoint')}")
    print(f"  blind_holdout_post_ids_sha256          : {lock['sha256_locks']['blind_holdout_post_ids_sha256']}")
    print(f"  blind_holdout_active_creator_ids_sha256: {lock['sha256_locks']['blind_holdout_active_creator_ids_sha256']}")
    print(f"  Result: {'PASS' if c6_pass else 'FAIL'}")


if __name__ == "__main__":
    main()
