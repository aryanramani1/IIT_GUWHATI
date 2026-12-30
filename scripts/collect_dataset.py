import os
import re
import time
import requests
import pandas as pd
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("YOUTUBE_API_KEY")
if not API_KEY:
    raise ValueError("ERROR: .env mein YOUTUBE_API_KEY nahi mili!")

BASE = "https://www.googleapis.com/youtube/v3"
SNAPSHOT_UTC = datetime.now(timezone.utc)

NICHE_QUERIES = {
    "skincare_beauty": [
        "sunscreen review India",
        "skincare routine college India",
        "best face wash dermatologist India",
    ],
    "fitness_wellness": [
        "whey protein review India",
        "college hostel gym diet India",
        "home workout beginners India",
    ],
    "college_lifestyle": [
        "college hostel vlog India",
        "day in my life engineering college India",
        "student study routine productivity India",
    ],
    "tech_gadgets": [
        "best budget laptop students India",
        "smartphone review under 20000 India",
        "tech gadgets college students India",
    ],
}

SPONSOR_REGEX = re.compile(
    r"(#ad\b|#sponsored\b|#collab\b|#partnership\b|paid promotion|sponsored by|"
    r"in collaboration with|in partnership with|use code\b|coupon code\b|"
    r"promo code\b|discount code\b|affiliate link)",
    re.IGNORECASE,
)

FORMAT_PATTERNS = [
    ("tutorial", r"\b(tutorial|how to|guide|step by step|tips|hack|hacks|beginner)\b"),
    ("review", r"\b(review|honest|unboxing|tested|worth it|pros and cons|first impression)\b"),
    ("comparison", r"\b(vs\.?|versus|comparison|compared|top \d+|best \d+)\b"),
    ("routine", r"\b(routine|day in my life|what i eat|diet plan|schedule|morning|night)\b"),
    ("vlog", r"\b(vlog|hostel|campus|college life|trip|tour|storytime)\b"),
]


def yt_get(endpoint, params):
    params = dict(params)
    params["key"] = API_KEY
    for attempt in range(3):
        resp = requests.get(f"{BASE}/{endpoint}", params=params, timeout=20)
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code in (403, 429):
            err = resp.json().get("error", {}).get("message", resp.text)
            raise RuntimeError(f"YouTube API Error ({resp.status_code}): {err}")
        time.sleep(1.5 * (attempt + 1))
    resp.raise_for_status()


