"""
Holdout Post-Level LLM Forecasting Baseline (Gemini vs Model vs Recent Avg/Med).

Rules enforced:
- Uses ONLY the 36 pre-post features in FEATURE_COLS (same facts the LightGBM model gets).
- Never sends actual_views, actual_likes, actual_comments, target_*, creator_id, or post_id.
- Fixes and saves prompt (eval/llm_post_baseline_prompt.txt) and post list
  (eval/llm_post_baseline_posts.csv) BEFORE making any API call.
- Runs once; never replaces failed calls with fallback guesses.
- Saves every raw reply, model name, and run date to eval/llm_post_baseline_raw.jsonl
  and eval/llm_post_baseline_results.json.
- Evaluates Model, Recent Average, Recent Median, and Gemini on the EXACT same posts.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from ml.train_influencer_intel import FEATURE_COLS, prep_df  # noqa: E402

FEATURES_PATH = ROOT / "data" / "features_model_ready.csv"
TEST_PREDS_PATH = ROOT / "data" / "test_predictions_intel.csv"
EVAL_DIR = ROOT / "eval"

PROMPT_PATH = EVAL_DIR / "llm_post_baseline_prompt.txt"
POSTS_PATH = EVAL_DIR / "llm_post_baseline_posts.csv"
RAW_JSONL_PATH = EVAL_DIR / "llm_post_baseline_raw.jsonl"
PREDS_CSV_PATH = EVAL_DIR / "llm_post_baseline_predictions.csv"
RESULTS_JSON_PATH = EVAL_DIR / "llm_post_baseline_results.json"

DEFAULT_MODEL = "gemini-3.5-flash-lite"
SEED = 42
BATCH_SIZE = 20
SLEEP_BETWEEN_BATCHES_S = 4.2
MAX_RETRIES_TRANSIENT = 2
TIMEOUT_S = 60

FORBIDDEN_SUBSTRINGS = (
    "actual_views",
    "actual_likes",
    "actual_comments",
    "target_log_views",
    "target_resid_over_anchor",
    "pred_views_q50",
    "pred_views_low80",
    "pred_views_high80",
    "in_80_range",
    "abs_log_err",
    "baseline_recent_mean",
    "baseline_recent_med",
    "creator_id",
    "post_id",
)

PROMPT_TEMPLATE = """You are forecasting YouTube video view counts using ONLY pre-publish historical statistics.
Predict each numbered item independently from its own JSON feature object.
Do NOT assume items belong to the same creator. Do NOT output prose or explanations.

Feature definitions (exact model inputs; all history features are computed strictly from posts published BEFORE this post):
- niche: creator category (skincare_beauty, fitness_wellness, college_lifestyle, tech_gadgets)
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
    """Read GEMINI_API_KEY and GEMINI_MODEL from os.environ or .env without printing values."""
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


def build_feature_payload(row: pd.Series) -> dict:
    """Build exact 36-feature dict (+ 1-to-1 expm1 inverses for the 3 log1p features)."""
    assert len(FEATURE_COLS) == 36
    payload: dict = {}
    for col in FEATURE_COLS:
        val = row[col]
        if col in ("niche", "content_format"):
            payload[col] = str(val)
        elif pd.isna(val):
            payload[col] = None
        elif isinstance(val, (int, np.integer)):
            payload[col] = int(val)
        else:
            fv = float(val)
            if abs(fv - round(fv)) < 1e-9 and col in {
                "is_short", "is_sponsored_signal", "title_len", "has_question",
                "has_number", "tag_count", "desc_len", "has_links",
                "publish_hour", "publish_dayofweek", "prior_post_count",
                "same_type_prior_count", "format_prior_count", "posts_last_30d",
                "sponsored_last_30d", "sponsored_last_90d",
            }:
                payload[col] = int(round(fv))
            else:
                payload[col] = round(fv, 4)
    # 1-to-1 deterministic inverses of the 3 log1p model features (zero extra information)
    payload["approx_duration_sec"] = int(round(math.expm1(max(0.0, float(row["log_duration"])))))
    payload["approx_same_type_anchor_views"] = int(round(math.expm1(max(0.0, float(row["same_type_anchor_log"])))))
    payload["approx_overall_ewma_views"] = int(round(math.expm1(max(0.0, float(row["overall_ewma_log"])))))
    return payload


def verify_no_leakage(text: str) -> None:
    low = text.lower()
    for bad in FORBIDDEN_SUBSTRINGS:
        if bad in low:
            raise RuntimeError(f"LEAKAGE CHECK FAILED: forbidden token '{bad}' found in prompt payload!")


