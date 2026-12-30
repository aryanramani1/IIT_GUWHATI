"""
PART 2 (Step 5): Gemini Blind Holdout Baseline on v4 (1,000 stratified posts, seed 42).

- Niche-stratified random sample of EXACTLY 1,000 Blind Holdout posts (50 batches of 20).
- Saves frozen prompt (eval/llm_v4_prompt.txt) and frozen post list (eval/llm_v4_posts.csv,
  zero actual views) with SHA-256 hashes BEFORE calling Gemini.
- Sends ONLY the 36 pre-publish FEATURE_COLS (+ 3 exact expm1 inverses for log1p features).
- Zero actuals, targets, baselines, predictions, creator_id, or post_id sent.
- Runs ONCE. Failed calls counted and reported honestly, never replaced.
- Saves raw replies (eval/llm_v4_raw.jsonl), matched CSV (eval/llm_v4_predictions.csv),
  and summary JSON (eval/llm_v4_results.json).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FEATURES_PATH = ROOT / "data" / "features_v4_model_ready.csv"
BLIND_PREDS_PATH = ROOT / "eval" / "v4_blind_predictions.csv"
LOCK_PATH = ROOT / "eval" / "blind_holdout_lock.json"

PROMPT_PATH = ROOT / "eval" / "llm_v4_prompt.txt"
POSTS_PATH = ROOT / "eval" / "llm_v4_posts.csv"
RAW_JSONL_PATH = ROOT / "eval" / "llm_v4_raw.jsonl"
PREDS_CSV_PATH = ROOT / "eval" / "llm_v4_predictions.csv"
RESULTS_JSON_PATH = ROOT / "eval" / "llm_v4_results.json"

EXPECTED_HOLDOUT_SHA256 = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
SAMPLE_N = 1_000
SEED = 42
BATCH_SIZE = 20
SLEEP_BETWEEN_BATCHES_S = 4.2
MAX_RETRIES_TRANSIENT = 2
TIMEOUT_S = 60
N_BOOT = 10_000

NUM_COLS = [
    "log_duration", "is_short", "is_sponsored_signal", "title_len", "has_question",
    "has_number", "tag_count", "desc_len", "has_links", "publish_hour",
    "publish_dayofweek", "prior_post_count", "same_type_prior_count",
    "same_type_anchor_log", "same_type_std_log", "same_type_momentum",
    "same_type_vs_overall_log", "short_share_prior", "dur_vs_same_type_med_log",
    "overall_ewma_log", "recent_std_log_views_10", "mean_minus_med_log_10",
    "creator_momentum", "recent_like_rate_10", "recent_comment_rate_10",
    "recent_comm_to_like_10", "format_prior_count", "format_lift_prior",
    "days_since_prev_post", "cadence_ratio", "posts_last_30d",
    "sponsored_last_30d", "sponsored_last_90d", "sponsored_vs_organic_ratio",
]
CAT_COLS = ["niche", "content_format"]
FEATURE_COLS = NUM_COLS + CAT_COLS

FORBIDDEN_SUBSTRINGS = (
    "actual_views", "actual_likes", "actual_comments",
    "target_log_views", "target_resid_over_anchor",
    "pred_views_q50", "pred_views_low80", "pred_views_high80",
    "in_80_range", "baseline_recent_mean", "baseline_recent_med",
    "creator_id", "post_id",
)

PROMPT_TEMPLATE = """You are forecasting YouTube video view counts using ONLY pre-publish historical statistics.
Predict each numbered item independently from its own JSON feature object.
Do NOT assume items belong to the same creator. Do NOT output prose or explanations.

