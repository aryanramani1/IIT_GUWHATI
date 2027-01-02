import os
import re
import sys
import json
import time
import math
import urllib.request
import urllib.error
import pandas as pd
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

sys.path.append(os.path.abspath("."))
from backend.optimizer import (
    optimize_campaign,
    explain_why_not,
    compute_negotiation_price,
    compute_pareto_frontier,
    simulate_portfolio_monte_carlo,
)
from backend.numeric_verifier import (
    collect_authoritative_numbers,
    verify_texts_batch,
)
from eval.eval_v4_portfolio_backtest import score_creators_pre_cutoff

# --- v4 Zero-Title Artifacts (402 Creators, 7 Niches) ---
CREATORS_V4_ANON_CSV = "data/creators_v4_anonymized.csv"
PRICING_V4_CSV = "data/creators_v4_pricing_simulated.csv"
POSTS_V4_ANON_CSV = "data/posts_v4_anonymized.csv"
PROFILES_V4_CSV = "ml/artifacts_v4/creator_profiles_v4.csv"
TOPICS_V4_JSON = "ml/artifacts_v4/trend_scout_v4.json"
AUDITOR_V4_JSON = "ml/artifacts_v4/campaign_auditor_v4.json"
INTEL_V4_JSON = "ml/artifacts_v4/creator_intel_v4.json"
BLIND_PRED_V4_CSV = "eval/v4_blind_predictions.csv"
PART2_RESULTS_JSON = "eval/v4_part2_results.json"
PART3_RESULTS_JSON = "eval/v4_part3_results.json"

BLIND_CUTOFF_ISO = "2026-10-29T00:00:00Z"
CUTOFF_DATE_STR = "2026-10-28"
FUTURE_WINDOW_STR = "2026-10-29 to 2026-12-23"
FUTURE_WINDOW_LABEL = "2026-10-29 to 2026-12-23 (v4 Blind Holdout, 56 days)"

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

SUPPORTED_SPECIFIC_NICHES = [
    "skincare_beauty",
    "tech_gadgets",
    "fitness_nutrition",
    "finance_student",
    "cooking_food",
    "college_education",
    "fashion_lifestyle",
]
VALID_NICHES = set(SUPPORTED_SPECIFIC_NICHES) | {"all"}

NICHE_LABELS = {
    "skincare_beauty": "Skincare & Beauty",
    "tech_gadgets": "Tech & Gadgets",
    "fitness_nutrition": "Fitness & Nutrition",
    "finance_student": "Finance & Student Money",
    "cooking_food": "Cooking & Food",
    "college_education": "College & Education",
    "fashion_lifestyle": "Fashion & Lifestyle",
    "all": "All 7 categories",
}

NICHE_KEYWORD_MAP = {
    "skincare_beauty": r"\b(?:sunscreen|skincare|skin\s*care|beauty|serum|acne|face\s*wash|glow|spf|moisturizer|cleanser|toner|makeup)\b",
    "tech_gadgets": r"\b(?:tech|laptop|laptops|phone|phones|smartphone|smartphones|gadget|gadgets|earbud|earbuds|ai\s+tool|ai\s+tools|audio|tws|monitor)\b",
    "fitness_nutrition": r"\b(?:fitness|gym|protein|whey|workout|diet|wellness|creatine|calisthenics|nutrition|supplement|supplements)\b",
    "finance_student": r"\b(?:finance|finances|investing|stocks|mutual\s+fund|mutual\s+funds|personal\s+finance|budgeting|money\s+tips|saving|sip)\b",
    "cooking_food": r"\b(?:cooking|cook|recipe|recipes|culinary|baking|bakery|chef|kitchen|food|meal\s+prep|street\s+food)\b",
    "college_education": r"\b(?:college|education|hostel|student|students|university|campus|study|exam|exams|fresher|freshers|career)\b",
    "fashion_lifestyle": r"\b(?:fashion|clothing|apparel|outfit|outfits|streetwear|saree|ethnic\s+wear|wardrobe|styling|grooming|lifestyle)\b",
}

AUDIENCE_PATTERNS = {
    "college_education": r"\b(?:for|targeting|aimed\s+at|reaching)\s+(?:the\s+|young\s+|indian\s+)?(?:college|students?|hostel|campus|university|freshers?)\b",
    "fitness_nutrition": r"\b(?:for|targeting|aimed\s+at|reaching)\s+(?:the\s+|indian\s+)?(?:gym|fitness|athletes?|runners?|lifters?)\b",
    "skincare_beauty": r"\b(?:for|targeting|aimed\s+at|reaching)\s+(?:the\s+|indian\s+)?(?:skincare|beauty|makeup)\b",
    "tech_gadgets": r"\b(?:for|targeting|aimed\s+at|reaching)\s+(?:the\s+|indian\s+)?(?:tech|developers?|coders?)\b",
    "finance_student": r"\b(?:for|targeting|aimed\s+at|reaching)\s+(?:the\s+|indian\s+)?(?:investors?|salaried|beginners?\s+in\s+finance)\b",
    "cooking_food": r"\b(?:for|targeting|aimed\s+at|reaching)\s+(?:the\s+|indian\s+)?(?:home\s+cooks?|foodies?|cooks?)\b",
    "fashion_lifestyle": r"\b(?:for|targeting|aimed\s+at|reaching)\s+(?:the\s+|indian\s+)?(?:fashion|menswear|womenswear|shoppers?)\b",
}

# Known niches genuinely OUTSIDE the 7-niche v4 dataset
UNSUPPORTED_NICHE_KEYWORDS = {
    "travel": ["travel", "tourism", "backpack", "hotel vlog", "airline"],
    "gaming": ["gaming", "esports", "minecraft", "valorant", "bgmi", "pubg", "streamer"],
    "crypto": ["crypto", "bitcoin", "web3", "nft", "forex", "options trading"],
    "music": ["music", "singer", "rapper", "musician", "guitar"],
    "comedy": ["comedy", "comedian", "standup", "prank"],
    "pets": ["pet", "pets", "dog", "cat", "puppy"],
    "parenting": ["parenting", "mom vlog", "baby care", "toddler"],
    "automotive": ["cars", "car review", "bike", "motorcycle", "automobile", "automotive"],
    "jewellery": ["jewellery", "jewelry", "watches", "luxury watch"],
    "wedding": ["wedding", "bridal", "event planning"],
    "home_decor": ["home decor", "interior design", "furniture", "gardening"],
    "sports": ["cricket", "football", "sports", "tennis", "badminton"],
    "books": ["booktube", "books", "reading club", "literature"],
    "photography": ["photography", "videography", "cinematography"],
}

RISK_PRESET_MAP = {
    "max_upside": 0.00,
    "growth": 0.15,
    "balanced": 0.35,
    "prudent": 0.50,
    "safe": 0.65,
    "defensive": 0.85,
    "max_floor": 1.00,
}

# Unmodified backend/optimizer.py legacy keys inside NICHE_ADJACENCY["all"]
LEGACY_OPTIMIZER_ALL_KEYS = {"skincare_beauty", "fitness_wellness", "college_lifestyle", "tech_gadgets"}


