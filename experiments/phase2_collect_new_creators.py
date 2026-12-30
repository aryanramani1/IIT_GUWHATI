"""
Phase 2: Collect brand-new Indian YouTube creators NOT present in C01..C55.
Strict zero-overlap verification against data/posts_anonymized.csv using (published_at, title_clean)
and timestamp fingerprints. Saves anonymized files strictly inside D:\\spend-it-right\\experiments\\.
Never prints API keys. Never modifies any file outside experiments\\.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import scripts.collect_dataset as cd

EXP_DIR = ROOT / "experiments"
EXP_DIR.mkdir(parents=True, exist_ok=True)

# Disjoint/broader queries across the exact same 4 niches to discover fresh creators
NEW_NICHE_QUERIES = {
    "skincare_beauty": [
        "moisturizer review oily skin India",
        "niacinamide serum honest review India",
        "affordable makeup skincare India",
        "acne routine dermatologist India",
    ],
    "fitness_wellness": [
        "creatine review India lab tested",
        "fat loss diet plan Indian vegetarian",
        "gym workout split beginners India",
        "strength training Indian fitness",
    ],
    "college_lifestyle": [
        "IIT NIT college vlog India",
        "placement preparation coding student India",
        "budget hostel room makeover India",
        "study with me exam vlog India",
    ],
    "tech_gadgets": [
        "TWS earbuds review under 2000 India",
        "camera phone comparison under 30000 India",
        "desk setup gadgets India budget",
        "AI tools productivity India students",
    ],
}

TARGET_NEW_PER_NICHE = 15  # Target ~50-60 total valid fresh creators


def norm_title(t: str) -> str:
    return re.sub(r"\W+", "", str(t or "").lower())[:40]


def build_existing_fingerprints() -> tuple[set[tuple[str, str]], dict[str, set[str]]]:
    posts = pd.read_csv(ROOT / "data" / "posts_anonymized.csv")
    pub_title_fps: set[tuple[str, str]] = set()
    ts_by_creator: dict[str, set[str]] = {}
    for _, r in posts.iterrows():
        pub = str(r["published_at"])
        cid = str(r["creator_id"])
        pub_title_fps.add((pub, norm_title(r["title_clean"])))
        ts_by_creator.setdefault(cid, set()).add(pub)
    return pub_title_fps, ts_by_creator


def overlaps_existing(raw_posts: list[dict], pub_title_fps: set[tuple[str, str]], ts_by_creator: dict[str, set[str]]) -> bool:
    for p in raw_posts:
        fp = (str(p["published_at"]), norm_title(p["title_clean"]))
        if fp in pub_title_fps:
            return True
    p_ts = {str(p["published_at"]) for p in raw_posts}
    for existing_ts in ts_by_creator.values():
        if len(p_ts & existing_ts) >= 2:
            return True
    return False


def discover_fresh_channels(target_per_niche: int = TARGET_NEW_PER_NICHE) -> dict[str, list[dict]]:
    niche_candidates: dict[str, set[str]] = {n: set() for n in NEW_NICHE_QUERIES}
    all_seen: set[str] = set()

    for niche, queries in NEW_NICHE_QUERIES.items():
        for q in queries:
            data = cd.yt_get(
                "search",
                {
                    "part": "snippet",
                    "q": q,
                    "type": "video",
                    "maxResults": 50,
                    "regionCode": "IN",
                    "order": "relevance",
                },
            )
            for it in data.get("items", []):
                ch_id = it["snippet"]["channelId"]
                if ch_id not in all_seen:
                    niche_candidates[niche].add(ch_id)
                    all_seen.add(ch_id)

    valid_by_niche: dict[str, list[dict]] = {}
    for niche, ch_ids in niche_candidates.items():
        ch_list = list(ch_ids)
        valid_channels = []
        for i in range(0, len(ch_list), 50):
            batch = ch_list[i : i + 50]
            data = cd.yt_get(
                "channels",
                {"part": "snippet,contentDetails,statistics", "id": ",".join(batch)},
            )
            for ch in data.get("items", []):
                stats = ch.get("statistics", {})
                if stats.get("hiddenSubscriberCount", False):
                    continue
                subs = int(stats.get("subscriberCount", 0))
                vids = int(stats.get("videoCount", 0))
                if 5_000 <= subs <= 8_000_000 and vids >= 40:
                    uploads_id = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
                    if uploads_id:
                        valid_channels.append({
                            "channel_id": ch["id"],
                            "channel_title": ch["snippet"].get("title", ""),
                            "custom_url": ch["snippet"].get("customUrl", ""),
                            "uploads_id": uploads_id,
                            "primary_niche": niche,
                            "subscriber_count_snapshot": subs,
                            "channel_video_count_snapshot": vids,
                        })
        valid_channels.sort(key=lambda x: x["subscriber_count_snapshot"])
        valid_by_niche[niche] = valid_channels
        print(f"  Discovered {niche}: {len(valid_channels)} valid candidates")
    return valid_by_niche


def main() -> None:
    # Ensure API key loaded silently without printing
    load_dotenv(ROOT / ".env")
    if not os.getenv("YOUTUBE_API_KEY"):
        raise RuntimeError("YOUTUBE_API_KEY missing from .env")
    cd.API_KEY = os.getenv("YOUTUBE_API_KEY")

    pub_title_fps, ts_by_creator = build_existing_fingerprints()
    print(f"Loaded fingerprints for {len(ts_by_creator)} existing creators ({len(pub_title_fps)} posts).")

    valid_by_niche = discover_fresh_channels(TARGET_NEW_PER_NICHE)

    valid_new_creators: list[dict] = []
    all_new_posts: list[dict] = []
    rejected_overlap = 0
    rejected_short_history = 0
    raw_names_for_audit: list[str] = []

    for niche, candidates in valid_by_niche.items():
        # Spread evenly across size tiers by interleaving from sorted list
        indices = []
        n = len(candidates)
        if n > 0:
            # Round-robin spread indices so we sample all tiers if we stop at target_per_niche
            step = max(1, n // max(1, TARGET_NEW_PER_NICHE * 2))
            seen_idx = set()
            for offset in range(step):
                for idx in range(offset, n, step):
                    if idx not in seen_idx:
                        indices.append(idx)
                        seen_idx.add(idx)

        niche_kept = 0
        for idx in indices:
            if niche_kept >= TARGET_NEW_PER_NICHE:
                break
            ch = candidates[idx]
            posts = cd.fetch_channel_posts(ch, max_videos=75)
            if len(posts) < 20:
                rejected_short_history += 1
                continue
            dates = [datetime.fromisoformat(p["published_at"].replace("Z", "+00:00")) for p in posts]
            span_days = (max(dates) - min(dates)).days
            if span_days < 90:
                rejected_short_history += 1
                continue
            if overlaps_existing(posts, pub_title_fps, ts_by_creator):
                rejected_overlap += 1
                continue

            # Check also we have pre-2026-06-05 or pre-2026-10-25 posts cleanly (same rule as collect_dataset.py)
            valid_new_creators.append(ch)
            all_new_posts.extend(posts)
            raw_names_for_audit.append(ch["channel_title"])
            niche_kept += 1

        print(f"  Kept {niche}: {niche_kept} fresh non-overlapping creators")

    if len(valid_new_creators) == 0:
        raise RuntimeError("No new creators collected!")

    ch_to_anon = {ch["channel_id"]: f"N{i:02d}" for i, ch in enumerate(valid_new_creators, start=1)}
    snap_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    creators_rows = []
    for ch in valid_new_creators:
        subs = int(ch["subscriber_count_snapshot"])
        creators_rows.append({
            "creator_id": ch_to_anon[ch["channel_id"]],
            "primary_niche": ch["primary_niche"],
            "subscriber_count_snapshot": subs,
            "subscriber_tier": cd.subscriber_tier(subs),
            "channel_video_count_snapshot": int(ch["channel_video_count_snapshot"]),
            "snapshot_date": snap_date,
        })

    posts_df = pd.DataFrame(all_new_posts)
    posts_df["creator_id"] = posts_df["raw_channel_id"].map(ch_to_anon)
    posts_df = posts_df.drop(columns=["raw_channel_id"])
    posts_df = posts_df.sort_values(["published_at", "creator_id"]).reset_index(drop=True)
    posts_df.insert(0, "post_id", [f"NP{i:05d}" for i in range(1, len(posts_df) + 1)])

    creators_df = pd.DataFrame(creators_rows)

    # Double-check zero overlap with existing dataset
    overlap_check = 0
    for _, r in posts_df.iterrows():
        if (str(r["published_at"]), norm_title(r["title_clean"])) in pub_title_fps:
            overlap_check += 1
    assert overlap_check == 0, f"Overlap detected after filtering: {overlap_check}"

    # Privacy name leak check
    title_blob = " ".join(posts_df["title_clean"].fillna("").tolist()).lower()
    leaked_names = [nm for nm in raw_names_for_audit if len(nm.strip()) >= 4 and nm.strip().lower() in title_blob]

    posts_df.to_csv(EXP_DIR / "new_posts_anonymized.csv", index=False, encoding="utf-8")
    creators_df.to_csv(EXP_DIR / "new_creators_anonymized.csv", index=False, encoding="utf-8")

    dt_series = pd.to_datetime(posts_df["published_at"], utc=True)
    pre_oct25 = posts_df[dt_series < pd.Timestamp("2026-10-25T00:00:00Z")]
    audit = {
        "snapshot_date_utc": snap_date,
        "new_creators_count": int(len(creators_df)),
        "new_posts_count": int(len(posts_df)),
        "pre_2026_10_25_posts": int(len(pre_oct25)),
        "date_min": str(dt_series.min()),
        "date_max": str(dt_series.max()),
        "rejected_existing_overlap": int(rejected_overlap),
        "rejected_short_history": int(rejected_short_history),
        "post_collection_overlap_matches": int(overlap_check),
        "privacy_name_leaks": int(len(leaked_names)),
        "niches": creators_df["primary_niche"].value_counts().to_dict(),
        "tiers": creators_df["subscriber_tier"].value_counts().to_dict(),
        "queries_used": NEW_NICHE_QUERIES,
    }
    with open(EXP_DIR / "new_collection_audit.json", "w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2)

    print("\n=== NEW CREATOR COLLECTION SUMMARY ===")
    print(json.dumps({k: v for k, v in audit.items() if k != "queries_used"}, indent=2))


if __name__ == "__main__":
    main()
