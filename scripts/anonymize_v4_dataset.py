"""
PART 1: Zero-Title Privacy Anonymizer for D:\\sir-v4.

Reads raw API cache ONLY from D:\\sir-v4\\.private_raw_cache\\.
Extracts ALL pre-publish numeric, boolean, and closed-taxonomy features IN MEMORY,
then DROPS every piece of raw text (titles, descriptions, tags, channel names,
handles, channel IDs UC..., video IDs, URLs, emails, phone numbers).

Outputs:
- data/creators_v4_anonymized.csv
- data/posts_v4_anonymized.csv
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".private_raw_cache"
VIDEOS_DIR = CACHE_DIR / "videos_raw"
SELECTED_PATH = CACHE_DIR / "selected_creators.json"
LEDGER_PATH = CACHE_DIR / "quota_ledger.json"

DATA_DIR = ROOT / "data"
CREATORS_OUT = DATA_DIR / "creators_v4_anonymized.csv"
POSTS_OUT = DATA_DIR / "posts_v4_anonymized.csv"

MIN_MATURE_POSTS = 20
MIN_SPAN_DAYS = 60

# Exact downstream sponsorship regex (matches scripts/collect_dataset.py)
SPONSOR_REGEX = re.compile(
    r"(#ad\b|#sponsored\b|#collab\b|#partnership\b|paid promotion|sponsored by|"
    r"in collaboration with|in partnership with|use code\b|coupon code\b|"
    r"promo code\b|discount code\b|affiliate link)",
    re.IGNORECASE,
)

# Exact downstream format patterns (matches scripts/collect_dataset.py)
FORMAT_PATTERNS = [
    ("tutorial", re.compile(r"\b(tutorial|how to|guide|step by step|tips|hack|hacks|beginner)\b", re.I)),
    ("review", re.compile(r"\b(review|honest|unboxing|tested|worth it|pros and cons|first impression)\b", re.I)),
    ("comparison", re.compile(r"\b(vs\.?|versus|comparison|compared|top \d+|best \d+)\b", re.I)),
    ("routine", re.compile(r"\b(routine|day in my life|what i eat|diet plan|schedule|morning|night)\b", re.I)),
    ("vlog", re.compile(r"\b(vlog|hostel|campus|college life|trip|tour|storytime)\b", re.I)),
]

# Exact downstream clickbait regex (matches ml/build_agents_2_and_3.py)
CLICKBAIT_RE = re.compile(
    r"\b(shocking|exposed|scam|banned|destroyed|secret|never buy|worst ever|100% guaranteed)\b",
    re.IGNORECASE,
)

# Closed topic taxonomy (all 12 existing Trend Scout topics + 8 topics for the 3 new niches)
TOPIC_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    # Existing 12 topics (matches ml/build_agents_2_and_3.py — 'unboxing' excluded from smartphones_cameras)
    ("sunscreen_uv_care", re.compile(r"\b(sunscreen|spf|uv|tan|sunblock|pa\+\+)\b", re.I), "skincare_beauty"),
    ("acne_actives_serums", re.compile(r"\b(acne|pimple|serum|niacinamide|retinol|salicylic|vitamin c|moisturizer|face\s?wash)\b", re.I), "skincare_beauty"),
    ("glow_hair_routine", re.compile(r"\b(skincare|glow|hair\s?fall|haircare|shampoo|routine|glass skin|dermatologist)\b", re.I), "skincare_beauty"),
    ("protein_supplements", re.compile(r"\b(whey|protein|creatine|supplement|pre\s?workout|bcaa|lab\s?test)\b", re.I), "fitness_nutrition"),
    ("fat_loss_diet", re.compile(r"\b(fat\s?loss|weight\s?loss|diet|calories|bulk|cutting|high\s?protein|meal\s?prep)\b", re.I), "fitness_nutrition"),
    ("home_gym_workout", re.compile(r"\b(workout|gym|pushup|abs|bicep|chest|back|beginner|exercise|calisthenics)\b", re.I), "fitness_nutrition"),
    ("hostel_campus_life", re.compile(r"\b(hostel|campus|college|mess|room\s?tour|freshers|engineering|iit|nit)\b", re.I), "college_education"),
    ("study_productivity", re.compile(r"\b(study|exam|placement|coding|internship|gate|jee|productivity|routine|cgpa)\b", re.I), "college_education"),
    ("budget_laptops", re.compile(r"\b(laptop|macbook|gaming\s?laptop|coding\s?laptop|rtx|processor|ssd)\b", re.I), "tech_gadgets"),
    ("smartphones_cameras", re.compile(r"\b(phone|smartphone|5g|iphone|samsung|camera|under\s?20000|under\s?15000)\b", re.I), "tech_gadgets"),
    ("student_gadgets_audio", re.compile(r"\b(gadget|earbuds|tws|smartwatch|headphones|accessories|desk\s?setup|tech)\b", re.I), "tech_gadgets"),
    ("ai_tools_software", re.compile(r"\b(ai|chatgpt|gemini|tool|app|software|extension|free\s?tools)\b", re.I), "tech_gadgets"),
    # New topics for the 3 added Indian consumer niches
    ("personal_finance_investing", re.compile(r"\b(mutual\s?fund|sip|stock\s?market|nifty|sensex|investing|investment|fd|ppf|index\s?fund)\b", re.I), "finance_student"),
    ("student_money_budget", re.compile(r"\b(budget|saving|savings|credit\s?card|upi|side\s?hustle|earn\s?money|pocket\s?money|personal\s?finance)\b", re.I), "finance_student"),
    ("indian_cooking_recipes", re.compile(r"\b(recipe|recipes|paneer|dal|biryani|roti|curry|masala|tadka|sabzi|cooking)\b", re.I), "cooking_food"),
    ("quick_street_food", re.compile(r"\b(breakfast|maggi|pasta|sandwich|street\s?food|snack|snacks|10\s?minute|5\s?minute|hostel\s?cooking)\b", re.I), "cooking_food"),
    ("healthy_meal_prep", re.compile(r"\b(meal\s?prep|healthy\s?recipe|tiffin|lunch\s?box|oats|smoothie|salad)\b", re.I), "cooking_food"),
    ("exam_prep_careers", re.compile(r"\b(neet|cat|mba|upsc|ssc|resume|interview|career|salary|roadmap)\b", re.I), "college_education"),
    ("fashion_styling_haul", re.compile(r"\b(outfit|haul|myntra|meesho|ajio|fashion|styling|wardrobe|streetwear|kurta)\b", re.I), "fashion_lifestyle"),
    ("grooming_wardrobe_tips", re.compile(r"\b(grooming|perfume|fragrance|sneakers|shoes|jeans|shirt|mens\s?fashion|fit\s?check)\b", re.I), "fashion_lifestyle"),
]

# Required zero-title forbidden patterns
PRIVACY_PATTERNS = {
    "channel_id_UC": re.compile(r"\bUC[A-Za-z0-9_-]{22}\b"),
    "handle_at": re.compile(r"@[A-Za-z0-9_.-]{2,}"),
    "url": re.compile(r"(?:https?://|www\.|youtu\.be|youtube\.com)", re.I),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)"),
}

FORBIDDEN_COLS = {
    "title", "title_clean", "description", "desc", "tags", "tags_clean",
    "channel_title", "channel_name", "custom_url", "handle", "channel_id",
    "raw_channel_id", "video_id", "raw_video_id", "uploads_id", "url", "email", "phone",
}


def subscriber_tier(subs: int) -> str:
    if subs < 25_000:
        return "nano"
    if subs < 100_000:
        return "micro"
    if subs < 500_000:
        return "mid"
    if subs < 2_000_000:
        return "macro"
    return "mega"


def detect_format(title: str, tags_joined: str) -> str:
    blob = f"{title} {tags_joined}"
    for fmt, pat in FORMAT_PATTERNS:
        if pat.search(blob):
            return fmt
    return "other"


def extract_topics(title: str, tags_joined: str) -> tuple[str, str]:
    blob = f"{title} {tags_joined}"
    ids: list[str] = []
    scores: list[str] = []
    for tid, pat, _ in TOPIC_PATTERNS:
        hits = len(pat.findall(blob))
        if hits > 0:
            ids.append(tid)
            scores.append(f"{tid}:{hits}")
    if not ids:
        return "none", "none"
    return "|".join(ids), "|".join(scores)


def compute_upper_ratio(text: str) -> float:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    return round(sum(1 for ch in letters if ch.isupper()) / len(letters), 4)


def stable_hash(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def main() -> None:
    if not SELECTED_PATH.exists():
        raise SystemExit("ERROR: .private_raw_cache/selected_creators.json missing. Run collect_large_dataset.py first.")

    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8")) if LEDGER_PATH.exists() else {}
    snap_str = str(ledger.get("snapshot_date_utc") or datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    snapshot_dt = datetime.fromisoformat(f"{snap_str}T23:59:59+00:00")

    selected = json.loads(SELECTED_PATH.read_text(encoding="utf-8"))
    # Deterministic order independent of real names/handles
    selected.sort(key=lambda ch: (ch["primary_niche"], stable_hash(ch["channel_id"])))

    valid_creators: list[dict] = []
    temp_posts: list[dict] = []

    dropped_short_history = 0
    dropped_young = 0
    dropped_bad_views_dur = 0

    for ch in selected:
        raw_cid = ch["channel_id"]
        vfile = VIDEOS_DIR / f"{raw_cid}.json"
        if not vfile.exists():
            continue
        payload = json.loads(vfile.read_text(encoding="utf-8"))
        c_rows: list[dict] = []
        seen_vids: set[str] = set()

        for v in payload.get("videos", []):
            vid = str(v.get("video_id", ""))
            if not vid or vid in seen_vids:
                continue
            seen_vids.add(vid)

            pub_str = str(v.get("published_at", "")).strip()
            if not pub_str:
                dropped_bad_views_dur += 1
                continue
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
            except Exception:
                dropped_bad_views_dur += 1
                continue

            age_days = (snapshot_dt - pub_dt).total_seconds() / 86400.0
            if age_days < 7.0:
                dropped_young += 1
                continue

            dur_sec = int(v.get("duration_sec", 0) or 0)
            views = int(v.get("views", 0) or 0)
            if dur_sec <= 0 or views <= 0:
                dropped_bad_views_dur += 1
                continue

            likes_raw = v.get("likes_raw")
            comments_raw = v.get("comments_raw")
            likes = max(0, int(likes_raw)) if likes_raw is not None else 0
            comments = max(0, int(comments_raw)) if comments_raw is not None else 0

            # Extract ALL text-derived features IN MEMORY, then DROP raw text completely
            raw_title = str(v.get("title", "") or "")
            raw_desc = str(v.get("description", "") or "")
            raw_tags = v.get("tags", []) or []
            tags_joined = " ".join(str(t) for t in raw_tags[:25])

            sp_hits = len(SPONSOR_REGEX.findall(f"{raw_title}\n{raw_desc}"))
            is_sponsored = int(sp_hits > 0)
            has_links = int(bool(re.search(r"https?://", raw_desc)))
            content_fmt = detect_format(raw_title, tags_joined)
            clickbait_flag = int(bool(CLICKBAIT_RE.search(raw_title)))
            topic_ids, topic_scores = extract_topics(raw_title, tags_joined)

            title_char_len = len(raw_title)
            title_word_count = len(raw_title.split())
            has_question = int("?" in raw_title)
            has_number = int(bool(re.search(r"\d", raw_title)))
            has_exclamation = int("!" in raw_title)
            upper_ratio = compute_upper_ratio(raw_title)

            # Store strictly text-free row + ephemeral channel/video sort hash (dropped before CSV write)
            c_rows.append(
                {
                    "_ch_key": raw_cid,
                    "_vid_hash": stable_hash(vid),
                    "niche": str(ch["primary_niche"]),
                    "published_at": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "post_age_days": round(age_days, 1),
                    "duration_sec": dur_sec,
                    "is_short": int(dur_sec <= 65),
                    "category_id": str(v.get("category_id", "0")),
                    "content_format": content_fmt,
                    "is_sponsored_signal": is_sponsored,
                    "sponsor_keyword_hits": sp_hits,
                    "title_len": title_char_len,
                    "title_char_len": title_char_len,
                    "title_word_count": title_word_count,
                    "has_question": has_question,
                    "has_number": has_number,
                    "has_exclamation": has_exclamation,
                    "upper_ratio": upper_ratio,
                    "tag_count": len(raw_tags),
                    "desc_len": len(raw_desc),
                    "has_links": has_links,
                    "clickbait_flag": clickbait_flag,
                    "matched_topic_ids": topic_ids,
                    "matched_topic_scores": topic_scores,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "likes_hidden": int(likes_raw is None),
                    "comments_disabled": int(comments_raw is None),
                    "snapshot_date": snap_str,
                }
            )

        if len(c_rows) < MIN_MATURE_POSTS:
            dropped_short_history += 1
            continue
        dts = [datetime.fromisoformat(r["published_at"].replace("Z", "+00:00")) for r in c_rows]
        span_days = int((max(dts) - min(dts)).days)
        if span_days < MIN_SPAN_DAYS:
            dropped_short_history += 1
            continue

        valid_creators.append(
            {
                "_ch_key": raw_cid,
                "primary_niche": str(ch["primary_niche"]),
                "subscriber_count_snapshot": int(ch["subscriber_count_snapshot"]),
                "subscriber_tier": subscriber_tier(int(ch["subscriber_count_snapshot"])),
                "channel_video_count_snapshot": int(ch["channel_video_count_snapshot"]),
                "total_posts_collected": len(c_rows),
                "date_span_days": span_days,
                "snapshot_date": snap_str,
            }
        )
        temp_posts.extend(c_rows)

    # Assign clean anonymized creator IDs (C001, C002, ...)
    valid_creators.sort(key=lambda c: (c["primary_niche"], stable_hash(c["_ch_key"])))
    width_c = max(3, len(str(len(valid_creators))))
    ch_to_anon = {c["_ch_key"]: f"C{i:0{width_c}d}" for i, c in enumerate(valid_creators, start=1)}

    creators_df = pd.DataFrame(valid_creators)
    creators_df.insert(0, "creator_id", creators_df["_ch_key"].map(ch_to_anon))
    creators_df = creators_df.drop(columns=["_ch_key"])

    posts_df = pd.DataFrame(temp_posts)
    posts_df["creator_id"] = posts_df["_ch_key"].map(ch_to_anon)
    posts_df = posts_df.sort_values(["published_at", "creator_id", "_vid_hash"]).reset_index(drop=True)
    posts_df = posts_df.drop(columns=["_ch_key", "_vid_hash"])
    posts_df.insert(0, "post_id", [f"P{i:06d}" for i in range(1, len(posts_df) + 1)])

    # Safety assertions on column names (zero raw text columns)
    for name, df in [("creators_v4", creators_df), ("posts_v4", posts_df)]:
        bad_cols = set(df.columns) & FORBIDDEN_COLS
        if bad_cols:
            raise RuntimeError(f"PRIVACY VIOLATION: forbidden columns in {name}: {sorted(bad_cols)}")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    creators_df.to_csv(CREATORS_OUT, index=False, encoding="utf-8")
    posts_df.to_csv(POSTS_OUT, index=False, encoding="utf-8")

    # Strict byte-level privacy scan on the two newly written files
    for out_path in (CREATORS_OUT, POSTS_OUT):
        txt = out_path.read_text(encoding="utf-8")
        # Scan string/non-numeric columns only for phone-like 10-digit numbers so real view counts don't false-trigger
        df_chk = pd.read_csv(out_path)
        for p_name, pat in PRIVACY_PATTERNS.items():
            if p_name == "phone":
                str_cols = [c for c in df_chk.columns if df_chk[c].dtype == object]
                hits = sum(df_chk[c].fillna("").astype(str).apply(lambda s: len(pat.findall(s))).sum() for c in str_cols)
            else:
                hits = len(pat.findall(txt))
            if hits > 0:
                raise RuntimeError(f"PRIVACY SCAN FAILED in {out_path.name}: {p_name} hits={hits}")

    print("=== ANONYMIZATION COMPLETE (ZERO-TITLE RULE PASSED) ===")
    print(f"Creators written   : {len(creators_df)} -> {CREATORS_OUT}")
    print(f"Posts written      : {len(posts_df)} -> {POSTS_OUT}")
    print(f"Dropped (<{MIN_MATURE_POSTS} posts or <{MIN_SPAN_DAYS}d span): {dropped_short_history} creators")
    print(f"Dropped young (<7d): {dropped_young} videos | bad dur/views/date: {dropped_bad_views_dur} videos")
    print("\nCreators per niche:")
    print(creators_df["primary_niche"].value_counts().to_string())
    print("\nCreators per tier:")
    print(creators_df["subscriber_tier"].value_counts().to_string())
    print("\nPosts per niche:")
    print(posts_df["niche"].value_counts().to_string())
    print("\nDate range:", posts_df["published_at"].min(), "to", posts_df["published_at"].max())
    print("Matched non-empty topic posts:", int((posts_df["matched_topic_ids"] != "none").sum()), "/", len(posts_df))
    print("Sponsored signal posts:", int(posts_df["is_sponsored_signal"].sum()))
    print("Clickbait flag posts:", int(posts_df["clickbait_flag"].sum()))


if __name__ == "__main__":
    main()