def _clean_json_val(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def _load_v4_creators_df() -> pd.DataFrame:
    anon_df = pd.read_csv(CREATORS_V4_ANON_CSV)
    pricing_df = pd.read_csv(PRICING_V4_CSV)
    profiles_df = pd.read_csv(PROFILES_V4_CSV)
    posts_df = pd.read_csv(POSTS_V4_ANON_CSV)
    posts_df["published_dt"] = pd.to_datetime(posts_df["published_at"], utc=True)

    cutoff_dt = pd.Timestamp(BLIND_CUTOFF_ISO)
    pre_posts = posts_df[posts_df["published_dt"] < cutoff_dt].copy()

    # Strict pre-cutoff pool scoring via frozen ml/artifacts_v4/ LightGBM + CQR
    scored = score_creators_pre_cutoff(pre_posts, profiles_df, cutoff_dt)

    # Ensure pricing metadata and snapshot_date align cleanly from canonical v4 CSVs
    if "simulated_price_inr" not in scored.columns:
        scored = scored.merge(
            pricing_df[["creator_id", "simulated_price_inr", "price_is_simulated", "price_label"]],
            on="creator_id",
            how="left",
        )
    if "snapshot_date" not in scored.columns and "snapshot_date" in anon_df.columns:
        scored = scored.merge(anon_df[["creator_id", "snapshot_date"]], on="creator_id", how="left")

    # Strict pre-cutoff pool guard: require >= 3 pre-cutoff posts and strip post-cutoff activity counts
    if "pre_cutoff_posts" in scored.columns:
        scored = scored[scored["pre_cutoff_posts"] >= 3].reset_index(drop=True)
    scored = scored.drop(columns=["test_window_posts"], errors="ignore")
    return scored


def _load_json(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _format_topics_list(trend_json: dict | None) -> list[dict]:
    if not trend_json:
        return []
    raw_topics = trend_json.get("topics", {})
    if isinstance(raw_topics, list):
        return raw_topics
    out = []
    for key, val in raw_topics.items():
        if isinstance(val, dict):
            out.append({"topic": key, **val})
    return out


os.makedirs("frontend", exist_ok=True)
app = FastAPI(title="Spend It Right v4 — Quant Influencer Decision Engine")

_cors_env = os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").strip()
_cors_origins = [o.strip() for o in _cors_env.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory="frontend"), name="static")

CREATORS_DF = _load_v4_creators_df()
VALID_CREATOR_IDS = set(CREATORS_DF["creator_id"].astype(str).str.upper().tolist())
ACTIVE_NICHES = sorted(CREATORS_DF["primary_niche"].astype(str).unique().tolist())

BLIND_PREDS_DF = pd.read_csv(BLIND_PRED_V4_CSV)
ACTUAL_FUTURE_MAP = BLIND_PREDS_DF.groupby("creator_id")["actual_views"].median().to_dict()
FUTURE_POST_COUNTS = BLIND_PREDS_DF.groupby("creator_id")["actual_views"].count().to_dict()

TREND_SCOUT_V4 = _load_json(TOPICS_V4_JSON) or {}
AUDITOR_V4 = _load_json(AUDITOR_V4_JSON) or {}
CREATOR_INTEL_V4 = _load_json(INTEL_V4_JSON) or {}
V4_PART2_DATA = _load_json(PART2_RESULTS_JSON) or {}
V4_PART3_DATA = _load_json(PART3_RESULTS_JSON) or {}
TOPICS_LIST = _format_topics_list(TREND_SCOUT_V4)


def _fmt_views_plain(v: float | int) -> str:
    n = float(v)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return f"{int(round(n)):,}"


def _fmt_inr_plain(v: float | int) -> str:
    n = int(round(float(v)))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return f"{sign}₹{s}"
    last3 = s[-3:]
    rest = s[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return f"{sign}₹{','.join(groups)},{last3}"


def _normalize_rs_to_rupee(text: str) -> str:
    return re.sub(
        r"\bRs\.?\s*([0-9][0-9,]*)",
        lambda m: _fmt_inr_plain(int(m.group(1).replace(",", ""))),
        text,
    )


def _format_categories_used(allowed_niches: list[str]) -> list[str]:
    clean = [n for n in allowed_niches if n in SUPPORTED_SPECIFIC_NICHES]
    if not clean or set(clean) == set(SUPPORTED_SPECIFIC_NICHES):
        return ["All 7 categories"]
    return [NICHE_LABELS.get(n, n) for n in clean]


def extract_brand_fit_niches(text: str) -> tuple[str, str | None, list[str], bool]:
    """
    Product decides primary category; audience may add one more category.
    Returns (target_niche, audience_niche, allowed_niches, niche_explicit).
    """
    t = text.lower()
    matched = [n for n, pat in NICHE_KEYWORD_MAP.items() if re.search(pat, t)]
    if not matched:
        if has_all_niches_mention(t):
            return "all", None, list(SUPPORTED_SPECIFIC_NICHES), True
        return "all", None, list(SUPPORTED_SPECIFIC_NICHES), False

    if len(matched) == 1:
        return matched[0], None, [matched[0]], True

    audience_hits = [n for n in matched if n in AUDIENCE_PATTERNS and re.search(AUDIENCE_PATTERNS[n], t)]
    product_hits = [n for n in matched if n not in audience_hits]
    if product_hits and audience_hits:
        prod = product_hits[0]
        aud = audience_hits[0]
        return prod, aud, [prod, aud], True

    ordered = sorted(matched, key=lambda n: re.search(NICHE_KEYWORD_MAP[n], t).start())  # type: ignore[union-attr]
    return ordered[0], ordered[1], [ordered[0], ordered[1]], True


def compute_brand_fit_excludes(allowed_niches: list[str], manual_exclude: list[str]) -> tuple[list[str], list[str]]:
    """Return (brand_fit_excluded_ids, effective_exclude) using existing optimizer exclude list."""
    clean_allowed = [n for n in allowed_niches if n in SUPPORTED_SPECIFIC_NICHES]
    if not clean_allowed or set(clean_allowed) == set(SUPPORTED_SPECIFIC_NICHES):
        return [], sorted(set(manual_exclude))
    outside_ids = sorted(
        CREATORS_DF.loc[~CREATORS_DF["primary_niche"].isin(clean_allowed), "creator_id"].astype(str).tolist()
    )
    effective = sorted(set(manual_exclude) | set(outside_ids))
    return outside_ids, effective


def get_creator_blocking_rules(
    creator_id: str,
    *,
    budget_inr: int,
    max_budget_share: float,
    min_trust: float,
    exclude_ad_fatigue: bool,
    avoid_fading: bool,
    allowed_niches: list[str],
    brand_fit_excl: list[str],
    manual_excl: list[str],
) -> list[dict]:
    match = CREATORS_DF[CREATORS_DF["creator_id"] == creator_id]
    if match.empty:
        return []
    r = match.iloc[0]
    rules: list[dict] = []
    price = int(r["simulated_price_inr"])
    tau = float(r["trust_factor"])
    flags_raw = str(r.get("audit_flags", "") or "")
    stage = str(r.get("trend_stage", "") or "")
    niche = str(r.get("primary_niche", "") or "")
    cap_inr = max(float(max_budget_share * budget_inr), float(CREATORS_DF["simulated_price_inr"].min()))
    cap_pct = int(round(max_budget_share * 100))

    if creator_id in set(manual_excl):
        rules.append({
            "code": "manual_exclude",
            "label": "Removed by you",
            "reason": f"You manually removed {creator_id} from this plan.",
        })
    if creator_id in set(brand_fit_excl):
        cats = ", ".join(_format_categories_used(allowed_niches))
        rules.append({
            "code": "brand_fit",
            "label": "Brand fit",
            "reason": f"{creator_id} is in {NICHE_LABELS.get(niche, niche)}, outside your selected categories ({cats}).",
        })
    if price > budget_inr:
        rules.append({
            "code": "over_budget",
            "label": "Total budget",
            "reason": f"{creator_id}'s simulated fee ({_fmt_inr_plain(price)}) exceeds your total budget ({_fmt_inr_plain(budget_inr)}).",
        })
    if exclude_ad_fatigue and "ad_fatigue" in flags_raw:
        flag_desc = "ad fatigue watch" if "ad_fatigue_watch" in flags_raw else "ad fatigue"
        rules.append({
            "code": "ad_fatigue",
            "label": "Ad-fatigue filter",
            "reason": f"Your ad-fatigue filter blocks {creator_id} ({flag_desc}).",
        })
    if price > cap_inr:
        share_pct = int(round(price / max(budget_inr, 1) * 100))
        rules.append({
            "code": "budget_cap",
            "label": f"{cap_pct}% limit",
            "reason": f"{creator_id}'s simulated fee ({_fmt_inr_plain(price)}, {share_pct}% of budget) exceeds your {cap_pct}% per-creator limit ({_fmt_inr_plain(cap_inr)}).",
        })
    if tau < min_trust:
        rules.append({
            "code": "min_trust",
            "label": "Trust filter",
            "reason": f"{creator_id}'s reliability ({tau:.2f}) is below your minimum ({min_trust:.2f}).",
        })
    if avoid_fading and stage == "fading":
        rules.append({
            "code": "avoid_fading",
            "label": "Avoid-fading filter",
            "reason": f"Your avoid-fading filter blocks {creator_id} (recent topic trend is fading).",
        })
    return rules


def load_env_key(key_name: str) -> str:
    if os.environ.get("DISABLE_GEMINI") == "1" and key_name == "GEMINI_API_KEY":
        return ""
    val = os.environ.get(key_name, "").strip()
    if val:
        return val
    if os.path.exists(".env"):
        with open(".env", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith(key_name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def get_gemini_model() -> str:
    return load_env_key("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL


_SPOKEN_NUM_WORDS: dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "panch": 5, "paanch": 5,
    "che": 6, "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
    "barah": 12, "pandrah": 15, "bees": 20,
}

_SPOKEN_CURRENCY_RE = re.compile(
    r"\b(" + "|".join(_SPOKEN_NUM_WORDS.keys()) + r")\s+(crores?|cr|lakhs?|lacs?|thousands?|rupees?|inr)\b",
    re.IGNORECASE,
)


def normalize_spoken_currency_text(text: str) -> str:
    """Convert spoken number words before currency units (e.g. 'ten lakh' -> '10 lakh')."""
    def _repl(m: re.Match[str]) -> str:
        word = m.group(1).lower()
        unit = m.group(2)
        return f"{_SPOKEN_NUM_WORDS[word]} {unit}"
    return _SPOKEN_CURRENCY_RE.sub(_repl, text)


def extract_mentioned_creator_ids(text: str) -> list[str]:
    """Recognize both 'C302' and spoken 'creator 302' / 'influencer #302'."""
    out: list[str] = []
    for m in re.finditer(r"\b(c\d{2,3})\b", text, re.IGNORECASE):
        cid = m.group(1).upper()
        if cid in VALID_CREATOR_IDS and cid not in out:
            out.append(cid)
    for m in re.finditer(r"\b(?:creator|influencer)\s*#?\s*(\d{1,3})\b", text, re.IGNORECASE):
        num = int(m.group(1))
        for cand in (f"C{num:03d}", f"C{num:02d}", f"C{num}"):
            if cand in VALID_CREATOR_IDS and cand not in out:
                out.append(cand)
                break
    return out


def has_budget_amount_in_text(text: str) -> bool:
    t = normalize_spoken_currency_text(text.lower().replace(",", ""))
    if re.search(r"\b\d+(?:\.\d+)?\s*(?:crore|crores|cr|lakh|lakhs|lac|lacs|l|k)\b", t):
        return True
    if re.search(r"(?:₹|\brs\.?\s*|\binr\s*)\d+(?:\.\d+)?\b", t):
        return True
    if re.search(r"\b\d{5,8}\b", t):
        return True
    return False


def has_views_mention_in_text(text: str) -> bool:
    t = text.lower().replace(",", "")
    return bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:m|million|mn|k|lakh|lac)?\s*(?:views|reach|impressions)\b", t))


def has_cap_mention_in_text(text: str) -> bool:
    t = text.lower()
    return bool(re.search(r"\b(?:cap|share|per\s+creator|each\s+creator|single\s+creator|max\s+(?:rs\.?\s*|₹)?\d)\b|\d{2}\s*%", t))


def has_trust_mention_in_text(text: str) -> bool:
    t = text.lower()
    return bool(re.search(r"\b(?:trust|reliability|clean\s+only|only\s+clean|sirf\s+clean|clean\s+creators?|clean\s+influencers?|audit\s+clean|strict\s+audit|verified\s+only|only\s+verified|risky|unsafe|flagged)\b", t))


def has_all_niches_mention(text: str) -> bool:
    t = text.lower()
    return bool(re.search(r"\b(?:all\s+niches?|all\s+creators?|all\s+categories|any\s+niche|across\s+all|mixed\s+niche|cross[- ]niche|multi[- ]niche|no\s+niche|saare\s+creators|sab\s+creators)\b", t))


def parse_budget_inr_optional(text: str) -> int | None:
    t = normalize_spoken_currency_text(text.lower().replace(",", ""))
    m_cr = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:crore|crores|cr)\b", t)
    if m_cr:
        return int(round(float(m_cr.group(1)) * 10_000_000))
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|l)\b", t):
        before = t[max(0, m.start() - 18):m.start()]
        after = t[m.end():min(len(t), m.end() + 20)]
        if re.search(r"\b(?:max|cap|under|below|limit)\s*(?:rs\.?|₹)?\s*$", before) and re.search(r"\b(?:per|each|one|single|creator)\b", after):
            continue
        return int(round(float(m.group(1)) * 100_000))
    m_k = re.search(r"\b(\d+(?:\.\d+)?)\s*k\b(?!\s*(?:views|reach|impressions))", t)
    if m_k:
        return int(round(float(m_k.group(1)) * 1_000))
    m_num = re.search(r"(?:₹|\brs\.?\s*|\binr\s*)(\d{5,8})\b", t)
    if m_num:
        return int(m_num.group(1))
    m_plain = re.search(r"\b(\d{5,8})\b(?!\s*(?:views|reach|impressions|%))", t)
    if m_plain:
        return int(m_plain.group(1))
    return None


def parse_budget_inr(text: str, default_budget: int = 1_000_000) -> int:
    val = parse_budget_inr_optional(text)
    return val if val is not None else default_budget


def sanitize_niche_slug(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = re.sub(r"[^a-zA-Z _-]", "", raw).strip().lower()
    cleaned = re.sub(r"\s+", "_", cleaned)
    if not cleaned or len(cleaned) > 32:
        return None
    if cleaned in VALID_NICHES:
        return None
    return cleaned


def detect_unsupported_niche(text: str) -> str | None:
    t = text.lower()
    for slug, kw_list in UNSUPPORTED_NICHE_KEYWORDS.items():
        for kw in kw_list:
            if re.search(rf"\b{re.escape(kw)}\b", t):
                return slug
    m = re.search(r"\b(?:only|sirf)\s+([a-z]{3,20})\s+(?:creators?|influencers?|youtubers?|channels?|vloggers?)\b", t)
    if m:
        cand = m.group(1)
        if cand not in {
            "clean", "verified", "growing", "trusted", "safe", "indian", "micro", "macro",
            "mega", "nano", "mid", "small", "big", "top", "best", "active", "new",
            "skincare", "beauty", "fitness", "nutrition", "wellness", "gym",
            "tech", "gadget", "gadgets", "college", "education", "student", "study",
            "cooking", "cook", "food", "recipe", "fashion", "styling", "lifestyle",
            "finance", "money", "investing",
        }:
            return cand
    return None


def extract_creator_lists(text: str) -> tuple[list[str], list[str]]:
    t = text.lower()
    force_inc: list[str] = []
    exclude: list[str] = []

    for m in re.finditer(r"\b(?:exclude|drop|remove|skip|without|ban|avoid|no)\s+(?:creator\s+)?(c\d{2,3})\b", t):
        cid = m.group(1).upper()
        if cid in VALID_CREATOR_IDS and cid not in exclude:
            exclude.append(cid)
    for m in re.finditer(r"\b(c\d{2,3})\s+(?:ko\s+)?(?:hata\s*do|nikaal\s*do|nikal\s*do|drop\s*karo|remove\s*karo)\b", t):
        cid = m.group(1).upper()
        if cid in VALID_CREATOR_IDS and cid not in exclude:
            exclude.append(cid)

    for m in re.finditer(r"\b(?:force\s+include|force|include|must\s+include|add|with|keep|use)\s+(?:creator\s+)?(c\d{2,3})\b", t):
        cid = m.group(1).upper()
        if cid in VALID_CREATOR_IDS and cid not in force_inc:
            force_inc.append(cid)
    for m in re.finditer(r"\b(c\d{2,3})\s+(?:ko\s+)?(?:include\s*karo|add\s*karo|rakho|le\s*lo)\b", t):
        cid = m.group(1).upper()
        if cid in VALID_CREATOR_IDS and cid not in force_inc:
            force_inc.append(cid)

    return force_inc, exclude


QUALIFIER_WORDS_SKIP = {
    "clean", "verified", "growing", "trusted", "safe", "indian", "micro", "macro",
    "mega", "nano", "mid", "small", "big", "top", "best", "active", "new",
    "ad", "sponsored", "fatigue", "fading", "declining", "risky", "unsafe", "flagged",
    "more", "extra", "single", "per", "each", "other", "all", "any", "sirf", "only",
}

RULE_NICHE_ALIAS_MAP = {
    "skincare": "skincare_beauty",
    "skin care": "skincare_beauty",
    "skincare beauty": "skincare_beauty",
    "beauty": "skincare_beauty",
    "serum": "skincare_beauty",
    "sunscreen": "skincare_beauty",
    "makeup": "skincare_beauty",
    "tech": "tech_gadgets",
    "tech gadgets": "tech_gadgets",
    "gadget": "tech_gadgets",
    "gadgets": "tech_gadgets",
    "smartphone": "tech_gadgets",
    "smartphones": "tech_gadgets",
    "phone": "tech_gadgets",
    "phones": "tech_gadgets",
    "laptop": "tech_gadgets",
    "laptops": "tech_gadgets",
    "fitness": "fitness_nutrition",
    "nutrition": "fitness_nutrition",
    "fitness nutrition": "fitness_nutrition",
    "wellness": "fitness_nutrition",
    "gym": "fitness_nutrition",
    "workout": "fitness_nutrition",
    "protein": "fitness_nutrition",
    "diet": "fitness_nutrition",
    "finance": "finance_student",
    "finances": "finance_student",
    "finance student": "finance_student",
    "investing": "finance_student",
    "stocks": "finance_student",
    "money": "finance_student",
    "budgeting": "finance_student",
    "cooking": "cooking_food",
    "cook": "cooking_food",
    "cooking food": "cooking_food",
    "food": "cooking_food",
    "recipe": "cooking_food",
    "recipes": "cooking_food",
    "baking": "cooking_food",
    "culinary": "cooking_food",
    "chef": "cooking_food",
    "kitchen": "cooking_food",
    "college": "college_education",
    "education": "college_education",
    "college education": "college_education",
    "student": "college_education",
    "students": "college_education",
    "hostel": "college_education",
    "campus": "college_education",
    "study": "college_education",
    "exam": "college_education",
    "fashion": "fashion_lifestyle",
    "fashion lifestyle": "fashion_lifestyle",
    "lifestyle": "fashion_lifestyle",
    "clothing": "fashion_lifestyle",
    "apparel": "fashion_lifestyle",
    "outfit": "fashion_lifestyle",
    "streetwear": "fashion_lifestyle",
    "grooming": "fashion_lifestyle",
    "styling": "fashion_lifestyle",
}


def _resolve_rule_niche_phrase(phrase: str) -> tuple[str | None, str | None]:
    cleaned = re.sub(r"[^a-z\s&_-]", " ", phrase.lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None, None
    tokens = [tok for tok in cleaned.replace("&", " ").split() if tok]
    if not tokens or all(tok in QUALIFIER_WORDS_SKIP for tok in tokens):
        return None, None
    if cleaned in RULE_NICHE_ALIAS_MAP:
        return RULE_NICHE_ALIAS_MAP[cleaned], None
    for tok in tokens:
        if tok in RULE_NICHE_ALIAS_MAP:
            return RULE_NICHE_ALIAS_MAP[tok], None
    for slug, kw_list in UNSUPPORTED_NICHE_KEYWORDS.items():
        for kw in kw_list:
            if re.search(rf"\b{re.escape(kw)}\b", cleaned):
                return None, slug
    if re.fullmatch(r"c\d{2,3}", cleaned):
        return None, None
    slug_cand = sanitize_niche_slug(tokens[0])
    if slug_cand and slug_cand not in QUALIFIER_WORDS_SKIP:
        return None, slug_cand
    return None, None


def _parse_only_and_no_niche_rules(t: str) -> tuple[list[str], list[str], str | None, str]:
    """English + Hinglish rules parser for 'only/sirf <niche> creators [chahiye]' and 'no/bina <niche> creators / <niche> creators hata do'."""
    only_niches: list[str] = []
    excl_niches: list[str] = []
    unsup: str | None = None
    cleaned_t = t

    noun_pat = r"(?:creators?|influencers?|youtubers?|channels?|vloggers?)"

    # English + Hinglish exclusions
    for pat in (
        rf"\b(?:no|without|exclude|avoid|skip|drop|ban|bina)\s+([a-z][a-z\s&_-]{{1,24}}?)\s+{noun_pat}\b",
        rf"\b([a-z][a-z\s&_-]{{1,24}}?)\s+{noun_pat}\s+(?:hata\s*do|nahi\s+chahiye|nhi\s+chahiye|nikal\s*do|nikaal\s*do)\b",
    ):
        for m in list(re.finditer(pat, cleaned_t)):
            sup, bad = _resolve_rule_niche_phrase(m.group(1))
            if sup:
                if sup not in excl_niches:
                    excl_niches.append(sup)
                cleaned_t = cleaned_t.replace(m.group(0), " ")
            elif bad and unsup is None:
                unsup = bad
                cleaned_t = cleaned_t.replace(m.group(0), " ")

    # English + Hinglish inclusions ("only cooking creators", "sirf cooking creators chahiye", "sirf cooking chahiye")
    for pat in (
        rf"\b(?:only|sirf)\s+([a-z][a-z\s&_-]{{1,24}}?)\s+{noun_pat}(?:\s+(?:chahiye|chaiye|lo|rakho))?\b",
        r"\bsirf\s+([a-z][a-z\s&_-]{1,20}?)\s+(?:chahiye|chaiye)\b",
    ):
        for m in list(re.finditer(pat, cleaned_t)):
            sup, bad = _resolve_rule_niche_phrase(m.group(1))
            if sup:
                if sup not in only_niches:
                    only_niches.append(sup)
            elif bad and unsup is None:
                unsup = bad

    return only_niches, excl_niches, unsup, cleaned_t


def regex_compile_constraints(goal: str) -> dict:
    t = goal.lower()
    parsed_budget = parse_budget_inr_optional(t)
    budget = parsed_budget if parsed_budget is not None else 1_000_000

    only_niches, excl_niches, rule_unsup, cleaned_t = _parse_only_and_no_niche_rules(t)
    target_niche, audience_niche, allowed_niches, niche_explicit = extract_brand_fit_niches(cleaned_t)
    if only_niches:
        allowed_niches = list(only_niches)
        target_niche = only_niches[0]
        audience_niche = only_niches[1] if len(only_niches) > 1 else None
        niche_explicit = True
    if excl_niches:
        base_pool = list(allowed_niches) if allowed_niches else list(SUPPORTED_SPECIFIC_NICHES)
        remaining = [n for n in base_pool if n not in set(excl_niches)]
        if remaining:
            allowed_niches = remaining
            target_niche = remaining[0] if len(remaining) == 1 else "all"
            if audience_niche in set(excl_niches):
                audience_niche = None
            niche_explicit = True
    unsupported_niche: str | None = rule_unsup
    if not unsupported_niche and not niche_explicit:
        unsupported_niche = detect_unsupported_niche(cleaned_t)
    niche = target_niche

    if re.search(r"\b(?:max\s+floor|maximum\s+floor|strictest\s+floor)\b", t):
        risk_preset, risk = "max_floor", 1.00
    elif re.search(r"\b(?:defensive|ultra\s+safe|very\s+safe)\b", t):
        risk_preset, risk = "defensive", 0.85
    elif re.search(r"\b(?:safe|conservative|low\s+risk|lower\s+risk|less\s+risk|kam\s+risk|reduce\s+risk|too\s+risky|zyada\s+risky|play\s+it\s+safe|floor|guaranteed)\b", t):
        risk_preset, risk = "safe", 0.65
    elif re.search(r"\b(?:prudent|cautious)\b", t):
        risk_preset, risk = "prudent", 0.50
    elif re.search(r"\b(?:max\s+upside|maximum\s+upside|all[- ]out)\b", t):
        risk_preset, risk = "max_upside", 0.00
    elif re.search(r"\b(?:aggressive|max\s+reach|growth|high\s+upside|upside)\b", t):
        risk_preset, risk = "growth", 0.15
    else:
        risk_preset, risk = "balanced", 0.35

    cap = 0.40
    m_cap_l = re.search(r"\b(?:max|cap|under|below|no\s+more\s+than)\s*(?:rs\.?|₹)?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|l)\b\s*(?:per|each|one|single)?", t)
    if m_cap_l:
        cap = max(0.15, min(1.0, (float(m_cap_l.group(1)) * 100_000) / max(budget, 1)))
    m_cap_pct = re.search(r"\b(\d{2,3})\s*%\s*(?:cap|max|per\s+creator|share)?\b", t)
    if m_cap_pct and int(m_cap_pct.group(1)) <= 100:
        cap = max(0.15, min(1.0, int(m_cap_pct.group(1)) / 100.0))

    min_trust = 0.0
    m_trust = re.search(r"\b(?:trust|reliability)\s*(?:>=|>|above|at\s+least)?\s*(0?\.\d+|1\.0+)\b", t)
    if m_trust:
        min_trust = max(0.0, min(1.0, float(m_trust.group(1))))
    elif re.search(r"\b(?:clean\s+only|only\s+clean|sirf\s+clean|clean\s+creators?|clean\s+influencers?|audit\s+clean|strict\s+audit|verified\s+only|only\s+verified|risky\s+creators?\s+hata\s*do|risky\s+hata\s*do|unsafe\s+creators?\s+hata\s*do|no\s+risky\s+creators?)\b", t):
        min_trust = 0.90

    exclude_ad_fatigue = bool(re.search(r"\b(?:no|without|avoid|exclude|skip|bina)\s+(?:ad|sponsored)\s+fatigue\b", t))
    avoid_fading = bool(re.search(r"\b(?:no|avoid|skip|exclude)\s+(?:fading|declining)\b|\bonly\s+growing\b", t))

    target_views = None
    m_tv = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:m|million|mn)\s*(?:views|reach|impressions)\b", t)
    if m_tv:
        target_views = int(round(float(m_tv.group(1)) * 1_000_000))
    else:
        m_tv_k = re.search(r"\b(\d+(?:\.\d+)?)\s*k\s*(?:views|reach|impressions)\b", t)
        if m_tv_k:
            target_views = int(round(float(m_tv_k.group(1)) * 1_000))

    force_include, exclude = extract_creator_lists(t)
    conflict_ids = sorted(set(force_include) & set(exclude))

    intent = "unsupported_niche" if unsupported_niche else ("clarify" if conflict_ids else "optimize_campaign")
    return {
        "intent": intent,
        "budget_inr": max(50_000, min(budget, 5_000_000)),
        "budget_explicit": parsed_budget is not None,
        "target_niche": niche,
        "audience_niche": audience_niche,
        "allowed_niches": allowed_niches,
        "niche_explicit": niche_explicit,
        "unsupported_niche": unsupported_niche,
        "risk_preset": risk_preset,
        "risk_aversion": risk,
        "max_budget_share": round(cap, 2),
        "min_trust": round(min_trust, 2),
        "exclude_ad_fatigue": exclude_ad_fatigue,
        "avoid_fading": avoid_fading,
        "target_views": target_views,
        "force_include": force_include,
        "exclude": exclude,
        "conflict_ids": conflict_ids,
    }


def _call_gemini_json(prompt: str, timeout_s: int = 8) -> tuple[dict | None, str, str | None]:
    model = get_gemini_model()
    api_key = load_env_key("GEMINI_API_KEY")
    if not api_key:
        return None, model, "GEMINI_API_KEY is not set in environment or .env"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
    }).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        m = re.search(r"\{.*\}", text, re.S)
        parsed = json.loads(m.group(0) if m else text)
        if not isinstance(parsed, dict):
            return None, model, "Gemini returned non-object JSON"
        return parsed, model, None
    except urllib.error.HTTPError as e:
        return None, model, f"Gemini HTTP {e.code} ({model})"
    except Exception as e:
        return None, model, f"Gemini request failed ({type(e).__name__})"