Feature definitions (exact model inputs; all history features are computed strictly from posts published BEFORE this post):
- niche: creator category (skincare_beauty, tech_gadgets, fitness_nutrition, finance_student, cooking_food, college_education, fashion_lifestyle)
- content_format: detected video format label
- is_short: 1 if YouTube Short, 0 otherwise
- log_duration: ln(1 + duration_sec); approx_duration_sec is the exact 1-to-1 inverse exp(x)-1
- is_sponsored_signal: 1 if pre-publish title/description signals sponsorship, 0 otherwise
- title_len, has_question, has_number, tag_count, desc_len, has_links: pre-publish metadata features
- publish_hour, publish_dayofweek: UTC publish hour (0-23) and day (0=Mon..6=Sun)
- prior_post_count: number of earlier posts by this creator
- same_type_prior_count: number of earlier posts of the same type (Short vs long-form)
- same_type_anchor_log: ln(1 + anchor_views) for same-type prior posts; approx_same_type_anchor_views is exp(x)-1
- same_type_std_log: historical log-view volatility (std dev of ln(1+views)) for same-type prior posts
- same_type_momentum: recent vs older same-type log-view trend
- same_type_vs_overall_log: same-type log-view anchor minus overall creator log-view baseline
- short_share_prior: fraction of earlier posts that were Shorts
- dur_vs_same_type_med_log: log duration difference vs creator's median same-type duration
- overall_ewma_log: creator's exponentially weighted log(1+views) average; approx_overall_ewma_views is exp(x)-1
- recent_std_log_views_10: log-view volatility over last 10 posts
- mean_minus_med_log_10: ln(1+mean_10) minus ln(1+median_10) over last 10 posts (right-skew signal)
- creator_momentum: recent vs older overall log-view trend
- recent_like_rate_10, recent_comment_rate_10, recent_comm_to_like_10: prior engagement rates
- format_prior_count, format_lift_prior: prior count and log-view lift for this content_format
- days_since_prev_post, cadence_ratio, posts_last_30d: posting cadence features
- sponsored_last_30d, sponsored_last_90d, sponsored_vs_organic_ratio: prior sponsorship frequency/ratio

For EACH item, return:
- idx: exact integer item index from input
- pred_views: non-negative integer point forecast (median expected views)
- low80: non-negative integer lower bound of an 80% prediction interval (10th percentile)
- high80: non-negative integer upper bound of an 80% prediction interval (90th percentile), with low80 <= pred_views <= high80

Return STRICT JSON ONLY as an object with key "predictions" containing an array with exactly one object per input item:
{"predictions": [{"idx": 1, "pred_views": 0, "low80": 0, "high80": 0}]}