def call_gemini_raw(api_key: str, model: str, prompt: str) -> tuple[int | None, str | None, str | None]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")

    last_status: int | None = None
    last_err: str | None = None
    for attempt in range(MAX_RETRIES_TRANSIENT + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                status = resp.getcode()
                raw_body = resp.read().decode("utf-8", errors="replace")
                parsed_env = json.loads(raw_body)
                cands = parsed_env.get("candidates") or []
                if not cands:
                    return status, None, f"No candidates in response: {raw_body[:400]}"
                parts = cands[0].get("content", {}).get("parts") or []
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                return status, text, None
        except urllib.error.HTTPError as e:
            last_status = e.code
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            last_err = f"HTTP {e.code}: {err_body}"
            if e.code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES_TRANSIENT:
                wait_s = 10 * (attempt + 1)
                time.sleep(wait_s)
                continue
            return last_status, None, last_err
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:300]}"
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
        idx = it.get("idx")
        pv = it.get("pred_views")
        lo = it.get("low80")
        hi = it.get("high80")
        if not isinstance(idx, (int, float)) or isinstance(idx, bool):
            continue
        idx_i = int(idx)
        if not (1 <= idx_i <= expected_count):
            continue
        try:
            pv_f = float(pv)
            lo_f = float(lo)
            hi_f = float(hi)
        except Exception:
            continue
        if not (math.isfinite(pv_f) and math.isfinite(lo_f) and math.isfinite(hi_f)):
            continue
        if pv_f < 0 or lo_f < 0 or hi_f < 0 or hi_f < lo_f:
            continue
        out[idx_i] = {
            "pred_views": pv_f,
            "low80": lo_f,
            "high80": hi_f,
        }
    return out