def _safe_int_in_range(val: object, lo: int, hi: int) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        n = int(round(float(val)))
        if lo <= n <= hi:
            return n
    return None


def _safe_float_in_range(val: object, lo: float, hi: float) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        if lo <= f <= hi:
            return f
    return None


def _safe_creator_list(val: object) -> list[str] | None:
    if not isinstance(val, list):
        return None
    out: list[str] = []
    for item in val:
        if isinstance(item, str):
            cid = item.strip().upper()
            if cid in VALID_CREATOR_IDS and cid not in out:
                out.append(cid)
    return out


def validate_goal_intent(parsed: dict, goal: str, base: dict) -> tuple[dict, str | None]:
    allowed_intents = {"optimize_campaign", "unsupported_niche", "clarify"}
    raw_intent = parsed.get("intent")
    intent = raw_intent if isinstance(raw_intent, str) and raw_intent in allowed_intents else base["intent"]

    raw_niche = parsed.get("target_niche")
    raw_aud = parsed.get("audience_niche")
    if base.get("audience_niche") and base["target_niche"] in SUPPORTED_SPECIFIC_NICHES:
        target_niche = base["target_niche"]
        audience_niche = base["audience_niche"]
        allowed_niches = list(base["allowed_niches"])
        niche_explicit = True
    elif isinstance(raw_niche, str) and raw_niche in VALID_NICHES:
        target_niche = raw_niche
        niche_explicit = raw_niche != "all" or has_all_niches_mention(goal)
        if (
            isinstance(raw_aud, str)
            and raw_aud in SUPPORTED_SPECIFIC_NICHES
            and raw_aud != target_niche
            and re.search(NICHE_KEYWORD_MAP[raw_aud], goal.lower())
        ):
            audience_niche = raw_aud
            allowed_niches = [target_niche, raw_aud] if target_niche in SUPPORTED_SPECIFIC_NICHES else [raw_aud]
        elif target_niche in SUPPORTED_SPECIFIC_NICHES:
            audience_niche = None
            allowed_niches = [target_niche]
        else:
            audience_niche = None
            allowed_niches = list(SUPPORTED_SPECIFIC_NICHES)
    else:
        target_niche = base["target_niche"]
        audience_niche = base.get("audience_niche")
        allowed_niches = list(base.get("allowed_niches", SUPPORTED_SPECIFIC_NICHES))
        niche_explicit = base["niche_explicit"]

    unsupported_niche = sanitize_niche_slug(parsed.get("unsupported_niche"))
    if intent == "unsupported_niche" and not unsupported_niche:
        unsupported_niche = base["unsupported_niche"]
    if base["unsupported_niche"] and not niche_explicit:
        unsupported_niche = unsupported_niche or base["unsupported_niche"]
        intent = "unsupported_niche"

    budget_inr = base["budget_inr"]
    budget_explicit = base["budget_explicit"]
    if has_budget_amount_in_text(goal):
        llm_b = _safe_int_in_range(parsed.get("budget_inr"), 50_000, 5_000_000)
        if llm_b is not None:
            budget_inr = llm_b
            budget_explicit = True

    cap = base["max_budget_share"]
    if has_cap_mention_in_text(goal):
        llm_cap = _safe_float_in_range(parsed.get("max_budget_share"), 0.15, 1.0)
        if llm_cap is not None:
            cap = round(llm_cap, 2)

    min_trust = base["min_trust"]
    if has_trust_mention_in_text(goal):
        llm_tr = _safe_float_in_range(parsed.get("min_trust"), 0.0, 1.0)
        if llm_tr is not None:
            min_trust = round(llm_tr, 2)

    target_views = base["target_views"]
    if has_views_mention_in_text(goal):
        llm_tv = _safe_int_in_range(parsed.get("target_views"), 50_000, 100_000_000)
        if llm_tv is not None:
            target_views = llm_tv
    else:
        target_views = None

    raw_rp = parsed.get("risk_preset")
    if isinstance(raw_rp, str) and raw_rp in RISK_PRESET_MAP:
        risk_preset = raw_rp
        risk = RISK_PRESET_MAP[raw_rp]
    else:
        risk_preset = base["risk_preset"]
        risk = base["risk_aversion"]

    exc_fatigue = parsed["exclude_ad_fatigue"] if isinstance(parsed.get("exclude_ad_fatigue"), bool) else base["exclude_ad_fatigue"]
    av_fading = parsed["avoid_fading"] if isinstance(parsed.get("avoid_fading"), bool) else base["avoid_fading"]

    llm_force = _safe_creator_list(parsed.get("force_include"))
    llm_excl = _safe_creator_list(parsed.get("exclude"))
    force_include = llm_force if llm_force is not None else base["force_include"]
    exclude = llm_excl if llm_excl is not None else base["exclude"]

    mentioned_ids = {m.upper() for m in re.findall(r"\bc\d{2,3}\b", goal, re.I)}
    force_include = [c for c in force_include if c in mentioned_ids]
    exclude = [c for c in exclude if c in mentioned_ids]
    conflict_ids = sorted(set(force_include) & set(exclude))
    if conflict_ids:
        intent = "clarify"

    if unsupported_niche:
        intent = "unsupported_niche"
        target_niche = "all"
        audience_niche = None
        allowed_niches = list(SUPPORTED_SPECIFIC_NICHES)

    return {
        "intent": intent,
        "budget_inr": budget_inr,
        "budget_explicit": budget_explicit,
        "target_niche": target_niche,
        "audience_niche": audience_niche,
        "allowed_niches": allowed_niches,
        "niche_explicit": niche_explicit,
        "unsupported_niche": unsupported_niche,
        "risk_preset": risk_preset,
        "risk_aversion": risk,
        "max_budget_share": cap,
        "min_trust": min_trust,
        "exclude_ad_fatigue": exc_fatigue,
        "avoid_fading": av_fading,
        "target_views": target_views,
        "force_include": force_include,
        "exclude": exclude,
        "conflict_ids": conflict_ids,
    }, None