Items:
__ITEMS_JSON__
"""


def load_env_config() -> tuple[str, str]:
    env_vals: dict[str, str] = {}
    env_path = ROOT / ".env"
    if env_path.exists():
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env_vals[k.strip()] = v.strip().strip('"').strip("'")
    api_key = os.environ.get("GEMINI_API_KEY") or env_vals.get("GEMINI_API_KEY") or ""
    model = os.environ.get("GEMINI_MODEL") or env_vals.get("GEMINI_MODEL") or DEFAULT_MODEL
    return api_key.strip(), model.strip() or DEFAULT_MODEL


def prep_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["log_duration"] = np.log1p(out["duration_sec"].clip(lower=0))
    out["mean_minus_med_log_10"] = out["recent_mean_log_views_10"] - np.log1p(out["recent_med_views_10"].clip(lower=0))
    return out


def build_feature_payload(row: pd.Series) -> dict:
    assert len(FEATURE_COLS) == 36
    payload: dict = {}
    int_cols = {
        "is_short", "is_sponsored_signal", "title_len", "has_question", "has_number",
        "tag_count", "desc_len", "has_links", "publish_hour", "publish_dayofweek",
        "prior_post_count", "same_type_prior_count", "format_prior_count",
        "posts_last_30d", "sponsored_last_30d", "sponsored_last_90d",
    }
    for col in FEATURE_COLS:
        val = row[col]
        if col in ("niche", "content_format"):
            payload[col] = str(val)
        elif col in int_cols:
            payload[col] = int(round(float(val)))
        else:
            payload[col] = round(float(val), 4)
    payload["approx_duration_sec"] = int(round(math.expm1(max(0.0, float(row["log_duration"])))))
    payload["approx_same_type_anchor_views"] = int(round(math.expm1(max(0.0, float(row["same_type_anchor_log"])))))
    payload["approx_overall_ewma_views"] = int(round(math.expm1(max(0.0, float(row["overall_ewma_log"])))))
    return payload


def verify_no_leakage(text: str) -> None:
    low = text.lower()
    for bad in FORBIDDEN_SUBSTRINGS:
        if bad in low:
            raise RuntimeError(f"LEAKAGE CHECK FAILED: forbidden token '{bad}' found in prompt!")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stratified_sample(te: pd.DataFrame, sample_n: int = SAMPLE_N, seed: int = SEED) -> pd.DataFrame:
    """Proportional niche-stratified random sample summing to EXACTLY sample_n (largest-remainder)."""
    rng = random.Random(seed)
    counts = te["niche"].value_counts().sort_index()
    total = int(counts.sum())
    exact = {n: (int(c) / total) * sample_n for n, c in counts.items()}
    quotas = {n: int(math.floor(exact[n])) for n in counts.index}
    rem = sample_n - sum(quotas.values())
    order_rem = sorted(counts.index, key=lambda n: (exact[n] - quotas[n], n), reverse=True)
    for n in order_rem[:rem]:
        quotas[n] += 1
    assert sum(quotas.values()) == sample_n

    chosen_parts = []
    for n in sorted(quotas.keys()):
        sub = te[te["niche"] == n].sort_values("post_id").reset_index(drop=True)
        idxs = list(range(len(sub)))
        rng.shuffle(idxs)
        chosen_parts.append(sub.iloc[idxs[:quotas[n]]])
    combined = pd.concat(chosen_parts, ignore_index=True)
    # Shuffle combined list so every batch mixes all 7 niches
    shuf_idx = list(range(len(combined)))
    rng.shuffle(shuf_idx)
    ordered = combined.iloc[shuf_idx].reset_index(drop=True)
    ordered["batch_idx"] = [i // BATCH_SIZE for i in range(len(ordered))]
    ordered["idx_in_batch"] = [(i % BATCH_SIZE) + 1 for i in range(len(ordered))]
    return ordered


def call_gemini_raw(api_key: str, model: str, prompt: str) -> tuple[int | None, str | None, str | None]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    last_status: int | None = None
    last_err: str | None = None
    for attempt in range(MAX_RETRIES_TRANSIENT + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                status = resp.getcode()
                env = json.loads(resp.read().decode("utf-8", errors="replace"))
                cands = env.get("candidates") or []
                if not cands:
                    return status, None, "No candidates in response"
                parts = cands[0].get("content", {}).get("parts") or []
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                return status, text, None
        except urllib.error.HTTPError as e:
            last_status = e.code
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:350]
            except Exception:
                pass
            last_err = f"HTTP {e.code}: {err_body}"
            if e.code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES_TRANSIENT:
                time.sleep(10 * (attempt + 1))
                continue
            return last_status, None, last_err
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:260]}"
            if attempt < MAX_RETRIES_TRANSIENT:
                time.sleep(6 * (attempt + 1))
                continue
            return last_status, None, last_err
    return last_status, None, last_err


def parse_batch_reply(raw_text: str | None, expected_count: int) -> dict[int, dict]:
    if not raw_text:
        return {}
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        obj = json.loads(cleaned)
    except Exception:
        return {}
    items = obj.get("predictions") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
    if not isinstance(items, list):
        return {}
    out: dict[int, dict] = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        idx, pv, lo, hi = it.get("idx"), it.get("pred_views"), it.get("low80"), it.get("high80")
        if not isinstance(idx, (int, float)) or isinstance(idx, bool):
            continue
        idx_i = int(idx)
        if not (1 <= idx_i <= expected_count):
            continue
        try:
            pv_f, lo_f, hi_f = float(pv), float(lo), float(hi)
        except Exception:
            continue
        if not (math.isfinite(pv_f) and math.isfinite(lo_f) and math.isfinite(hi_f)):
            continue
        if pv_f < 0 or lo_f < 0 or hi_f < 0 or hi_f < lo_f:
            continue
        out[idx_i] = {"pred_views": pv_f, "low80": lo_f, "high80": hi_f}
    return out


def calc_metrics(actual: np.ndarray, pred: np.ndarray, low: np.ndarray | None = None, high: np.ndarray | None = None) -> dict:
    la = np.log1p(np.maximum(actual, 0.0))
    lp = np.log1p(np.maximum(pred, 0.0))
    ape = np.abs(actual - pred) / np.maximum(actual, 1.0)
    out = {
        "n": int(len(actual)),
        "log_mae": round(float(np.mean(np.abs(la - lp))), 4),
        "mdape_pct": round(float(np.median(ape) * 100.0), 2),
        "within_2x_pct": round(float(np.mean((pred >= actual * 0.5) & (pred <= actual * 2.0)) * 100.0), 2),
        "coverage_80_pct": None,
        "median_hl_width": None,
    }
    if low is not None and high is not None:
        out["coverage_80_pct"] = round(float(np.mean((actual >= low) & (actual <= high)) * 100.0), 2)
        out["median_hl_width"] = round(float(np.median((high + 1.0) / np.maximum(low + 1.0, 1.0))), 2)
    return out


def creator_bootstrap_diff(creator_ids: pd.Series, m_arr: np.ndarray, o_arr: np.ndarray, lower_is_better: bool = True) -> dict:
    work = pd.DataFrame({"creator_id": creator_ids.astype(str), "n": 1.0, "d": m_arr - o_arr})
    grp = work.groupby("creator_id", sort=True).sum()
    n_c = len(grp)
    counts = grp["n"].to_numpy(float)
    diffs = grp["d"].to_numpy(float)
    rng = np.random.default_rng(SEED)
    draws = rng.integers(0, n_c, size=(N_BOOT, n_c))
    boot = diffs[draws].sum(axis=1) / counts[draws].sum(axis=1)
    obs = float((m_arr - o_arr).mean())
    lo, hi = np.percentile(boot, [2.5, 97.5])
    better = float(np.mean(boot < 0.0) * 100.0) if lower_is_better else float(np.mean(boot > 0.0) * 100.0)
    return {
        "n_creators_clustered": int(n_c),
        "n_boot": int(N_BOOT),
        "seed": int(SEED),
        "obs_diff_model_minus_other": round(obs, 4),
        "ci95_low": round(float(lo), 4),
        "ci95_high": round(float(hi), 4),
        "boot_model_better_pct": round(better, 2),
        "excludes_zero": bool(hi < 0.0 or lo > 0.0),
    }


def winkler_score(y: np.ndarray, lo: np.ndarray, hi: np.ndarray, alpha: float = 0.20) -> np.ndarray:
    return (hi - lo) + (2.0 / alpha) * (np.maximum(lo - y, 0.0) + np.maximum(y - hi, 0.0))


def main() -> None:
    os.chdir(ROOT)
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    feat_df = prep_df(pd.read_csv(FEATURES_PATH))
    te = feat_df[feat_df["split"] == "test"].copy().reset_index(drop=True)

    te_sha = hashlib.sha256("\n".join(sorted(te["post_id"].astype(str).tolist())).encode("utf-8")).hexdigest()
    assert te_sha == EXPECTED_HOLDOUT_SHA256 == lock["sha256_locks"]["blind_holdout_post_ids_sha256"]

    api_key, model = load_env_config()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY missing in D:\\sir-v4\\.env (key not printed).")

    # Freeze prompt + stratified 1,000-post list BEFORE making any API call
    ordered = stratified_sample(te, SAMPLE_N, SEED)
    PROMPT_PATH.write_text(PROMPT_TEMPLATE, encoding="utf-8")
    ordered[["post_id", "niche", "batch_idx", "idx_in_batch"]].to_csv(POSTS_PATH, index=False, encoding="utf-8")
    prompt_sha = sha256_file(PROMPT_PATH)
    posts_sha = sha256_file(POSTS_PATH)
    verify_no_leakage(PROMPT_TEMPLATE)

    run_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    batches = [grp.reset_index(drop=True) for _, grp in ordered.groupby("batch_idx", sort=True)]
    print(
        f"LOCKED INPUTS: prompt_sha={prompt_sha[:16]}... | posts_sha={posts_sha[:16]}... | "
        f"n={len(ordered)} ({len(batches)} batches of {BATCH_SIZE}) | model={model} | run_date={run_date}",
        flush=True,
    )
    print("Stratified sample niche counts:", ordered["niche"].value_counts().sort_index().to_dict(), flush=True)

    if RAW_JSONL_PATH.exists():
        RAW_JSONL_PATH.unlink()

    gemini_preds: dict[str, dict] = {}
    post_errors: dict[str, str] = {}
    failed_batches = 0
    failure_reasons: dict[str, int] = {}

    with RAW_JSONL_PATH.open("w", encoding="utf-8") as raw_f:
        for b_idx, b_df in enumerate(batches):
            items = [{"idx": int(row["idx_in_batch"]), "features": build_feature_payload(row)} for _, row in b_df.iterrows()]
            items_json = json.dumps(items, ensure_ascii=False)
            verify_no_leakage(items_json)
            full_prompt = PROMPT_TEMPLATE.replace("__ITEMS_JSON__", items_json)

            t0 = time.perf_counter()
            http_status, raw_text, err_msg = call_gemini_raw(api_key, model, full_prompt)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

            parsed_map = parse_batch_reply(raw_text, len(b_df))
            if err_msg or len(parsed_map) < len(b_df):
                if err_msg:
                    failed_batches += 1
                    rk = err_msg.split(":", 1)[0] if ":" in err_msg else err_msg[:40]
                    failure_reasons[rk] = failure_reasons.get(rk, 0) + 1
                else:
                    failure_reasons["partial_or_invalid_json"] = failure_reasons.get("partial_or_invalid_json", 0) + 1

            raw_f.write(
                json.dumps(
                    {
                        "batch_idx": int(b_idx),
                        "post_ids": b_df["post_id"].tolist(),
                        "http_status": http_status,
                        "elapsed_ms": elapsed_ms,
                        "error": err_msg,
                        "parsed_count": len(parsed_map),
                        "expected_count": len(b_df),
                        "raw_reply": raw_text,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            raw_f.flush()

            for _, row in b_df.iterrows():
                pid = str(row["post_id"])
                i_b = int(row["idx_in_batch"])
                if i_b in parsed_map:
                    gemini_preds[pid] = parsed_map[i_b]
                else:
                    post_errors[pid] = err_msg or ("parse_error_empty" if not raw_text else "missing_or_invalid_item")

            print(
                f"  batch {b_idx + 1:>2}/{len(batches)}: http={http_status} parsed={len(parsed_map)}/{len(b_df)} "
                f"({elapsed_ms:.0f} ms){(' ERR=' + err_msg[:60]) if err_msg else ''}",
                flush=True,
            )
            if b_idx < len(batches) - 1:
                time.sleep(SLEEP_BETWEEN_BATCHES_S)

    blind_df = pd.read_csv(BLIND_PREDS_PATH)
    merged = ordered[["post_id", "batch_idx", "idx_in_batch"]].merge(blind_df, on="post_id", how="left")
    merged["gemini_pred_views"] = merged["post_id"].map(lambda p: gemini_preds[p]["pred_views"] if p in gemini_preds else np.nan)
    merged["gemini_low80"] = merged["post_id"].map(lambda p: gemini_preds[p]["low80"] if p in gemini_preds else np.nan)
    merged["gemini_high80"] = merged["post_id"].map(lambda p: gemini_preds[p]["high80"] if p in gemini_preds else np.nan)
    merged["gemini_ok"] = merged["post_id"].map(lambda p: p in gemini_preds)
    merged["gemini_error"] = merged["post_id"].map(lambda p: post_errors.get(p, ""))
    merged.to_csv(PREDS_CSV_PATH, index=False, encoding="utf-8")

    ok = merged[merged["gemini_ok"]].copy()
    metrics_matched = {}
    boot_vs_gemini = {}
    if len(ok) > 0:
        act = ok["actual_views"].to_numpy(float)
        mp, ml, mh = ok["pred_views_q50"].to_numpy(float), ok["pred_views_low80"].to_numpy(float), ok["pred_views_high80"].to_numpy(float)
        gp, gl, gh = ok["gemini_pred_views"].to_numpy(float), ok["gemini_low80"].to_numpy(float), ok["gemini_high80"].to_numpy(float)
        bm = ok["baseline_recent_mean"].to_numpy(float)
        bmd = ok["baseline_recent_med"].to_numpy(float)

        metrics_matched = {
            "model": calc_metrics(act, mp, ml, mh),
            "recent_average": calc_metrics(act, bm),
            "recent_median": calc_metrics(act, bmd),
            "gemini": calc_metrics(act, gp, gl, gh),
        }

        ly = np.log1p(np.maximum(act, 0.0))
        ae_m = np.abs(ly - np.log1p(np.maximum(mp, 0.0)))
        ae_g = np.abs(ly - np.log1p(np.maximum(gp, 0.0)))
        w2_m = ((mp >= act * 0.5) & (mp <= act * 2.0)).astype(float) * 100.0
        w2_g = ((gp >= act * 0.5) & (gp <= act * 2.0)).astype(float) * 100.0
        is_log_m = winkler_score(ly, np.log1p(np.maximum(ml, 0.0)), np.log1p(np.maximum(mh, 0.0)))
        is_log_g = winkler_score(ly, np.log1p(np.maximum(gl, 0.0)), np.log1p(np.maximum(gh, 0.0)))

        boot_vs_gemini = {
            "log_mae": creator_bootstrap_diff(ok["creator_id"], ae_m, ae_g, lower_is_better=True),
            "within_2x_pp": creator_bootstrap_diff(ok["creator_id"], w2_m, w2_g, lower_is_better=False),
            "interval_score_80_log1p": creator_bootstrap_diff(ok["creator_id"], is_log_m, is_log_g, lower_is_better=True),
        }

    results = {
        "model_name": model,
        "run_date_utc": run_date,
        "seed": SEED,
        "batch_size": BATCH_SIZE,
        "prompt_sha256": prompt_sha,
        "posts_sha256": posts_sha,
        "blind_holdout_sha256_verified": te_sha,
        "sample_n_attempted": int(len(merged)),
        "valid_posts": int(len(ok)),
        "failed_posts": int(len(merged) - len(ok)),
        "failed_batches": int(failed_batches),
        "failure_reasons": failure_reasons,
        "stratified_niche_counts": ordered["niche"].value_counts().sort_index().to_dict(),
        "metrics_matched_posts": metrics_matched,
        "bootstrap_model_minus_gemini": boot_vs_gemini,
        "batch_note": "Gemini saw 20 posts per API call (niche-mixed shuffled batches, seed 42).",
    }
    RESULTS_JSON_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("\n=== GEMINI MATCHED BLIND HOLDOUT SUMMARY ===")
    print(f"Model: {model} | Run: {run_date} | Attempted: {len(merged)} | Valid: {len(ok)} | Failed: {len(merged) - len(ok)}")
    for label, key in [
        ("LightGBM + CQR (v4)", "model"),
        ("Recent Average (10)", "recent_average"),
        ("Recent Median (10)", "recent_median"),
        (f"Gemini ({model})", "gemini"),
    ]:
        m = metrics_matched.get(key)
        if not m:
            continue
        cov_s = f"{m['coverage_80_pct']:.2f}% (H/L {m['median_hl_width']}x)" if m["coverage_80_pct"] is not None else "N/A (point)"
        print(f"  {label:<28} | n={m['n']:>4} | Log-MAE={m['log_mae']:.4f} | MdAPE={m['mdape_pct']:.2f}% | Within2x={m['within_2x_pct']:.2f}% | Cov={cov_s}")
    if boot_vs_gemini:
        print("  Bootstrap Model - Gemini Log-MAE:", boot_vs_gemini["log_mae"])
        print("  Bootstrap Model - Gemini Within2x:", boot_vs_gemini["within_2x_pp"])
        print("  Bootstrap Model - Gemini IS_log1p:", boot_vs_gemini["interval_score_80_log1p"])


if __name__ == "__main__":
    main()