def calc_metrics(actual: np.ndarray, pred: np.ndarray, low: np.ndarray | None = None, high: np.ndarray | None = None) -> dict:
    la = np.log1p(np.maximum(actual, 0.0))
    lp = np.log1p(np.maximum(pred, 0.0))
    ape = np.abs(actual - pred) / np.maximum(actual, 1.0)
    res = {
        "n": int(len(actual)),
        "log_mae": round(float(np.mean(np.abs(la - lp))), 4),
        "mdape_pct": round(float(np.median(ape) * 100.0), 2),
        "within_2x_pct": round(float(np.mean((pred >= actual * 0.5) & (pred <= actual * 2.0)) * 100.0), 1),
    }
    if low is not None and high is not None:
        cov = float(np.mean((actual >= low) & (actual <= high)) * 100.0)
        hl_ratio = float(np.median((high + 1.0) / np.maximum(low + 1.0, 1.0)))
        res["coverage_80_pct"] = round(cov, 2)
        res["median_hl_width"] = round(hl_ratio, 2)
    else:
        res["coverage_80_pct"] = None
        res["median_hl_width"] = None
    return res


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_frozen_inputs(sample_n: int | None) -> pd.DataFrame:
    feat_df = prep_df(pd.read_csv(FEATURES_PATH))
    te = feat_df[feat_df["split"] == "test"].copy().reset_index(drop=True)
    # Deterministic shuffle with seed 42 before batching (no actuals saved in post list)
    indices = list(range(len(te)))
    rng = random.Random(SEED)
    rng.shuffle(indices)
    if sample_n is not None and sample_n < len(indices):
        indices = indices[:sample_n]
    ordered = te.iloc[indices].reset_index(drop=True)
    ordered["batch_idx"] = [i // BATCH_SIZE for i in range(len(ordered))]
    ordered["idx_in_batch"] = [(i % BATCH_SIZE) + 1 for i in range(len(ordered))]

    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    # Save exact frozen prompt template BEFORE running
    PROMPT_PATH.write_text(PROMPT_TEMPLATE, encoding="utf-8")
    # Save exact frozen post list (NO actual views/targets in this input file!)
    ordered[["post_id", "batch_idx", "idx_in_batch"]].to_csv(POSTS_PATH, index=False)
    return ordered


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=None, help="Optional random subset size (seed 42) if quota blocks full holdout.")
    args = parser.parse_args()

    api_key, model = load_env_config()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY missing in environment/.env (key not printed).")

    ordered = prepare_frozen_inputs(args.sample)
    prompt_sha = sha256_file(PROMPT_PATH)
    posts_sha = sha256_file(POSTS_PATH)
    run_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Quick leakage check on template before calling API
    verify_no_leakage(PROMPT_TEMPLATE)

    batches = [grp.reset_index(drop=True) for _, grp in ordered.groupby("batch_idx", sort=True)]
    print(f"Prepared frozen prompt ({prompt_sha[:12]}) and {len(ordered)} posts across {len(batches)} batches (model={model}, batch_size={BATCH_SIZE}, run_date={run_date}).")

    # Clear prior raw log for this single run
    if RAW_JSONL_PATH.exists():
        RAW_JSONL_PATH.unlink()

    gemini_preds: dict[str, dict] = {}
    post_errors: dict[str, str] = {}
    failed_batches = 0
    failure_reasons: dict[str, int] = {}

    with RAW_JSONL_PATH.open("w", encoding="utf-8") as raw_f:
        for b_idx, b_df in enumerate(batches):
            items = []
            for _, row in b_df.iterrows():
                facts = build_feature_payload(row)
                items.append({"idx": int(row["idx_in_batch"]), "features": facts})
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
                    reason_key = err_msg.split(":", 1)[0] if ":" in err_msg else err_msg[:40]
                    failure_reasons[reason_key] = failure_reasons.get(reason_key, 0) + 1
                else:
                    reason_key = "partial_or_invalid_json"
                    failure_reasons[reason_key] = failure_reasons.get(reason_key, 0) + 1

            record = {
                "batch_idx": int(b_idx),
                "post_ids": b_df["post_id"].tolist(),
                "http_status": http_status,
                "elapsed_ms": elapsed_ms,
                "error": err_msg,
                "parsed_count": len(parsed_map),
                "expected_count": len(b_df),
                "raw_reply": raw_text,
            }
            raw_f.write(json.dumps(record, ensure_ascii=False) + "\n")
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

    # Merge predictions with model test predictions strictly AFTER all API calls finish
    model_df = pd.read_csv(TEST_PREDS_PATH)
    merged = ordered[["post_id", "batch_idx", "idx_in_batch"]].merge(model_df, on="post_id", how="left")
    merged["gemini_pred_views"] = merged["post_id"].map(lambda p: gemini_preds[p]["pred_views"] if p in gemini_preds else np.nan)
    merged["gemini_low80"] = merged["post_id"].map(lambda p: gemini_preds[p]["low80"] if p in gemini_preds else np.nan)
    merged["gemini_high80"] = merged["post_id"].map(lambda p: gemini_preds[p]["high80"] if p in gemini_preds else np.nan)
    merged["gemini_ok"] = merged["post_id"].map(lambda p: p in gemini_preds)
    merged["gemini_error"] = merged["post_id"].map(lambda p: post_errors.get(p, ""))
    merged.to_csv(PREDS_CSV_PATH, index=False)

    ok_df = merged[merged["gemini_ok"]].copy()
    n_ok = int(len(ok_df))
    n_fail = int(len(merged) - n_ok)

    results = {
        "model_name": model,
        "run_date_utc": run_date,
        "seed": SEED,
        "batch_size": BATCH_SIZE,
        "prompt_sha256": prompt_sha,
        "posts_sha256": posts_sha,
        "total_holdout_posts": int(len(model_df)),
        "attempted_posts": int(len(merged)),
        "valid_posts": n_ok,
        "failed_posts": n_fail,
        "failed_batches": int(failed_batches),
        "failure_reasons": failure_reasons,
        "leakage_check_passed": True,
        "features_sent_count": len(FEATURE_COLS),
        "features_sent": list(FEATURE_COLS) + ["approx_duration_sec (expm1)", "approx_same_type_anchor_views (expm1)", "approx_overall_ewma_views (expm1)"],
        "metrics_same_posts": {},
        "reference_all_1084_holdout": {
            "model": calc_metrics(
                model_df["actual_views"].to_numpy(float),
                model_df["pred_views_q50"].to_numpy(float),
                model_df["pred_views_low80"].to_numpy(float),
                model_df["pred_views_high80"].to_numpy(float),
            ),
            "recent_average": calc_metrics(
                model_df["actual_views"].to_numpy(float),
                model_df["baseline_recent_mean"].to_numpy(float),
            ),
            "recent_median": calc_metrics(
                model_df["actual_views"].to_numpy(float),
                model_df["baseline_recent_med"].to_numpy(float),
            ),
        },
    }

    if n_ok > 0:
        act = ok_df["actual_views"].to_numpy(float)
        results["metrics_same_posts"] = {
            "model": calc_metrics(
                act,
                ok_df["pred_views_q50"].to_numpy(float),
                ok_df["pred_views_low80"].to_numpy(float),
                ok_df["pred_views_high80"].to_numpy(float),
            ),
            "recent_average": calc_metrics(act, ok_df["baseline_recent_mean"].to_numpy(float)),
            "recent_median": calc_metrics(act, ok_df["baseline_recent_med"].to_numpy(float)),
            "gemini": calc_metrics(
                act,
                ok_df["gemini_pred_views"].to_numpy(float),
                ok_df["gemini_low80"].to_numpy(float),
                ok_df["gemini_high80"].to_numpy(float),
            ),
        }

    RESULTS_JSON_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("\n=== SUMMARY (EXACT SAME POSTS) ===")
    print(f"Model: {model} | Run Date: {run_date} | Attempted: {len(merged)} | Valid: {n_ok} | Failed: {n_fail}")
    if failure_reasons:
        print("Failure reasons:", json.dumps(failure_reasons))
    for label, key in [
        ("LightGBM + CQR Model", "model"),
        ("Recent Average (10)", "recent_average"),
        ("Recent Median (10)", "recent_median"),
        (f"Gemini ({model})", "gemini"),
    ]:
        m = results["metrics_same_posts"].get(key)
        if not m:
            print(f"  {label:<28} | NOT AVAILABLE")
            continue
        cov_s = f"{m['coverage_80_pct']:.2f}% (H/L {m['median_hl_width']}x)" if m["coverage_80_pct"] is not None else "N/A (point)"
        print(
            f"  {label:<28} | n={m['n']:>4} | Log-MAE={m['log_mae']:.4f} | MdAPE={m['mdape_pct']:.2f}% | "
            f"Within2x={m['within_2x_pct']:.1f}% | Cov={cov_s}"
        )


if __name__ == "__main__":
    main()