def _all_niche_options() -> list[dict]:
    opts = [{"label": f"All {len(CREATORS_DF)} creators", "patch": {"target_niche": "all", "use_goal_parser": False}}]
    for slug in SUPPORTED_SPECIFIC_NICHES:
        opts.append({"label": NICHE_LABELS[slug], "patch": {"target_niche": slug, "use_goal_parser": False}})
    return opts


def build_clarifying_question(comp: dict, goal: str, current_plan: dict | None = None) -> dict | None:
    if comp.get("unsupported_niche"):
        label = comp["unsupported_niche"].replace("_", " ")
        return {
            "id": "unsupported_niche",
            "reason": "unsupported_niche",
            "question": f"There are no {label} creators in this {len(CREATORS_DF)}-creator pool. Should we run the plan across all {len(CREATORS_DF)} creators, or pick one of the 7 available niches?",
            "options": _all_niche_options(),
        }

    conflicts = comp.get("conflict_ids") or []
    if conflicts:
        cid = conflicts[0]
        return {
            "id": "creator_conflict",
            "reason": "conflicting_constraints",
            "question": f"You asked to both include and exclude {cid}. Should {cid} be forced into the plan or excluded?",
            "options": [
                {"label": f"Force include {cid}", "patch": {"force_include": [c for c in comp["force_include"] if c != cid] + [cid], "exclude": [c for c in comp["exclude"] if c != cid], "use_goal_parser": False}},
                {"label": f"Exclude {cid}", "patch": {"exclude": [c for c in comp["exclude"] if c != cid] + [cid], "force_include": [c for c in comp["force_include"] if c != cid], "use_goal_parser": False}},
            ],
        }

    if goal.strip() and not comp.get("budget_explicit"):
        niche_note = " (You can also choose a niche under Details.)" if not comp.get("niche_explicit") else ""
        assumed_lbl = _fmt_inr_plain(comp["budget_inr"])
        return {
            "id": "budget_inr",
            "reason": "missing_budget",
            "question": f"No budget was specified, so {assumed_lbl} is assumed for this preview. What budget should we optimize for?{niche_note}",
            "options": [
                {"label": "₹6,00,000", "patch": {"budget_inr": 600_000, "use_goal_parser": False}},
                {"label": "₹8,00,000", "patch": {"budget_inr": 800_000, "use_goal_parser": False}},
                {"label": "₹10,00,000 (assumed)", "patch": {"budget_inr": 1_000_000, "use_goal_parser": False}},
                {"label": "₹12,00,000", "patch": {"budget_inr": 1_200_000, "use_goal_parser": False}},
                {"label": "₹15,00,000", "patch": {"budget_inr": 1_500_000, "use_goal_parser": False}},
            ],
        }

    if goal.strip() and not comp.get("niche_explicit") and current_plan is not None:
        base_sig = {(p["creator_id"], p["posts"]) for p in current_plan.get("picks", [])}
        would_change = False
        for alt_niche in SUPPORTED_SPECIFIC_NICHES:
            _, alt_excl = compute_brand_fit_excludes([alt_niche], comp.get("exclude", []))
            alt = optimize_campaign(
                CREATORS_DF,
                budget_inr=comp["budget_inr"],
                target_niche="all",
                risk_aversion=comp["risk_aversion"],
                max_budget_share=comp["max_budget_share"],
                force_include=comp.get("force_include"),
                exclude=alt_excl,
                min_trust=comp["min_trust"],
                exclude_ad_fatigue=comp["exclude_ad_fatigue"],
                avoid_fading=comp["avoid_fading"],
            )
            if alt.get("success"):
                alt_sig = {(p["creator_id"], p["posts"]) for p in alt.get("picks", [])}
                if alt_sig != base_sig:
                    would_change = True
                    break
        if would_change:
            return {
                "id": "target_niche",
                "reason": "missing_niche",
                "question": "Which product niche should this plan prioritize? Choosing a niche changes the selected creators.",
                "options": _all_niche_options(),
            }

    return None


def compile_constraints(goal: str) -> tuple[dict, dict]:
    base = regex_compile_constraints(goal)
    model = get_gemini_model()
    if not goal.strip():
        return base, {"source": "rules_manual", "model": model, "fallback_used": False, "fallback_reason": None, "llm_numbers_allowed": False}

    prompt = (
        "Parse this English or Hinglish influencer campaign brief into structured intent and constraints as STRICT JSON ONLY. "
        "Do NOT include prose, explanations, forecasts, or any invented numbers. "
        "Supported creator niches (ONLY these 7): skincare_beauty, tech_gadgets, fitness_nutrition, finance_student, cooking_food, college_education, fashion_lifestyle. "
        "Examples: 'sirf cooking creators chahiye' -> target_niche='cooking_food'; 'only gaming creators' -> intent='unsupported_niche', unsupported_niche='gaming'; "
        "'budget 6 lakh kar do' -> budget_inr=600000; 'risky creators hata do' -> min_trust=0.90. "
        "Allowed keys ONLY: "
        "intent ('optimize_campaign'|'unsupported_niche'|'clarify'), "
        "budget_inr (int or null; ONLY if user stated a budget amount), "
        "target_niche ('skincare_beauty'|'tech_gadgets'|'fitness_nutrition'|'finance_student'|'cooking_food'|'college_education'|'fashion_lifestyle'|'all'), "
        "audience_niche (one of those 7 or null; optional second category ONLY if brief names a target audience matching one of them), "
        "unsupported_niche (short lowercase slug or null; ONLY if user requested a niche outside those 7, e.g. 'gaming', 'travel', 'automotive'), "
        "risk_preset ('max_upside'|'growth'|'balanced'|'prudent'|'safe'|'defensive'|'max_floor'), "
        "max_budget_share (float 0.15-1.0 or null; ONLY if user stated a cap), "
        "min_trust (float 0.0-1.0 or null; ONLY if user stated trust/clean/no-risky requirement), "
        "exclude_ad_fatigue (bool), avoid_fading (bool), "
        "target_views (int or null; ONLY if user stated a view/reach target), "
        "force_include (array of Cxxx IDs mentioned), exclude (array of Cxxx IDs mentioned). "
        f"Brief: {goal}"
    )
    parsed, used_model, err = _call_gemini_json(prompt, timeout_s=15)
    if parsed is None:
        return base, {
            "source": "rules_fallback",
            "model": used_model,
            "fallback_used": True,
            "fallback_reason": err or "LLM unavailable",
            "llm_numbers_allowed": False,
        }
    validated, val_err = validate_goal_intent(parsed, goal, base)
    if val_err:
        return base, {
            "source": "rules_fallback",
            "model": used_model,
            "fallback_used": True,
            "fallback_reason": val_err,
            "llm_numbers_allowed": False,
        }
    return validated, {
        "source": "gemini",
        "model": used_model,
        "fallback_used": False,
        "fallback_reason": None,
        "llm_numbers_allowed": False,
    }


def regex_parse_pushback(msg: str, current_budget: int) -> dict:
    """Deterministic English + Hinglish word-boundary pushback parser."""
    t_low = normalize_spoken_currency_text(msg.lower().strip())
    mentioned = extract_mentioned_creator_ids(msg)
    cid = mentioned[0] if mentioned else None

    # Hinglish / English counterfactual: "<creator_id> ko kyun nahi liya" / "Why not C302?" / "Why not creator 302?"
    if cid and re.search(r"\b(?:why|compare|negotiate|price|worth|kyun\s+nahi|kyu\s+nahi|kyun\s+nhi|kyu\s+nhi|kyun\s+drop|nahi\s+liya|nhi\s+liya)\b|\bnot\s+(?:c\d{2,3}|(?:creator|influencer)\s*#?\s*\d{1,3})\b", t_low):
        return {"action": "counterfactual", "creator_id": cid}
    if cid and re.search(r"\b(?:drop|remove|exclude|replace|ban|hata\s*do|nikaal\s*do|nikal\s*do)\b", t_low):
        return {"action": "exclude", "creator_id": cid}
    if cid and re.search(r"\b(?:force|add|include|use|rakho|le\s*lo)\b", t_low):
        return {"action": "force_include", "creator_id": cid}

    # Rules fallback for "only/sirf <niche> creators [chahiye]" and "no/bina <niche> creators / <niche> creators hata do"
    only_niches, excl_niches, rule_unsup, _ = _parse_only_and_no_niche_rules(t_low)
    if rule_unsup:
        return {"action": "unsupported_niche", "unsupported_niche": rule_unsup}
    if only_niches:
        return {"action": "set_niche", "target_niche": only_niches[0]}
    if excl_niches:
        return {"action": "exclude_niche", "exclude_niche": excl_niches[0]}

    # Unsupported niche pushback outside the 7 supported v4 niches
    unsup = detect_unsupported_niche(t_low)
    if unsup:
        return {"action": "unsupported_niche", "unsupported_niche": unsup}

    if re.search(r"\b(?:ad|sponsored)\s+fatigue\b|\bfatigue\b", t_low):
        allow = bool(re.search(r"\ballow\s+(?:ad\s+)?fatigue\b", t_low))
        return {"action": "exclude_ad_fatigue", "flag_value": not allow}
    if re.search(r"\b(?:fading|declining)\b", t_low):
        allow = bool(re.search(r"\ballow\s+(?:fading|declining)\b", t_low))
        return {"action": "avoid_fading", "flag_value": not allow}
    if re.search(r"\b(?:trust|clean\s+only|only\s+clean|sirf\s+clean|clean\s+creators?|clean\s+influencers?|audit\s+clean|strict\s+audit|verified\s+only|only\s+verified|risky\s+creators?\s+hata\s*do|risky\s+hata\s*do|risky\s+logo\s+ko\s+hata\s*do|unsafe\s+creators?\s+hata\s*do|flagged\s+creators?\s+hata\s*do|no\s+risky\s+creators?)\b", t_low):
        m_tr = re.search(r"\b(0?\.\d+|1\.0+)\b", t_low)
        return {"action": "set_min_trust", "min_trust": max(0.0, min(1.0, float(m_tr.group(1)))) if m_tr else 0.90}

    # Fixed word-boundary currency detection: NEVER match "rs" inside "creators", "others", "filters", "first"
    budget_cue = bool(re.search(r"\b(?:budget|cut\s+to|kar\s*do|karo|lakhs?|lacs?|inr|crores?)\b|₹|\brs\.?\s*\d|\b\d+(?:\.\d+)?\s*l\b", t_low))
    parsed_b = parse_budget_inr_optional(t_low)
    if budget_cue and parsed_b is not None:
        return {"action": "set_budget", "budget_inr": max(50_000, min(parsed_b, 5_000_000))}

    # Risk mode switches (English + Hinglish)
    if re.search(r"\b(?:max\s+floor|maximum\s+floor)\b", t_low):
        return {"action": "set_risk", "risk_preset": "max_floor"}
    if re.search(r"\bdefensive\b", t_low):
        return {"action": "set_risk", "risk_preset": "defensive"}
    if re.search(r"\b(?:safe|conservative|floor|too\s+risky|zyada\s+risky|less\s+risk|kam\s+risk|lower\s+risk|reduce\s+risk|safer|play\s+it\s+safe)\b", t_low):
        return {"action": "set_risk", "risk_preset": "safe"}
    if re.search(r"\bprudent\b", t_low):
        return {"action": "set_risk", "risk_preset": "prudent"}
    if re.search(r"\bbalanced\b", t_low):
        return {"action": "set_risk", "risk_preset": "balanced"}
    if re.search(r"\b(?:max\s+upside|maximum\s+upside)\b", t_low):
        return {"action": "set_risk", "risk_preset": "max_upside"}
    if re.search(r"\b(?:aggressive|upside|growth)\b", t_low):
        return {"action": "set_risk", "risk_preset": "growth"}
    if re.search(r"\breset\b", t_low):
        return {"action": "reset"}

    return {"action": "unknown"}