def parse_iso_duration(dur_str):
    if not dur_str:
        return 0
    m = re.match(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", dur_str)
    if not m:
        return 0
    days, hrs, mins, secs = [int(x) if x else 0 for x in m.groups()]
    return days * 86400 + hrs * 3600 + mins * 60 + secs


def detect_format(title, tags_str):
    blob = f"{title} {tags_str}".lower()
    for fmt, pat in FORMAT_PATTERNS:
        if re.search(pat, blob):
            return fmt
    return "other"


def scrub_identity(text, channel_name, custom_url):
    if not text:
        return ""
    cleaned = re.sub(r"@[\w\.\-]+", "@handle", text)
    cleaned = re.sub(r"https?://\S+", "[LINK]", cleaned)
    for token in [channel_name, custom_url.lstrip("@") if custom_url else ""]:
        if token and len(token.strip()) >= 3:
            cleaned = re.sub(re.escape(token.strip()), "[CREATOR]", cleaned, flags=re.IGNORECASE)
            # Also scrub individual multi-char words if channel name has spaces and is distinctive
    return re.sub(r"\s+", " ", cleaned).strip()


def subscriber_tier(subs):
    if subs < 25_000:
        return "nano"
    if subs < 100_000:
        return "micro"
    if subs < 500_000:
        return "mid"
    if subs < 2_000_000:
        return "macro"
    return "mega"


def discover_channels(target_per_niche=20):
    print("1/3: Public channels discover kar rahe hain (4 niches)...")
    niche_candidates = {n: set() for n in NICHE_QUERIES}
    all_seen = set()

    for niche, queries in NICHE_QUERIES.items():
        for q in queries:
            data = yt_get(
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

    selected = []
    for niche, ch_ids in niche_candidates.items():
        ch_list = list(ch_ids)
        valid_channels = []
        for i in range(0, len(ch_list), 50):
            batch = ch_list[i : i + 50]
            data = yt_get(
                "channels",
                {"part": "snippet,contentDetails,statistics", "id": ",".join(batch)},
            )
            for ch in data.get("items", []):
                stats = ch.get("statistics", {})
                if stats.get("hiddenSubscriberCount", False):
                    continue
                subs = int(stats.get("subscriberCount", 0))
                vids = int(stats.get("videoCount", 0))
                # Balanced creator range: 5K to 8M subs, active history >= 40 videos
                if 5_000 <= subs <= 8_000_000 and vids >= 40:
                    uploads_id = (
                        ch.get("contentDetails", {})
                        .get("relatedPlaylists", {})
                        .get("uploads")
                    )
                    if uploads_id:
                        valid_channels.append(
                            {
                                "channel_id": ch["id"],
                                "channel_title": ch["snippet"].get("title", ""),
                                "custom_url": ch["snippet"].get("customUrl", ""),
                                "uploads_id": uploads_id,
                                "primary_niche": niche,
                                "subscriber_count_snapshot": subs,
                                "channel_video_count_snapshot": vids,
                            }
                        )

        # Sort by subscribers and pick evenly across small -> mega tiers
        valid_channels.sort(key=lambda x: x["subscriber_count_snapshot"])
        if len(valid_channels) > target_per_niche:
            step = (len(valid_channels) - 1) / (target_per_niche - 1)
            picked = [valid_channels[round(j * step)] for j in range(target_per_niche)]
        else:
            picked = valid_channels
        print(f"   - {niche}: {len(valid_channels)} valid mile -> {len(picked)} selected")
        selected.extend(picked)

    return selected


def fetch_channel_posts(ch, max_videos=75):
    video_ids = []
    page_token = None
    while len(video_ids) < max_videos:
        params = {
            "part": "contentDetails",
            "playlistId": ch["uploads_id"],
            "maxResults": min(50, max_videos - len(video_ids)),
        }
        if page_token:
            params["pageToken"] = page_token
        try:
            data = yt_get("playlistItems", params)
        except Exception:
            break
        items = data.get("items", [])
        if not items:
            break
        for it in items:
            vid = it["contentDetails"].get("videoId")
            if vid:
                video_ids.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    posts = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        try:
            data = yt_get(
                "videos",
                {"part": "snippet,contentDetails,statistics", "id": ",".join(batch)},
            )
        except Exception:
            continue

        for v in data.get("items", []):
            snip = v.get("snippet", {})
            if snip.get("liveBroadcastContent", "none") != "none":
                continue

            pub_str = snip.get("publishedAt")
            if not pub_str:
                continue
            pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
            age_days = (SNAPSHOT_UTC - pub_dt).total_seconds() / 86400.0
            # Mature views only: skip posts younger than 7 days
            if age_days < 7.0:
                continue

            dur_sec = parse_iso_duration(v.get("contentDetails", {}).get("duration", ""))
            stats = v.get("statistics", {})
            views = int(stats.get("viewCount", 0))
            if dur_sec <= 0 or views <= 0:
                continue

            likes_raw = stats.get("likeCount")
            comments_raw = stats.get("commentCount")
            likes = int(likes_raw) if likes_raw is not None else 0
            comments = int(comments_raw) if comments_raw is not None else 0

            raw_title = snip.get("title", "")
            raw_desc = snip.get("description", "")
            raw_tags = snip.get("tags", []) or []

            is_sponsored = int(bool(SPONSOR_REGEX.search(f"{raw_title}\n{raw_desc}")))
            has_links = int(bool(re.search(r"https?://", raw_desc)))

            title_clean = scrub_identity(raw_title, ch["channel_title"], ch["custom_url"])
            tags_clean = "|".join(
                scrub_identity(t, ch["channel_title"], ch["custom_url"])
                for t in raw_tags[:15]
            )
            content_fmt = detect_format(title_clean, tags_clean)

            posts.append(
                {
                    "raw_channel_id": ch["channel_id"],
                    "niche": ch["primary_niche"],
                    "published_at": pub_str,
                    "post_age_days": round(age_days, 1),
                    "duration_sec": dur_sec,
                    "is_short": int(dur_sec <= 65),
                    "category_id": str(snip.get("categoryId", "0")),
                    "content_format": content_fmt,
                    "is_sponsored_signal": is_sponsored,
                    "title_clean": title_clean,
                    "tags_clean": tags_clean,
                    "title_len": len(raw_title),
                    "has_question": int("?" in raw_title),
                    "has_number": int(bool(re.search(r"\d", raw_title))),
                    "tag_count": len(raw_tags),
                    "desc_len": len(raw_desc),
                    "has_links": has_links,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "likes_hidden": int(likes_raw is None),
                    "comments_disabled": int(comments_raw is None),
                    "snapshot_date": SNAPSHOT_UTC.strftime("%Y-%m-%d"),
                }
            )
    return posts


def main():
    os.makedirs("data", exist_ok=True)
    channels = discover_channels(target_per_niche=20)
    print(f"\n2/3: {len(channels)} selected channels ke recent videos pull kar rahe hain...")

    all_posts = []
    valid_creators = []
    raw_names_for_audit = []

    for idx, ch in enumerate(channels, start=1):
        posts = fetch_channel_posts(ch, max_videos=75)
        if len(posts) >= 20:
            dates = [datetime.fromisoformat(p["published_at"].replace("Z", "+00:00")) for p in posts]
            span_days = (max(dates) - min(dates)).days
            if span_days >= 90:
                valid_creators.append(ch)
                all_posts.extend(posts)
                raw_names_for_audit.append(ch["channel_title"])
        if idx % 10 == 0 or idx == len(channels):
            print(f"   Progress: {idx}/{len(channels)} channels | Valid creators: {len(valid_creators)} | Posts: {len(all_posts)}")

    # Assign strict anonymized IDs (C01, C02...) and drop all real identifiers
    ch_to_anon = {ch["channel_id"]: f"C{i:02d}" for i, ch in enumerate(valid_creators, start=1)}

    creators_rows = []
    for ch in valid_creators:
        cid = ch_to_anon[ch["channel_id"]]
        subs = ch["subscriber_count_snapshot"]
        creators_rows.append(
            {
                "creator_id": cid,
                "primary_niche": ch["primary_niche"],
                "subscriber_count_snapshot": subs,
                "subscriber_tier": subscriber_tier(subs),
                "channel_video_count_snapshot": ch["channel_video_count_snapshot"],
                "snapshot_date": SNAPSHOT_UTC.strftime("%Y-%m-%d"),
            }
        )

    posts_df = pd.DataFrame(all_posts)
    posts_df["creator_id"] = posts_df["raw_channel_id"].map(ch_to_anon)
    posts_df = posts_df.drop(columns=["raw_channel_id"])
    posts_df = posts_df.sort_values(["published_at", "creator_id"]).reset_index(drop=True)
    posts_df.insert(0, "post_id", [f"P{i:05d}" for i in range(1, len(posts_df) + 1)])

    creators_df = pd.DataFrame(creators_rows)

    posts_path = "data/posts_anonymized.csv"
    creators_path = "data/creators_anonymized.csv"
    posts_df.to_csv(posts_path, index=False, encoding="utf-8")
    creators_df.to_csv(creators_path, index=False, encoding="utf-8")

    # 3/3 Automated Audit (Step 2 Pass Gate)
    print("\n3/3: AUTOMATED DATA AUDIT")
    print("=" * 55)
    dt_series = pd.to_datetime(posts_df["published_at"])
    recent_60d = (dt_series >= (SNAPSHOT_UTC - pd.Timedelta(days=67))).sum()
    crit_cols = ["post_id", "creator_id", "published_at", "duration_sec", "views", "likes", "comments"]
    null_count = int(posts_df[crit_cols].isna().sum().sum())

    # Privacy leak check: verify no raw channel name >= 4 chars appears in titles
    title_blob = " ".join(posts_df["title_clean"].fillna("").tolist()).lower()
    leaked_names = [n for n in raw_names_for_audit if len(n.strip()) >= 4 and n.strip().lower() in title_blob]

    print(f"Saved Files        : {posts_path}, {creators_path}")
    print(f"Total Creators     : {len(creators_df)}")
    print(f"Total Real Posts   : {len(posts_df)}")
    print(f"Date Range         : {dt_series.min().strftime('%Y-%m-%d')} to {dt_series.max().strftime('%Y-%m-%d')}")
    print(f"Posts in Last ~60d : {recent_60d} (Temporal test set ke liye)")
    print(f"Sponsored Signals  : {int(posts_df['is_sponsored_signal'].sum())} posts")
    print(f"Critical Nulls     : {null_count}")
    print(f"Name Leaks Found   : {len(leaked_names)}")
    print("\nCreators per Niche:")
    print(creators_df["primary_niche"].value_counts().to_string())
    print("\nCreators per Subscriber Tier:")
    print(creators_df["subscriber_tier"].value_counts().to_string())
    print("=" * 55)


if __name__ == "__main__":
    main()