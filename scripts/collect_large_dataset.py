"""
PART 1: Large Privacy-First YouTube Dataset Collector for D:\\sir-v4.

Stores ALL raw API responses and checkpoints strictly inside D:\\sir-v4\\.private_raw_cache\\.
Hard quota budget: <= 9,200 YouTube Data API v3 units (single day free quota).
Never prints .env or API keys. Checkpoints after every search query, every channels
batch, and every 10 fetched channels (plus per-channel raw JSON on disk).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".private_raw_cache"
SEARCH_DIR = CACHE_DIR / "search_results"
VIDEOS_DIR = CACHE_DIR / "videos_raw"
LEDGER_PATH = CACHE_DIR / "quota_ledger.json"
CHANNELS_RAW_PATH = CACHE_DIR / "channels_raw.json"
SELECTED_PATH = CACHE_DIR / "selected_creators.json"
FETCH_PROGRESS_PATH = CACHE_DIR / "fetch_progress.json"

BASE_URL = "https://www.googleapis.com/youtube/v3"
HARD_QUOTA_CAP = 9_200
MAX_SEARCH_CALLS = 42  # <= 4,200 units
TARGET_CREATORS_TOTAL = 420  # target 350-450 unique creators
MAX_VIDEOS_PER_CREATOR = 180  # 150-200 recent videos per creator

# 7 Indian consumer niches x 6 queries = 42 search.list calls exact (4,200 units)
NICHE_QUERIES: dict[str, list[str]] = {
    "skincare_beauty": [
        "sunscreen review India",
        "skincare routine college India",
        "best face wash dermatologist India",
        "acne serum skincare India",
        "affordable makeup tutorial India",
        "hair fall shampoo review India",
    ],
    "tech_gadgets": [
        "best budget laptop students India",
        "smartphone review under 20000 India",
        "tech gadgets college students India",
        "best earbuds tws under 2000 India",
        "AI tools productivity India",
        "smartwatch review under 3000 India",
    ],
    "fitness_nutrition": [
        "whey protein review India",
        "college hostel gym diet India",
        "home workout beginners India",
        "fat loss diet plan Indian",
        "creatine supplement review India",
        "high protein vegetarian meals India",
    ],
    "finance_student": [
        "personal finance students India",
        "mutual fund SIP beginners India",
        "budgeting tips college students India",
        "credit card beginners India",
        "stock market basics India Hindi",
        "side hustle college students India",
    ],
    "cooking_food": [
        "easy Indian recipes beginners",
        "quick hostel cooking recipes India",
        "healthy meal prep Indian",
        "street food recipe at home India",
        "10 minute breakfast recipes India",
        "high protein paneer recipes India",
    ],
    "college_education": [
        "college hostel vlog India",
        "day in my life engineering college India",
        "student study routine productivity India",
        "placement preparation coding roadmap India",
        "exam preparation tips JEE NEET GATE",
        "MBA CAT career advice India",
    ],
    "fashion_lifestyle": [
        "mens fashion budget outfit India",
        "college outfit ideas India haul",
        "myntra meesho haul review India",
        "wardrobe essentials India",
        "daily lifestyle vlog India",
        "grooming tips men India",
    ],
}

ENDPOINT_COSTS = {
    "search": 100,
    "channels": 1,
    "playlistItems": 1,
    "videos": 1,
}


def load_api_key() -> str:
    # Prefer process environment (allows passing key in-memory without modifying .env)
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if key:
        return key
    load_dotenv(ROOT / ".env", override=False)
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise SystemExit("ERROR: YOUTUBE_API_KEY not found in environment or D:\\sir-v4\\.env (key not printed).")
    return key


def ensure_dirs() -> None:
    for d in (CACHE_DIR, SEARCH_DIR, VIDEOS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class QuotaTracker:
    def __init__(self, path: Path, cap: int = HARD_QUOTA_CAP):
        self.path = path
        self.cap = cap
        data = load_json(path, None)
        if data is None:
            data = {
                "snapshot_date_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                "started_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "hard_cap_units": cap,
                "units_used": 0,
                "calls_by_endpoint": {"search": 0, "channels": 0, "playlistItems": 0, "videos": 0},
                "units_by_endpoint": {"search": 0, "channels": 0, "playlistItems": 0, "videos": 0},
            }
        self.data = data

    @property
    def units_used(self) -> int:
        return int(self.data["units_used"])

    def can_spend(self, endpoint: str) -> bool:
        cost = ENDPOINT_COSTS[endpoint]
        return (self.units_used + cost) <= self.cap

    def record(self, endpoint: str) -> None:
        cost = ENDPOINT_COSTS[endpoint]
        self.data["units_used"] = self.units_used + cost
        self.data["calls_by_endpoint"][endpoint] = int(self.data["calls_by_endpoint"].get(endpoint, 0)) + 1
        self.data["units_by_endpoint"][endpoint] = int(self.data["units_by_endpoint"].get(endpoint, 0)) + cost
        self.data["updated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        save_json(self.path, self.data)


def yt_get(session: requests.Session, api_key: str, quota: QuotaTracker, endpoint: str, params: dict) -> dict:
    if not quota.can_spend(endpoint):
        raise RuntimeError(
            f"HARD QUOTA STOP: {quota.units_used} + {ENDPOINT_COSTS[endpoint]} > {quota.cap}"
        )
    req_params = dict(params)
    req_params["key"] = api_key
    for attempt in range(4):
        try:
            resp = session.get(f"{BASE_URL}/{endpoint}", params=req_params, timeout=25)
        except requests.RequestException as e:
            if attempt >= 3:
                raise RuntimeError(f"Network error after retries ({endpoint}): {type(e).__name__}: {str(e)[:180]}")
            time.sleep(2.0 * (attempt + 1))
            # Reset stale keep-alive socket pool before retrying
            try:
                session.close()
            except Exception:
                pass
            continue
        if resp.status_code == 200:
            quota.record(endpoint)
            return resp.json()
        # Quota / auth errors: do not retry blindly
        if resp.status_code in (400, 403, 429):
            try:
                msg = resp.json().get("error", {}).get("message", "")[:240]
            except Exception:
                msg = resp.text[:240]
            if resp.status_code == 429 or "quota" in msg.lower():
                raise RuntimeError(f"YouTube API quota limit ({resp.status_code}): {msg}")
            raise RuntimeError(f"YouTube API error ({resp.status_code}): {msg}")
        time.sleep(1.5 * (attempt + 1))
    resp.raise_for_status()
    return {}


def q_hash(niche: str, q: str) -> str:
    return hashlib.sha1(f"{niche}::{q}".encode("utf-8")).hexdigest()[:16]


def discover_candidates(session: requests.Session, api_key: str, quota: QuotaTracker) -> dict[str, list[str]]:
    all_queries = [(niche, q) for niche, qs in NICHE_QUERIES.items() for q in qs]
    assert len(all_queries) <= MAX_SEARCH_CALLS, f"Too many queries: {len(all_queries)} > {MAX_SEARCH_CALLS}"
    print(f"1/3: Discovering channels across {len(NICHE_QUERIES)} niches ({len(all_queries)} search.list calls max)...")

    niche_to_channels: dict[str, list[str]] = {n: [] for n in NICHE_QUERIES}
    seen_global: set[str] = set()

    for idx, (niche, q) in enumerate(all_queries, start=1):
        out_path = SEARCH_DIR / f"{q_hash(niche, q)}.json"
        if out_path.exists():
            data = load_json(out_path, {})
            cached = True
        else:
            data = yt_get(
                session,
                api_key,
                quota,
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
            save_json(out_path, {"niche": niche, "query": q, "items": data.get("items", [])})
            cached = False
        new_cnt = 0
        for it in data.get("items", []):
            ch_id = it.get("snippet", {}).get("channelId")
            if ch_id and ch_id not in seen_global:
                seen_global.add(ch_id)
                niche_to_channels[niche].append(ch_id)
                new_cnt += 1
        tag = "CACHED" if cached else "LIVE"
        print(f"  [{idx:>2}/{len(all_queries)}] {tag:<6} {niche:<18} | +{new_cnt:>2} new ch | total={len(seen_global):>4} | units={quota.units_used}")

    return niche_to_channels


def fetch_channel_metadata(
    session: requests.Session, api_key: str, quota: QuotaTracker, niche_to_channels: dict[str, list[str]]
) -> dict[str, dict]:
    print("\n2/3: Fetching channels.list metadata (1 unit / 50 channels)...")
    cache: dict[str, dict] = load_json(CHANNELS_RAW_PATH, {})
    ch_niche: dict[str, str] = {}
    missing: list[str] = []
    for niche, ids in niche_to_channels.items():
        for cid in ids:
            if cid not in ch_niche:
                ch_niche[cid] = niche
            if cid not in cache:
                missing.append(cid)

    for i in range(0, len(missing), 50):
        batch = missing[i : i + 50]
        data = yt_get(
            session,
            api_key,
            quota,
            "channels",
            {"part": "snippet,contentDetails,statistics", "id": ",".join(batch)},
        )
        for ch in data.get("items", []):
            cid = ch["id"]
            stats = ch.get("statistics", {})
            snip = ch.get("snippet", {})
            uploads = (
                ch.get("contentDetails", {})
                .get("relatedPlaylists", {})
                .get("uploads")
            )
            cache[cid] = {
                "channel_id": cid,
                "channel_title": snip.get("title", ""),
                "custom_url": snip.get("customUrl", ""),
                "country": snip.get("country", ""),
                "uploads_id": uploads or "",
                "primary_niche": ch_niche.get(cid, ""),
                "hidden_subscriber_count": bool(stats.get("hiddenSubscriberCount", False)),
                "subscriber_count_snapshot": int(stats.get("subscriberCount", 0) or 0),
                "channel_video_count_snapshot": int(stats.get("videoCount", 0) or 0),
            }
        save_json(CHANNELS_RAW_PATH, cache)
        print(f"  channels batch {i // 50 + 1}: cached={len(cache)} | units={quota.units_used}")

    # Keep only valid active public Indian creators (country blank or IN; videoCount >= 20; 2K..15M subs)
    by_niche: dict[str, list[dict]] = {n: [] for n in NICHE_QUERIES}
    for ch in cache.values():
        niche = ch.get("primary_niche")
        if niche not in by_niche:
            continue
        if ch.get("hidden_subscriber_count"):
            continue
        country = str(ch.get("country") or "").upper()
        if country and country != "IN":
            continue
        subs = int(ch.get("subscriber_count_snapshot", 0))
        vids = int(ch.get("channel_video_count_snapshot", 0))
        if not ch.get("uploads_id"):
            continue
        if 2_000 <= subs <= 15_000_000 and 20 <= vids <= 25_000:
            by_niche[niche].append(ch)

    # Balanced selection across niches & subscriber quantiles targeting 420 total creators
    n_niches = len(NICHE_QUERIES)
    base_per_niche = TARGET_CREATORS_TOTAL // n_niches
    selected: list[dict] = []
    leftovers: list[dict] = []
    for niche, items in by_niche.items():
        items.sort(key=lambda x: x["subscriber_count_snapshot"])
        if len(items) > base_per_niche:
            step = (len(items) - 1) / (base_per_niche - 1)
            idx_set = {round(j * step) for j in range(base_per_niche)}
            picked = [items[k] for k in sorted(idx_set)]
            rem = [items[k] for k in range(len(items)) if k not in idx_set]
            selected.extend(picked)
            leftovers.extend(rem)
        else:
            selected.extend(items)
        print(f"  {niche:<18}: {len(items):>3} valid -> {min(len(items), base_per_niche):>3} initial picks")

    # Fill any shortfall from leftover valid channels evenly across niches
    if len(selected) < TARGET_CREATORS_TOTAL and leftovers:
        need = TARGET_CREATORS_TOTAL - len(selected)
        leftovers.sort(key=lambda x: (x["primary_niche"], x["subscriber_count_snapshot"]))
        if len(leftovers) > need:
            step = (len(leftovers) - 1) / max(need - 1, 1)
            extra = [leftovers[round(j * step)] for j in range(need)]
        else:
            extra = leftovers
        selected.extend(extra)

    # Deduplicate safety
    uniq = {}
    for ch in selected:
        uniq[ch["channel_id"]] = ch
    # Round-robin across niches so partial progress stays balanced across all 7 niches
    buckets: dict[str, list[dict]] = {n: [] for n in NICHE_QUERIES}
    for ch in sorted(uniq.values(), key=lambda x: (x["primary_niche"], x["subscriber_count_snapshot"])):
        buckets[ch["primary_niche"]].append(ch)
    selected_final: list[dict] = []
    max_len = max((len(v) for v in buckets.values()), default=0)
    for k in range(max_len):
        for n in NICHE_QUERIES:
            if k < len(buckets[n]):
                selected_final.append(buckets[n][k])
    save_json(SELECTED_PATH, selected_final)
    print(f"  Selected total unique creators: {len(selected_final)}")
    return {c["channel_id"]: c for c in selected_final}


def parse_iso_duration(dur_str: str) -> int:
    if not dur_str:
        return 0
    m = re.match(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", dur_str)
    if not m:
        return 0
    days, hrs, mins, secs = [int(x) if x else 0 for x in m.groups()]
    return days * 86400 + hrs * 3600 + mins * 60 + secs


def fetch_videos_for_creator(
    session: requests.Session, api_key: str, quota: QuotaTracker, ch: dict, max_videos: int = MAX_VIDEOS_PER_CREATOR
) -> dict:
    cid = ch["channel_id"]
    out_file = VIDEOS_DIR / f"{cid}.json"
    if out_file.exists():
        return load_json(out_file, {"channel_id": cid, "videos": [], "cached": True})

    video_ids: list[str] = []
    page_token = None
    while len(video_ids) < max_videos:
        if not quota.can_spend("playlistItems"):
            raise RuntimeError(f"HARD QUOTA STOP at playlistItems ({quota.units_used}/{quota.cap})")
        params = {
            "part": "contentDetails",
            "playlistId": ch["uploads_id"],
            "maxResults": min(50, max_videos - len(video_ids)),
        }
        if page_token:
            params["pageToken"] = page_token
        try:
            data = yt_get(session, api_key, quota, "playlistItems", params)
        except RuntimeError as e:
            if "HARD QUOTA STOP" in str(e) or "quota" in str(e).lower():
                raise
            # Individual playlist error (e.g. deleted/empty uploads)
            break
        items = data.get("items", [])
        if not items:
            break
        for it in items:
            vid = it.get("contentDetails", {}).get("videoId")
            if vid:
                video_ids.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    raw_videos: list[dict] = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        if not quota.can_spend("videos"):
            raise RuntimeError(f"HARD QUOTA STOP at videos ({quota.units_used}/{quota.cap})")
        try:
            data = yt_get(
                session,
                api_key,
                quota,
                "videos",
                {"part": "snippet,contentDetails,statistics", "id": ",".join(batch)},
            )
        except RuntimeError as e:
            if "HARD QUOTA STOP" in str(e) or "quota" in str(e).lower():
                raise
            continue
        for v in data.get("items", []):
            snip = v.get("snippet", {})
            if snip.get("liveBroadcastContent", "none") != "none":
                continue
            stats = v.get("statistics", {})
            dur_sec = parse_iso_duration(v.get("contentDetails", {}).get("duration", ""))
            raw_videos.append(
                {
                    "video_id": v.get("id", ""),
                    "published_at": snip.get("publishedAt", ""),
                    "duration_sec": dur_sec,
                    "category_id": str(snip.get("categoryId", "0")),
                    "title": snip.get("title", ""),
                    "description": snip.get("description", ""),
                    "tags": (snip.get("tags", []) or [])[:25],
                    "views": int(stats.get("viewCount", 0) or 0),
                    "likes_raw": stats.get("likeCount"),
                    "comments_raw": stats.get("commentCount"),
                }
            )

    payload = {
        "channel_id": cid,
        "primary_niche": ch["primary_niche"],
        "video_ids_listed": len(video_ids),
        "videos_fetched": len(raw_videos),
        "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "videos": raw_videos,
    }
    save_json(out_file, payload)
    return payload


def main() -> None:
    ensure_dirs()
    api_key = load_api_key()
    quota = QuotaTracker(LEDGER_PATH, cap=HARD_QUOTA_CAP)
    session = requests.Session()

    if SELECTED_PATH.exists():
        selected_final = load_json(SELECTED_PATH, [])
        print(f"Loaded frozen selected_creators.json: {len(selected_final)} creators (0 extra discovery/channel units).")
        selected_map = {c["channel_id"]: c for c in selected_final}
    else:
        niche_to_channels = discover_candidates(session, api_key, quota)
        selected_map = fetch_channel_metadata(session, api_key, quota, niche_to_channels)

    # Check if we already have cached creators; prioritize completing up to quota cap cleanly
    selected_list = list(selected_map.values())
    progress = load_json(FETCH_PROGRESS_PATH, {"completed_channel_ids": [], "total_videos_raw": 0})
    completed_set = set(progress.get("completed_channel_ids", []))

    print(f"\n3/3: Fetching up to {MAX_VIDEOS_PER_CREATOR} recent videos for {len(selected_list)} creators (hard cap {HARD_QUOTA_CAP} units)...")
    total_raw_videos = 0
    stopped_early = False

    for idx, ch in enumerate(selected_list, start=1):
        cid = ch["channel_id"]
        # Reserve enough margin (never exceed hard cap)
        if not quota.can_spend("playlistItems"):
            print(f"  STOPPING CLEANLY at creator {idx}/{len(selected_list)} to stay <= {HARD_QUOTA_CAP} units.")
            stopped_early = True
            break
        try:
            payload = fetch_videos_for_creator(session, api_key, quota, ch, MAX_VIDEOS_PER_CREATOR)
        except RuntimeError as e:
            print(f"  STOPPING CLEANLY: {e}")
            stopped_early = True
            break

        total_raw_videos += int(payload.get("videos_fetched", len(payload.get("videos", []))))
        completed_set.add(cid)
        if idx % 10 == 0 or idx == len(selected_list):
            progress = {
                "completed_channel_ids": sorted(completed_set),
                "completed_count": len(completed_set),
                "selected_count": len(selected_list),
                "total_videos_raw": total_raw_videos,
                "stopped_early": stopped_early,
                "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            save_json(FETCH_PROGRESS_PATH, progress)
            print(
                f"  [{idx:>3}/{len(selected_list)}] completed={len(completed_set):>3} | "
                f"raw_videos={total_raw_videos:>6} | units_used={quota.units_used}/{HARD_QUOTA_CAP}",
                flush=True,
            )

    progress = {
        "completed_channel_ids": sorted(completed_set),
        "completed_count": len(completed_set),
        "selected_count": len(selected_list),
        "total_videos_raw": total_raw_videos,
        "stopped_early": stopped_early,
        "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    save_json(FETCH_PROGRESS_PATH, progress)
    print("\n=== COLLECTION SUMMARY ===")
    print(json.dumps({"quota": quota.data, "progress": {k: v for k, v in progress.items() if k != "completed_channel_ids"}}, indent=2))


if __name__ == "__main__":
    main()