def parse_pushback_intent(msg: str, current_budget: int) -> tuple[dict, dict]:
    base = regex_parse_pushback(msg, current_budget)
    prompt = (
        "Classify this English or Hinglish influencer campaign pushback message into STRICT JSON ONLY. "
        "Do NOT generate prose, explanations, forecasts, or invented numbers. "
        "Supported creator niches (ONLY these 7): skincare_beauty, tech_gadgets, fitness_nutrition, finance_student, cooking_food, college_education, fashion_lifestyle. "
        "Hinglish examples: "
        "'budget 6 lakh kar do' -> {\"action\":\"set_budget\",\"budget_inr\":600000}; "
        "'C297 ko kyun nahi liya' -> {\"action\":\"counterfactual\",\"creator_id\":\"C297\"}; "
        "'risky creators hata do' -> {\"action\":\"set_min_trust\",\"min_trust\":0.9}; "
        "'sirf cooking creators chahiye' -> {\"action\":\"set_niche\",\"target_niche\":\"cooking_food\"}; "
        "'only gaming creators' -> {\"action\":\"unsupported_niche\",\"unsupported_niche\":\"gaming\"}. "
        "Action definitions: "
        "'counterfactual' = user asks why a specific Cxxx was not picked, compares Cxxx, or asks negotiation price; "
        "'exclude' = user says drop/remove/exclude/ban/hata do a specific creator Cxxx; "
        "'force_include' = user explicitly says force/add/include a specific creator Cxxx; "
        "'set_min_trust' = user asks for clean/verified/no-risky creators or trust/reliability threshold (0.90 for clean/risky); "
        "'exclude_ad_fatigue' = user mentions ad fatigue (flag_value=true to exclude fatigue, false to allow); "
        "'avoid_fading' = user mentions fading/declining topics (flag_value=true to avoid fading, false to allow); "
        "'set_budget' = user gives a new budget amount (budget_inr ONLY if an amount is explicitly stated); "
        "'set_cap' = user gives a per-creator share cap (max_budget_share ONLY if stated); "
        "'set_niche' = user switches to ONLY one of the 7 supported niches; "
        "'exclude_niche' = user excludes one of the 7 supported niches; "
        "'unsupported_niche' = user requests or excludes a niche outside those 7 (e.g. gaming, travel, automotive); "
        "'set_risk' = user switches risk mode ('max_upside'|'growth'|'balanced'|'prudent'|'safe'|'defensive'|'max_floor'); "
        "'set_target_views' = user gives a view/reach target (target_views ONLY if stated); "
        "'reset' = reset overrides/constraints; "
        "'unknown' = unclear or unsupported request. "
        "Allowed keys ONLY: "
        "action, creator_id (Cxxx or null), budget_inr (int or null), max_budget_share (float 0.15-1.0 or null), "
        "target_niche (valid niche or null), exclude_niche (valid specific niche or null), unsupported_niche (short lowercase slug or null), "
        "risk_preset (valid preset or null), min_trust (float 0.0-1.0 or null), flag_value (bool or null), target_views (int or null). "
        f"Message: {msg}"
    )
    parsed, used_model, err = _call_gemini_json(prompt, timeout_s=15)
    if parsed is None:
        return base, {
            "source": "rules_fallback",
            "model": used_model,
            "fallback_used": True,
            "fallback_reason": err or "LLM unavailable",
            "llm_numbers_allowed": False,
        }
    allowed_actions = {
        "counterfactual", "exclude", "force_include", "set_budget", "set_cap",
        "set_niche", "exclude_niche", "set_risk", "set_min_trust", "exclude_ad_fatigue",
        "avoid_fading", "set_target_views", "reset", "unsupported_niche", "unknown",
    }
    action = parsed.get("action") if isinstance(parsed.get("action"), str) and parsed.get("action") in allowed_actions else base["action"]
    # Never let Gemini "unknown" override a valid deterministic rules parse (e.g. spoken "creator 302" / "six lakh")
    if action == "unknown" and base["action"] != "unknown":
        action = base["action"]
    out: dict = {"action": action}
    mentioned_ids = set(extract_mentioned_creator_ids(msg))
    raw_cid = parsed.get("creator_id")
    if isinstance(raw_cid, str) and raw_cid.strip().upper() in VALID_CREATOR_IDS and raw_cid.strip().upper() in mentioned_ids:
        out["creator_id"] = raw_cid.strip().upper()
    elif "creator_id" in base:
        out["creator_id"] = base["creator_id"]

    if action in ("counterfactual", "exclude", "force_include") and not out.get("creator_id"):
        out["action"] = "unknown"
    elif action == "exclude_niche":
        en = parsed.get("exclude_niche")
        if isinstance(en, str) and en in SUPPORTED_SPECIFIC_NICHES:
            out["exclude_niche"] = en
        elif isinstance(base.get("exclude_niche"), str) and base["exclude_niche"] in SUPPORTED_SPECIFIC_NICHES:
            out["exclude_niche"] = base["exclude_niche"]
        else:
            out["action"] = "unknown"
    elif action == "set_budget":
        if has_budget_amount_in_text(msg):
            b = _safe_int_in_range(parsed.get("budget_inr"), 50_000, 5_000_000) or base.get("budget_inr")
            if b is not None:
                out["budget_inr"] = b
            else:
                out["action"] = "unknown"
        else:
            out["action"] = "unknown"
    elif action == "set_cap":
        c = _safe_float_in_range(parsed.get("max_budget_share"), 0.15, 1.0) if has_cap_mention_in_text(msg) else None
        if c is not None:
            out["max_budget_share"] = round(c, 2)
        else:
            out["action"] = "unknown"
    elif action == "set_niche":
        rn = parsed.get("target_niche")
        if isinstance(rn, str) and rn in VALID_NICHES:
            out["target_niche"] = rn
        else:
            out["action"] = "unknown"
    elif action == "unsupported_niche":
        slug = sanitize_niche_slug(parsed.get("unsupported_niche")) or base.get("unsupported_niche")
        if slug:
            out["unsupported_niche"] = slug
        else:
            out["action"] = "unknown"
    elif action == "set_risk":
        rp = parsed.get("risk_preset")
        out["risk_preset"] = rp if isinstance(rp, str) and rp in RISK_PRESET_MAP else base.get("risk_preset", "balanced")
    elif action == "set_min_trust":
        mt = _safe_float_in_range(parsed.get("min_trust"), 0.0, 1.0) if has_trust_mention_in_text(msg) else None
        out["min_trust"] = round(mt, 2) if mt is not None else base.get("min_trust", 0.90)
    elif action in ("exclude_ad_fatigue", "avoid_fading"):
        out["flag_value"] = parsed["flag_value"] if isinstance(parsed.get("flag_value"), bool) else base.get("flag_value", True)
    elif action == "set_target_views":
        tv = _safe_int_in_range(parsed.get("target_views"), 50_000, 100_000_000) if has_views_mention_in_text(msg) else None
        if tv is not None:
            out["target_views"] = tv
        else:
            out["action"] = "unknown"

    if out["action"] == "unknown" and base.get("action") != "unknown":
        return base, {
            "source": "rules_fallback",
            "model": used_model,
            "fallback_used": True,
            "fallback_reason": "Gemini returned unknown/incomplete intent; used backup rules",
            "llm_numbers_allowed": False,
        }

    return out, {
        "source": "gemini",
        "model": used_model,
        "fallback_used": False,
        "fallback_reason": None,
        "llm_numbers_allowed": False,
    }


def _compiler_mode_label(meta: dict) -> str:
    if meta["source"] == "gemini":
        return f"AI-parsed ({meta['model']})"
    if meta["source"] == "rules_fallback":
        return "Using backup rules (AI unavailable)"
    return "Manual settings"


def _build_plain_pick_notes(pick: dict, allowed_niches: list[str], product_niche: str, audience_niche: str | None) -> dict:
    p_niche = str(pick.get("primary_niche", ""))
    if set(allowed_niches) == set(SUPPORTED_SPECIFIC_NICHES):
        match_role = "Open category pool"
    elif p_niche == product_niche:
        match_role = "Product category"
    elif audience_niche and p_niche == audience_niche:
        match_role = "Audience category"
    else:
        match_role = "Included override"

    lo = max(float(pick.get("pred_views_low80", 0)), 1.0)
    hi = max(float(pick.get("pred_views_high80", lo)), lo)
    spread = hi / lo
    trust = float(pick.get("trust_factor", 1.0))
    pilot = bool(pick.get("pilot_capped", False))
    stage = str(pick.get("trend_stage", ""))
    posts = int(pick.get("posts", 1))
    cost = int(pick.get("total_cost_inr", 0))
    q50 = int(pick.get("pred_views_q50", 0))

    if pilot or spread >= 8.0 or trust < 0.75:
        conf_level = "Low"
    elif spread >= 4.0 or trust < 0.90:
        conf_level = "Moderate"
    else:
        conf_level = "Higher"

    audit_status = str(pick.get("audit_status", "clean") or "clean")
    raw_flags = [
        f.replace("_", " ")
        for f in str(pick.get("audit_flags", "") or "").split("|")
        if f and f != "none"
    ]
    reasons_conf = [f"past range spans {spread:.1f}x low-to-high"]
    if pilot:
        reasons_conf.append("flagged for review (capped at 1 test post)")
    elif audit_status != "clean" or raw_flags:
        if raw_flags:
            reasons_conf.append(f"has a minor watch flag ({', '.join(raw_flags)})")
        else:
            reasons_conf.append("has minor history flags")
    elif trust < 0.90:
        reasons_conf.append("has minor history flags")
    else:
        reasons_conf.append("clean posting history")
    confidence_reason = "; ".join(reasons_conf).capitalize() + "."

    trend_phrase = (
        "not enough recent topic posts (treated as neutral)"
        if stage == "thin_signal"
        else f"recent topic trend: {stage}"
    )
    post_word = "post" if posts == 1 else "posts"
    pilot_phrase = " Capped to 1 test post until checks are verified." if pilot else ""
    simple_reason = (
        f"{match_role} ({NICHE_LABELS.get(p_niche, p_niche)}). "
        f"Booked {posts} {post_word} for {_fmt_inr_plain(cost)} (simulated fee) "
        f"at ~{_fmt_views_plain(q50)} expected views; {trend_phrase}.{pilot_phrase}"
    )
    return {
        "match_role": match_role,
        "confidence_level": conf_level,
        "confidence_reason": confidence_reason,
        "simple_reason": simple_reason,
    }


def _avg_pick_trust(plan: dict) -> float:
    picks = plan.get("picks", []) or []
    if not picks:
        return 0.0
    total_cost = sum(float(p.get("total_cost_inr", 0)) for p in picks)
    if total_cost > 0:
        return round(sum(float(p.get("trust_factor", 1.0)) * float(p.get("total_cost_inr", 0)) for p in picks) / total_cost, 3)
    return round(sum(float(p.get("trust_factor", 1.0)) for p in picks) / len(picks), 3)


def build_full_response(plan: dict, state: dict, solve_ms: float) -> dict:
    allowed_niches = list(state.get("allowed_niches") or SUPPORTED_SPECIFIC_NICHES)
    product_niche = str(state.get("target_niche", "all"))
    audience_niche = state.get("audience_niche")
    manual_exclude = list(state.get("manual_exclude", []))
    brand_fit_excluded_ids, effective_exclude = compute_brand_fit_excludes(allowed_niches, manual_exclude)
    is_restricted = bool(brand_fit_excluded_ids)

    total_spend = max(int(plan.get("spent_inr", 0)), 1)
    total_views = max(int(plan.get("expected_views_q50", 0)), 1)
    low_efficiency_warnings: list[str] = []
    enriched_picks = []
    for p in plan.get("picks", []):
        item = dict(p)
        item.update(_build_plain_pick_notes(item, allowed_niches, product_niche, audience_niche))
        spend_share_pct = float(item.get("total_cost_inr", 0)) / total_spend * 100.0
        view_share_pct = float(item.get("pred_views_q50", 0)) / total_views * 100.0
        is_low_eff = view_share_pct < (spend_share_pct / 2.0)
        item["spend_share_pct"] = round(spend_share_pct, 1)
        item["view_share_pct"] = round(view_share_pct, 1)
        item["low_view_share_warning"] = is_low_eff
        if is_low_eff:
            warn = (
                f"{item['creator_id']}: {view_share_pct:.1f}% of expected views vs "
                f"{spend_share_pct:.1f}% of spend (under half)."
            )
            item["low_view_share_message"] = warn
            low_efficiency_warnings.append(warn)
        enriched_picks.append(item)
    plan_out = {**plan, "picks": enriched_picks}

    chosen_ids = {p["creator_id"] for p in enriched_picks}
    pool = CREATORS_DF[~CREATORS_DF["creator_id"].isin(chosen_ids | set(effective_exclude))].copy()
    if len(pool) == 0:
        pool = CREATORS_DF[~CREATORS_DF["creator_id"].isin(chosen_ids)].copy()
    top_unpicked = pool.sort_values("subscriber_count_snapshot", ascending=False).head(3)["creator_id"].tolist()
    cut_budget = max(100_000, int(round(state["budget_inr"] * 0.60 / 50_000) * 50_000))
    top_pick = enriched_picks[0]["creator_id"] if enriched_picks else None
    suggestions = []
    if top_unpicked:
        suggestions.append(f"Why not {top_unpicked[0]}?")
    suggestions.append(f"Cut budget to {cut_budget // 100_000}L")
    suggestions.append(f"budget {cut_budget // 100_000} lakh kar do")
    if top_pick:
        suggestions.append(f"Drop {top_pick}")
    suggestions.append("No ad fatigue")
    suggestions.append("risky creators hata do")
    suggestions.append("Switch to safe mode")

    mc = simulate_portfolio_monte_carlo(enriched_picks, target_views=state.get("target_views"), n_sims=2000)
    # Pass target_niche="all" with strict effective_exclude (leaves unmodified backend/optimizer.py untouched)
    frontier = compute_pareto_frontier(
        CREATORS_DF, budget_inr=state["budget_inr"], target_niche="all",
        max_budget_share=state["max_budget_share"], force_include=state.get("force_include"),
        exclude=effective_exclude, min_trust=state.get("min_trust", 0.0),
        exclude_ad_fatigue=state.get("exclude_ad_fatigue", False), avoid_fading=state.get("avoid_fading", False),
    )
    distinct_count = sum(1 for pt in frontier if pt.get("is_distinct")) if frontier else 0
    all_same = distinct_count <= 1

    given_up: list[str] = []
    extra_numbers: list[float] = []
    if is_restricted:
        unrestricted_plan = optimize_campaign(
            CREATORS_DF, budget_inr=state["budget_inr"], target_niche="all",
            risk_aversion=state["risk_aversion"], max_budget_share=state["max_budget_share"],
            force_include=state.get("force_include"), exclude=manual_exclude,
            min_trust=state.get("min_trust", 0.0),
            exclude_ad_fatigue=state.get("exclude_ad_fatigue", False),
            avoid_fading=state.get("avoid_fading", False),
        )
        if unrestricted_plan.get("success"):
            diff_v = int(unrestricted_plan["expected_views_q50"]) - int(plan_out["expected_views_q50"])
            extra_numbers.extend([len(brand_fit_excluded_ids), unrestricted_plan["expected_views_q50"], abs(diff_v)])
            if diff_v > 0:
                given_up.append(
                    f"Staying on-brand excluded {len(brand_fit_excluded_ids)} off-category creators and gave up ~{_fmt_views_plain(diff_v)} expected views compared to an open-category plan ({_fmt_views_plain(unrestricted_plan['expected_views_q50'])})."
                )
            else:
                given_up.append(
                    f"Staying on-brand excluded {len(brand_fit_excluded_ids)} off-category creators with no loss in expected views versus an open-category plan."
                )

    cap_inr = max(float(state["max_budget_share"] * state["budget_inr"]), float(CREATORS_DF["simulated_price_inr"].min()))
    in_brand_df = CREATORS_DF[~CREATORS_DF["creator_id"].isin(set(brand_fit_excluded_ids) | set(manual_exclude))]
    over_cap = in_brand_df[in_brand_df["simulated_price_inr"] > cap_inr].sort_values("subscriber_count_snapshot", ascending=False)
    if len(over_cap) > 0:
        for _, r in over_cap.head(4).iterrows():
            extra_numbers.append(float(r["simulated_price_inr"]))
        cap_list = ", ".join(f"{r['creator_id']} ({_fmt_inr_plain(r['simulated_price_inr'])})" for _, r in over_cap.head(4).iterrows())
        given_up.append(
            f"Over the {int(round(state['max_budget_share'] * 100))}% single-creator limit ({_fmt_inr_plain(cap_inr)}): {cap_list}."
        )
    if top_unpicked:
        given_up.append(
            f"Largest unpicked creators still in your allowed categories: {', '.join(top_unpicked)}."
        )
    if state.get("exclude_ad_fatigue"):
        n_fat = int(in_brand_df["audit_flags"].fillna("").str.contains("ad_fatigue").sum())
        extra_numbers.append(n_fat)
        given_up.append(f"Ad-fatigue filter skipped {n_fat} in-category creators.")
    if state.get("avoid_fading"):
        n_fad = int((in_brand_df["trend_stage"] == "fading").sum())
        extra_numbers.append(n_fad)
        given_up.append(f"Fading-topic filter skipped {n_fad} in-category creators.")
    if not given_up:
        given_up.append("No extra category exclusions or ad-fatigue filters are active beyond your budget and per-creator limit.")

    prove_wrong: list[str] = [
        f"If actual campaign views finish below {_fmt_views_plain(plan_out['expected_views_low80'])}, or lose to simply hiring creators with the best recent views per rupee, this plan underperformed.",
        "Any chosen creator might not publish during your launch window (in past windows, silent creators scored zero views).",
        "Sudden viral hits or flops (3x or larger swings) cannot be predicted before posting from public history.",
        "Creator fees shown here are simulated from subscriber counts; real agency quotes could change which creators make sense.",
        "The total low-to-high view range is not validated for a whole plan (per-window reliability tests failed).",
    ]
    extra_numbers.append(3.0)  # literal threshold in deterministic viral-shock boundary copy
    flagged_picks = [p["creator_id"] for p in enriched_picks if p.get("pilot_capped") or p.get("audit_status") != "clean"]
    if flagged_picks:
        prove_wrong.append(
            f"Check these creators manually before paying full fees (history flags): {', '.join(flagged_picks)}."
        )

    niche_weight_note = None
    if len(allowed_niches) > 1 and any(n not in LEGACY_OPTIMIZER_ALL_KEYS for n in allowed_niches):
        niche_weight_note = (
            "Cross-category note: unmodified backend/optimizer.py applies weight 1.00 to "
            "skincare_beauty/tech_gadgets and default 0.40 to newer v4 category keys when multiple categories are active."
        )
        extra_numbers.extend([1.0, 0.4])

    has_user_target = bool(state.get("target_views") and int(state["target_views"]) > 0)
    target_source = "Your target from goal or details" if has_user_target else None

    active_overrides: list[dict] = []
    for fcid in state.get("force_include", []):
        f_rules = get_creator_blocking_rules(
            fcid,
            budget_inr=state["budget_inr"],
            max_budget_share=state["max_budget_share"],
            min_trust=state.get("min_trust", 0.0),
            exclude_ad_fatigue=state.get("exclude_ad_fatigue", False),
            avoid_fading=state.get("avoid_fading", False),
            allowed_niches=allowed_niches,
            brand_fit_excl=brand_fit_excluded_ids,
            manual_excl=manual_exclude,
        )
        if f_rules:
            active_overrides.append({"creator_id": fcid, "blocking_rules": f_rules})
            for r in f_rules:
                extra_numbers.extend([float(x) for x in re.findall(r"\d+(?:\.\d+)?", r["reason"].replace(",", "")) if len(x) <= 9])

    plan_summary = {
        "categories_used": _format_categories_used(allowed_niches),
        "allowed_niches": allowed_niches,
        "product_niche": product_niche,
        "audience_niche": audience_niche,
        "excluded_by_brand_fit_count": len(brand_fit_excluded_ids),
        "excluded_by_brand_fit_sample": brand_fit_excluded_ids[:8],
        "has_user_target": has_user_target,
        "target_source": target_source,
        "range_label": "not validated for a whole plan",
        "all_risk_options_same_plan": all_same,
        "distinct_risk_plan_count": distinct_count,
        "total_risk_options": len(frontier),
        "low_efficiency_warnings": low_efficiency_warnings,
        "active_overrides": active_overrides,
        "niche_weight_note": niche_weight_note,
        "what_was_given_up": given_up,
        "what_could_prove_wrong": prove_wrong,
    }

    # Programmatic numeric verification across all generated user-facing prose
    allowed_nums = collect_authoritative_numbers(
        plan=plan_out,
        state=state,
        monte_carlo=mc,
        pareto_frontier=frontier,
        plan_summary=plan_summary,
        user_text=str(state.get("goal", "")),
        extra=extra_numbers,
    )
    texts_to_check = (
        [p.get("simple_reason", "") for p in enriched_picks]
        + [p.get("confidence_reason", "") for p in enriched_picks]
        + list(given_up)
        + list(prove_wrong)
    )
    ver = verify_texts_batch(texts_to_check, allowed_nums)

    return {
        "plan": plan_out,
        "state": state,
        "solve_ms": round(solve_ms, 2),
        "monte_carlo": mc,
        "pareto_frontier": frontier,
        "suggested_pushbacks": suggestions,
        "top_unpicked_ids": top_unpicked,
        "all_risk_options_same_plan": all_same,
        "distinct_risk_plan_count": distinct_count,
        "plan_summary": plan_summary,
        "numeric_verification": ver["numeric_verification"],
    }


@app.get("/")
def serve_index():
    if os.path.exists("frontend/index.html"):
        return FileResponse("frontend/index.html")
    return {"status": "Backend Ready (v4). Open Next.js UI or /api/bootstrap."}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "version": "v4",
        "creators": int(len(CREATORS_DF)),
        "niches": int(CREATORS_DF["primary_niche"].nunique()),
    }


@app.get("/api/bootstrap")
def api_bootstrap():
    raw_records = CREATORS_DF.sort_values("pred_views_q50", ascending=False).to_dict(orient="records")
    creators_list = [{k: _clean_json_val(v) for k, v in rec.items()} for rec in raw_records]
    return {
        "version": "v4",
        "total_creators": len(creators_list),
        "niche_count": len(ACTIVE_NICHES),
        "niches": ACTIVE_NICHES,
        "cutoff_date": CUTOFF_DATE_STR,
        "future_window": FUTURE_WINDOW_STR,
        "topics": TOPICS_LIST,
        "gemini_model": get_gemini_model(),
        "step4_audit": {},
        "step6_audit": {},
        "llm_baseline": None,
        "v4_eval_summary": {
            "part2": V4_PART2_DATA,
            "part3": V4_PART3_DATA,
        },
        "creators": creators_list,
        "reality_boundary": [
            "Zero-title privacy schema: public datasets store pre-publish numeric/topic/flag signals only — zero raw video titles, handles, channel IDs, URLs, emails, or phone numbers.",
            "3x sudden viral shocks & breaking-news spikes cannot be predicted pre-publish from public history alone.",
            "Agency fee cards are transparently simulated via monotonic subscriber-tier formulas (real production plugs in live agency quotes).",
            "Full Blind Holdout 80% CQR coverage landed at 77.57% (vs 78%–82% target gate, -0.43 pp); whole-plan ranges remain labeled 'not validated for a whole plan'.",
            "Campaign Auditor synthetic fraud stress test achieved 100.0% precision / 28.12% recall (strong on view spikes 72.73%, blind to bot-comment distortion 0.0% and gradual inflation 10.0%).",
            "Snapshot limitation: subscriber_count_snapshot was collected on 2026-12-30 (post-holdout) and feeds simulated prices and Most-Followed ranking (excluded from ML features).",
            "Optimizer boundary: unmodified backend/optimizer.py retains its legacy NICHE_ADJACENCY['all'] map (1.00 for skincare_beauty/tech_gadgets, default 0.40 for the 5 newer v4 niche keys when multiple niches are active).",
        ],
    }


@app.post("/api/plan")
async def api_plan(request: Request):
    body = await request.json()
    goal = str(body.get("goal", "")).strip()
    force_include = _safe_creator_list(body.get("force_include", [])) or []
    exclude = _safe_creator_list(body.get("exclude", [])) or []
    parsed_intent: dict | None = None
    clarifying_question: dict | None = None

    if goal and body.get("use_goal_parser", True):
        comp, parser_meta = compile_constraints(goal)
        parsed_intent = {
            **{
                k: comp[k]
                for k in (
                    "intent", "budget_inr", "target_niche", "audience_niche", "allowed_niches",
                    "unsupported_niche", "risk_preset", "risk_aversion", "max_budget_share",
                    "min_trust", "exclude_ad_fatigue", "avoid_fading", "target_views",
                    "force_include", "exclude", "conflict_ids",
                )
            },
            "budget_assumed": bool(not comp["budget_explicit"]),
        }
        budget_assumed = bool(not comp["budget_explicit"])
        compiler_mode = _compiler_mode_label(parser_meta)
        allowed_niches = list(comp.get("allowed_niches") or SUPPORTED_SPECIFIC_NICHES)
        audience_niche = comp.get("audience_niche")

        if comp["intent"] == "unsupported_niche" or comp["conflict_ids"]:
            q = build_clarifying_question(comp, goal, current_plan=None)
            state = {
                "goal": goal,
                "budget_inr": comp["budget_inr"],
                "budget_assumed": budget_assumed,
                "target_niche": comp["target_niche"],
                "audience_niche": audience_niche,
                "allowed_niches": allowed_niches,
                "risk_aversion": comp["risk_aversion"],
                "max_budget_share": comp["max_budget_share"],
                "min_trust": comp["min_trust"],
                "exclude_ad_fatigue": comp["exclude_ad_fatigue"],
                "avoid_fading": comp["avoid_fading"],
                "target_views": comp["target_views"],
                "force_include": comp["force_include"],
                "exclude": comp["exclude"],
                "manual_exclude": comp["exclude"],
                "compiler_mode": compiler_mode,
            }
            allowed_nums = collect_authoritative_numbers(state=state, user_text=goal, extra=[len(CREATORS_DF), 7])
            ver = verify_texts_batch([q["question"]] if q else [], allowed_nums)
            return {
                "needs_clarification": True,
                "clarifying_question": q,
                "parsed_intent": parsed_intent,
                "parser_meta": parser_meta,
                "numeric_verification": ver["numeric_verification"],
                "state": state,
                "plan": None,
            }

        budget_inr = comp["budget_inr"]
        target_niche = comp["target_niche"]
        risk_aversion = comp["risk_aversion"]
        max_budget_share = float(body.get("max_budget_share", comp["max_budget_share"])) if body.get("override_cap") else comp["max_budget_share"]
        min_trust = comp["min_trust"]
        exclude_ad_fatigue = comp["exclude_ad_fatigue"]
        avoid_fading = comp["avoid_fading"]
        target_views = comp["target_views"]
        if comp["force_include"]:
            force_include = comp["force_include"]
        manual_exclude = list(comp["exclude"]) if comp["exclude"] else list(exclude)
    else:
        comp = None
        budget_inr = max(50_000, min(int(body.get("budget_inr", 1_000_000)), 5_000_000))
        budget_assumed = False
        raw_niche = str(body.get("target_niche", "all"))
        target_niche = raw_niche if raw_niche in VALID_NICHES else "all"
        raw_allowed = body.get("allowed_niches")
        if isinstance(raw_allowed, list):
            allowed_niches = [n for n in raw_allowed if isinstance(n, str) and n in SUPPORTED_SPECIFIC_NICHES]
            if not allowed_niches:
                allowed_niches = [target_niche] if target_niche in SUPPORTED_SPECIFIC_NICHES else list(SUPPORTED_SPECIFIC_NICHES)
        elif target_niche in SUPPORTED_SPECIFIC_NICHES:
            allowed_niches = [target_niche]
        else:
            allowed_niches = list(SUPPORTED_SPECIFIC_NICHES)
        audience_niche = body.get("audience_niche") if body.get("audience_niche") in SUPPORTED_SPECIFIC_NICHES else None
        manual_exclude = _safe_creator_list(body.get("manual_exclude", exclude)) or []
        risk_aversion = max(0.0, min(1.0, float(body.get("risk_aversion", 0.35))))
        max_budget_share = max(0.15, min(1.0, float(body.get("max_budget_share", 0.40))))
        min_trust = max(0.0, min(1.0, float(body.get("min_trust", 0.0))))
        exclude_ad_fatigue = bool(body.get("exclude_ad_fatigue", False))
        avoid_fading = bool(body.get("avoid_fading", False))
        target_views = _safe_int_in_range(body.get("target_views"), 50_000, 100_000_000)
        parser_meta = {"source": "rules_manual", "model": get_gemini_model(), "fallback_used": False, "fallback_reason": None, "llm_numbers_allowed": False}
        compiler_mode = "Manual settings"

    brand_fit_excluded_ids, effective_exclude = compute_brand_fit_excludes(allowed_niches, manual_exclude)
    if parsed_intent is not None:
        parsed_intent["brand_fit_excluded_count"] = len(brand_fit_excluded_ids)
        parsed_intent["categories_used"] = _format_categories_used(allowed_niches)

    t0 = time.perf_counter()
    plan = optimize_campaign(
        CREATORS_DF, budget_inr=budget_inr, target_niche="all", risk_aversion=risk_aversion,
        max_budget_share=max_budget_share, force_include=force_include, exclude=effective_exclude,
        min_trust=min_trust, exclude_ad_fatigue=exclude_ad_fatigue, avoid_fading=avoid_fading,
    )
    solve_ms = (time.perf_counter() - t0) * 1000.0
    if not plan.get("success"):
        return JSONResponse({"error": plan.get("error", "Could not build a plan under those limits."), "parser_meta": parser_meta}, status_code=400)

    if comp is not None:
        clarifying_question = build_clarifying_question(comp, goal, current_plan=plan)

    state = {
        "goal": goal, "budget_inr": budget_inr, "budget_assumed": budget_assumed, "target_niche": target_niche,
        "audience_niche": audience_niche, "allowed_niches": allowed_niches,
        "risk_aversion": risk_aversion, "max_budget_share": max_budget_share, "min_trust": min_trust,
        "exclude_ad_fatigue": exclude_ad_fatigue, "avoid_fading": avoid_fading, "target_views": target_views,
        "force_include": force_include, "exclude": effective_exclude, "manual_exclude": manual_exclude,
        "brand_fit_excluded_count": len(brand_fit_excluded_ids),
        "compiler_mode": compiler_mode,
    }
    res = build_full_response(plan, state, solve_ms)
    res["needs_clarification"] = False
    res["clarifying_question"] = clarifying_question
    res["parsed_intent"] = parsed_intent
    res["parser_meta"] = parser_meta
    return res


@app.post("/api/pushback")
async def api_pushback(request: Request):
    body = await request.json()
    msg = str(body.get("message", "")).strip()
    confirm_override = bool(body.get("confirm_override", False))
    state = dict(body.get("state", {}))
    budget = int(state.get("budget_inr", 1_000_000))
    niche = str(state.get("target_niche", "all"))
    risk = float(state.get("risk_aversion", 0.35))
    cap = float(state.get("max_budget_share", 0.40))
    min_trust = float(state.get("min_trust", 0.0))
    no_fatigue = bool(state.get("exclude_ad_fatigue", False))
    no_fading = bool(state.get("avoid_fading", False))
    target_views = state.get("target_views")
    force_inc = list(state.get("force_include", []))
    allowed_niches = list(state.get("allowed_niches") or ([niche] if niche in SUPPORTED_SPECIFIC_NICHES else SUPPORTED_SPECIFIC_NICHES))
    audience_niche = state.get("audience_niche")
    manual_excl = list(state.get("manual_exclude", state.get("exclude", [])))
    if "manual_exclude" not in state:
        auto_bf, _ = compute_brand_fit_excludes(allowed_niches, [])
        manual_excl = [c for c in manual_excl if c not in set(auto_bf)]
    brand_fit_excl, effective_excl = compute_brand_fit_excludes(allowed_niches, manual_excl)

    intent, parser_meta = parse_pushback_intent(msg, budget)
    action = intent.get("action", "unknown")
    cid = intent.get("creator_id")

    base_plan = optimize_campaign(
        CREATORS_DF, budget_inr=budget, target_niche="all", risk_aversion=risk,
        max_budget_share=cap, force_include=force_inc, exclude=effective_excl,
        min_trust=min_trust, exclude_ad_fatigue=no_fatigue, avoid_fading=no_fading,
    )
    base_ids = {p["creator_id"] for p in base_plan.get("picks", [])}

    if action == "unsupported_niche":
        label = str(intent.get("unsupported_niche", "requested")).replace("_", " ")
        q = {
            "id": "unsupported_niche",
            "reason": "unsupported_niche",
            "question": f"There are no {label} creators in this {len(CREATORS_DF)}-creator pool. Would you like to keep all {len(CREATORS_DF)} creators or switch to an available niche?",
            "options": _all_niche_options(),
        }
        allowed_nums = collect_authoritative_numbers(state=state, user_text=msg, extra=[len(CREATORS_DF), 7])
        ver = verify_texts_batch([q["question"]], allowed_nums)
        return {
            "action": "clarification",
            "solve_ms": 0.0,
            "clarifying_question": q,
            "parsed_intent": intent,
            "parser_meta": parser_meta,
            "numeric_verification": ver["numeric_verification"],
            "state": state,
        }

    if action == "counterfactual" and cid:
        t0 = time.perf_counter()
        blocking_rules = get_creator_blocking_rules(
            cid,
            budget_inr=budget,
            max_budget_share=cap,
            min_trust=min_trust,
            exclude_ad_fatigue=no_fatigue,
            avoid_fading=no_fading,
            allowed_niches=allowed_niches,
            brand_fit_excl=brand_fit_excl,
            manual_excl=manual_excl,
        )
        outside_brand_fit = any(r["code"] == "brand_fit" for r in blocking_rules)
        keep_mask = ~CREATORS_DF["creator_id"].isin(effective_excl) | (CREATORS_DF["creator_id"] == cid)
        cf_df = CREATORS_DF[keep_mask].reset_index(drop=True)
        cf = explain_why_not(cf_df, cid, budget_inr=budget, target_niche="all", risk_aversion=risk, max_budget_share=cap, min_trust=min_trust, exclude_ad_fatigue=no_fatigue, avoid_fading=no_fading)
        neg = compute_negotiation_price(cf_df, cid, budget_inr=budget, target_niche="all", risk_aversion=risk, max_budget_share=cap, min_trust=min_trust, exclude_ad_fatigue=no_fatigue, avoid_fading=no_fading)
        cf["blocking_rules"] = blocking_rules
        if outside_brand_fit:
            cf["outside_brand_fit"] = True

        if cf.get("already_in_plan"):
            cf["verdict"] = f"{cid} is already in the recommended plan."
        elif cf.get("error"):
            err_clean = _normalize_rs_to_rupee(str(cf["error"]))
            cf["error"] = err_clean
            if blocking_rules:
                block_txt = " ".join(r["reason"] for r in blocking_rules)
                cf["verdict"] = f"Already blocked by your current rules: {block_txt} Could not add {cid} ({err_clean})."
            else:
                cf["verdict"] = err_clean
        else:
            dropped = cf.get("dropped_creators") or []
            dropped_str = ", ".join(dropped) if dropped else "existing post slots"
            vd = int(cf.get("expected_views_delta") or 0)
            vd_pct = float(cf.get("expected_views_delta_pct") or 0.0)
            low_pct = float(cf.get("downside_floor_delta_pct") or 0.0)
            if vd < 0:
                views_phrase = f"expected views drop by {abs(vd):,} ({vd_pct:.1f}%)"
            elif vd > 0:
                views_phrase = f"expected views rise by {vd:,} (+{vd_pct:.1f}%)"
            else:
                views_phrase = "expected views stay roughly unchanged (0.0%)"
            low_phrase = f", and low-end views change by {low_pct:+.1f}%"
            if blocking_rules:
                block_txt = " ".join(r["reason"] for r in blocking_rules)
                cf["verdict"] = (
                    f"Already blocked by your current rules: {block_txt} "
                    f"If forced in anyway, {cid} replaces {dropped_str}: {views_phrase}{low_phrase}."
                )
            else:
                price_str = _fmt_inr_plain(cf.get("creator_price_inr", 0))
                trust_val = float(cf.get("creator_trust_factor", 0.0))
                stage_val = str(cf.get("creator_trend_stage", "neutral"))
                cf["verdict"] = (
                    f"No active rule blocks {cid} ({price_str} simulated fee, reliability {trust_val:.2f}, trend {stage_val}). "
                    f"Adding {cid} replaces {dropped_str}: {views_phrase}{low_phrase}."
                )

        if isinstance(neg.get("note"), str):
            neg["note"] = _normalize_rs_to_rupee(
                neg["note"]
                .replace("CFO Negotiation Target:", "Fee target:")
                .replace("optimal portfolio", "recommended plan")
                .replace("optimal plan", "recommended plan")
                .replace("current trust/trend constraints", "your active rules")
                .replace("trust/trend constraints", "your active rules")
            )
        extra_cf = [10_000]
        for r in blocking_rules:
            extra_cf.extend([float(x) for x in re.findall(r"\d+(?:\.\d+)?", r["reason"].replace(",", "")) if len(x) <= 9])
        allowed_nums = collect_authoritative_numbers(
            state=state, counterfactual=cf, negotiation=neg, user_text=msg, extra=extra_cf
        )
        ver = verify_texts_batch([cf.get("verdict", ""), neg.get("note", "")], allowed_nums)
        return {
            "action": "counterfactual",
            "solve_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "counterfactual": cf,
            "negotiation": neg,
            "parsed_intent": intent,
            "parser_meta": parser_meta,
            "numeric_verification": ver["numeric_verification"],
            "state": state,
        }

    budget_assumed = bool(state.get("budget_assumed", False))
    if action == "exclude" and cid:
        if cid not in manual_excl:
            manual_excl.append(cid)
        if cid in force_inc:
            force_inc.remove(cid)
        action_note = f"Removed {cid} and rebuilt the plan."
    elif action == "force_include" and cid:
        blocking_rules = get_creator_blocking_rules(
            cid,
            budget_inr=budget,
            max_budget_share=cap,
            min_trust=min_trust,
            exclude_ad_fatigue=no_fatigue,
            avoid_fading=no_fading,
            allowed_niches=allowed_niches,
            brand_fit_excl=brand_fit_excl,
            manual_excl=manual_excl,
        )
        if blocking_rules and not confirm_override:
            allowed_nums = collect_authoritative_numbers(state=state, user_text=msg, extra=[
                float(x) for r in blocking_rules for x in re.findall(r"\d+(?:\.\d+)?", r["reason"].replace(",", "")) if len(x) <= 9
            ])
            ver = verify_texts_batch([r["reason"] for r in blocking_rules], allowed_nums)
            return {
                "action": "confirm_override",
                "creator_id": cid,
                "blocking_rules": blocking_rules,
                "message": f"{cid} breaks these active rules. Confirm to include {cid} anyway.",
                "solve_ms": 0.0,
                "parsed_intent": intent,
                "parser_meta": parser_meta,
                "numeric_verification": ver["numeric_verification"],
                "state": state,
            }
        if cid not in force_inc:
            force_inc.append(cid)
        if cid in manual_excl:
            manual_excl.remove(cid)
        if blocking_rules:
            labels = ", ".join(r["label"] for r in blocking_rules)
            action_note = f"Included {cid} with override ({labels}) and rebuilt the plan."
        else:
            action_note = f"Added {cid} and rebuilt the plan."
    elif action == "exclude_ad_fatigue":
        no_fatigue = bool(intent.get("flag_value", True))
        action_note = "Skipped creators flagged for ad fatigue." if no_fatigue else "Allowed creators flagged for ad fatigue."
    elif action == "avoid_fading":
        no_fading = bool(intent.get("flag_value", True))
        action_note = "Skipped creators in fading topics." if no_fading else "Allowed creators in fading topics."
    elif action == "set_min_trust":
        min_trust = max(0.0, min(1.0, float(intent.get("min_trust", 0.90))))
        action_note = f"Kept only creators with reliability at or above {min_trust:.2f}."
    elif action == "set_budget" and intent.get("budget_inr") is not None:
        new_budget = max(50_000, min(int(intent["budget_inr"]), 5_000_000))
        action_note = f"Budget updated from {_fmt_inr_plain(budget)} to {_fmt_inr_plain(new_budget)}."
        budget = new_budget
        budget_assumed = False
    elif action == "set_cap" and intent.get("max_budget_share") is not None:
        cap = max(0.15, min(1.0, float(intent["max_budget_share"])))
        action_note = f"Per-creator budget limit set to {int(round(cap * 100))}%."
    elif action == "set_niche" and intent.get("target_niche") in VALID_NICHES:
        niche = str(intent["target_niche"])
        audience_niche = None
        allowed_niches = [niche] if niche in SUPPORTED_SPECIFIC_NICHES else list(SUPPORTED_SPECIFIC_NICHES)
        action_note = f"Categories updated to {', '.join(_format_categories_used(allowed_niches))}."
    elif action == "exclude_niche" and intent.get("exclude_niche") in SUPPORTED_SPECIFIC_NICHES:
        excl_n = str(intent["exclude_niche"])
        remaining = [n for n in allowed_niches if n != excl_n]
        if not remaining:
            return JSONResponse({
                "error": f"Excluding {NICHE_LABELS.get(excl_n, excl_n)} would leave no categories in the plan.",
                "parsed_intent": intent,
                "parser_meta": parser_meta,
            }, status_code=400)
        allowed_niches = remaining
        audience_niche = None if audience_niche == excl_n else audience_niche
        niche = remaining[0] if len(remaining) == 1 else "all"
        action_note = f"Excluded {NICHE_LABELS.get(excl_n, excl_n)} creators. Categories now: {', '.join(_format_categories_used(allowed_niches))}."
    elif action == "set_target_views" and intent.get("target_views") is not None:
        target_views = int(intent["target_views"])
        action_note = f"View target updated to {_fmt_views_plain(target_views)}."
    elif action == "set_risk":
        rp = str(intent.get("risk_preset", "balanced"))
        risk = RISK_PRESET_MAP.get(rp, 0.35)
        action_note = f"Switched risk preference to {rp.replace('_', ' ').title()}."
    elif action == "reset":
        force_inc, manual_excl, risk, cap, min_trust, no_fatigue, no_fading, target_views = [], [], 0.35, 0.40, 0.0, False, False, None
        allowed_niches, audience_niche, niche = list(SUPPORTED_SPECIFIC_NICHES), None, "all"
        action_note = "Reset filters back to default balanced settings."
    else:
        return JSONResponse({
            "error": "Could not map that request to a plan change. Try: 'budget 6 lakh kar do', '<creator_id> ko kyun nahi liya', 'risky creators hata do', 'sirf cooking creators chahiye', 'No ad fatigue', or 'Switch to safe mode'.",
            "parsed_intent": intent,
            "parser_meta": parser_meta,
        }, status_code=400)

    brand_fit_excl, effective_excl = compute_brand_fit_excludes(allowed_niches, manual_excl)
    t0 = time.perf_counter()
    new_plan = optimize_campaign(
        CREATORS_DF, budget_inr=budget, target_niche="all", risk_aversion=risk,
        max_budget_share=cap, force_include=force_inc, exclude=effective_excl,
        min_trust=min_trust, exclude_ad_fatigue=no_fatigue, avoid_fading=no_fading,
    )
    solve_ms = (time.perf_counter() - t0) * 1000.0
    if not new_plan.get("success"):
        return JSONResponse({"error": new_plan.get("error", "Could not rebuild a plan under those limits."), "parser_meta": parser_meta}, status_code=400)

    new_ids = {p["creator_id"] for p in new_plan["picks"]}
    low80_b = int(base_plan["expected_views_low80"])
    low80_a = int(new_plan["expected_views_low80"])
    trust_b = _avg_pick_trust(base_plan)
    trust_a = _avg_pick_trust(new_plan)
    diff = {
        "note": action_note,
        "budget_before": int(base_plan["budget_inr"]),
        "budget_after": int(new_plan["budget_inr"]),
        "views_before": int(base_plan["expected_views_q50"]),
        "views_after": int(new_plan["expected_views_q50"]),
        "reach_retained_pct": round(new_plan["expected_views_q50"] / max(base_plan["expected_views_q50"], 1) * 100.0, 1),
        "low80_before": low80_b,
        "low80_after": low80_a,
        "downside_floor_delta_pct": round((low80_a - low80_b) / max(low80_b, 1) * 100.0, 1),
        "avg_trust_before": trust_b,
        "avg_trust_after": trust_a,
        "trust_delta": round(trust_a - trust_b, 3),
        "creators_before": int(base_plan["creators_backed"]),
        "creators_after": int(new_plan["creators_backed"]),
        "dropped": sorted(list(base_ids - new_ids)),
        "added": sorted(list(new_ids - base_ids)),
    }
    new_state = {
        **state, "budget_inr": budget, "budget_assumed": budget_assumed, "target_niche": niche,
        "audience_niche": audience_niche, "allowed_niches": allowed_niches,
        "risk_aversion": risk, "max_budget_share": cap, "min_trust": min_trust,
        "exclude_ad_fatigue": no_fatigue, "avoid_fading": no_fading, "target_views": target_views,
        "force_include": force_inc, "exclude": effective_excl, "manual_exclude": manual_excl,
        "brand_fit_excluded_count": len(brand_fit_excl),
        "compiler_mode": _compiler_mode_label(parser_meta),
    }
    res = build_full_response(new_plan, new_state, solve_ms)
    # Include diff note and diff values in numeric verification count
    allowed_nums = collect_authoritative_numbers(
        plan=res["plan"],
        state=new_state,
        monte_carlo=res["monte_carlo"],
        pareto_frontier=res["pareto_frontier"],
        plan_summary=res["plan_summary"],
        diff=diff,
        user_text=msg,
    )
    diff_ver = verify_texts_batch([action_note], allowed_nums)
    prev_nv = res["numeric_verification"]
    tot_inv = prev_nv["llm_invented_numbers"] + diff_ver["numeric_verification"]["llm_invented_numbers"]
    res["numeric_verification"] = {
        "verified": tot_inv == 0,
        "llm_invented_numbers": tot_inv,
        "checked_tokens": prev_nv["checked_tokens"] + diff_ver["numeric_verification"]["checked_tokens"],
        "blocked_texts": prev_nv["blocked_texts"] + diff_ver["numeric_verification"]["blocked_texts"],
        "unverified_tokens": prev_nv["unverified_tokens"] + diff_ver["numeric_verification"]["unverified_tokens"],
    }
    res["action"] = "reoptimized"
    res["diff"] = diff
    res["parsed_intent"] = intent
    res["parser_meta"] = parser_meta
    return res


@app.post("/api/reveal-future")
async def api_reveal_future(request: Request):
    body = await request.json()
    picks = body.get("picks", [])
    budget_inr = int(body.get("budget_inr", 1_000_000))
    max_share = float(body.get("max_budget_share", 0.40))
    creator_results = []
    tot_pred_q50 = tot_pred_lo = tot_pred_hi = tot_actual = in_band_cnt = evaluated_cnt = 0
    for p in picks:
        cid, posts = p["creator_id"], int(p["posts"])
        pred_q50, pred_lo, pred_hi = int(p["pred_views_q50"]), int(p["pred_views_low80"]), int(p["pred_views_high80"])
        if cid in ACTUAL_FUTURE_MAP:
            act_views = int(round(posts * float(ACTUAL_FUTURE_MAP[cid])))
            hit = pred_lo <= act_views <= pred_hi
            evaluated_cnt += 1
            if hit:
                in_band_cnt += 1
            tot_pred_q50 += pred_q50
            tot_pred_lo += pred_lo
            tot_pred_hi += pred_hi
            tot_actual += act_views
            creator_results.append({
                "creator_id": cid, "posts": posts,
                "future_posts_observed": int(FUTURE_POST_COUNTS.get(cid, 0)),
                "pred_q50": pred_q50, "pred_low80": pred_lo, "pred_high80": pred_hi,
                "actual_unseen_views": act_views, "within_80_cqr": hit,
            })
        else:
            creator_results.append({
                "creator_id": cid, "posts": posts, "future_posts_observed": 0,
                "pred_q50": pred_q50, "pred_low80": pred_lo, "pred_high80": pred_hi,
                "actual_unseen_views": None, "within_80_cqr": None,
            })

    bt_pool = CREATORS_DF[CREATORS_DF["pre_cutoff_posts"] >= 3].copy() if "pre_cutoff_posts" in CREATORS_DF.columns else CREATORS_DF.copy()
    cap_inr = max(float(max_share * budget_inr), float(bt_pool["simulated_price_inr"].min()))
    rem, mf_actual = budget_inr, 0.0
    for _, r in bt_pool.sort_values("subscriber_count_snapshot", ascending=False).iterrows():
        pr = int(r["simulated_price_inr"])
        if pr > cap_inr or pr > rem:
            continue
        slots = min(2, int(cap_inr // pr), int(rem // pr))
        if slots > 0:
            rem -= slots * pr
            mf_actual += slots * float(ACTUAL_FUTURE_MAP.get(r["creator_id"], 0.0))
    mf_actual = int(round(mf_actual))

    return {
        "window": FUTURE_WINDOW_LABEL,
        "evaluated_creators": evaluated_cnt,
        "total_creators": len(picks),
        "cqr_hit_count": in_band_cnt,
        "total_pred_q50": tot_pred_q50,
        "total_pred_low80": tot_pred_lo,
        "total_pred_high80": tot_pred_hi,
        "total_actual_unseen_views": tot_actual,
        "portfolio_within_80_band": bool(tot_pred_lo <= tot_actual <= tot_pred_hi) if evaluated_cnt else None,
        "same_budget_most_followed_actual": mf_actual,
        "advantage_vs_most_followed": round(tot_actual / max(mf_actual, 1), 2) if evaluated_cnt else None,
        "three_way_benchmark": None,
        "v4_portfolio_benchmark": (V4_PART3_DATA.get("portfolio_backtest_21_runs") or {}).get("summaries"),
        "creators": creator_results,
    }
