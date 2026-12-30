import os
import re
import sys
import json
import urllib.request
import urllib.error
import pandas as pd

sys.path.append(os.path.abspath("."))
from backend.optimizer import optimize_campaign

ENGINE_CSV = "data/decision_engine_creators.csv"
TEST_PRED_CSV = "data/test_predictions_intel.csv"
PROMPT_TXT = "data/llm_baseline_prompt.txt"
RESP_JSON = "data/llm_baseline_response.json"
OUT_JSON = "data/validation_llm_baseline.json"
BUDGET_INR = 1_000_000
MAX_SHARE = 0.40


def load_env_key(key_name: str) -> str:
    val = os.environ.get(key_name, "").strip()
    if val:
        return val
    if os.path.exists(".env"):
        with open(".env", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith(key_name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def build_prompt(bt_pool: pd.DataFrame) -> str:
    lines = [
        "You are an influencer marketing strategist. Allocate a Rs 1,000,000 budget across YouTube creators to maximize real views over the next 2 months.",
        "STRICT RULES:",
        "1. Total spend MUST be <= Rs 1,000,000.",
        "2. Max 2 posts per creator.",
        "3. Diversification cap: No single creator can receive > Rs 400,000 (40% of budget). Do NOT pick creators priced > Rs 400,000.",
        "4. Return ONLY valid JSON in this exact format (no markdown, no extra text):",
        '{"model_name": "gemini/chatgpt/claude", "picks": [{"creator_id": "C09", "posts": 2}], "reasoning": "1 sentence"}',
        "",
        "ELIGIBLE CREATORS (Pre-cutoff historical data only):",
        "creator_id | niche | tier | subscribers | pre_cutoff_med_views | like_rate | price_per_post_inr",
    ]
    sub = bt_pool[bt_pool["simulated_price_inr"] <= int(BUDGET_INR * MAX_SHARE)].sort_values("subscriber_count_snapshot", ascending=False)
    for _, r in sub.iterrows():
        lines.append(
            f"{r['creator_id']} | {r['primary_niche']} | {r['subscriber_tier']} | "
            f"{int(r['subscriber_count_snapshot'])} | {int(round(r['pre_cutoff_median_views']))} | "
            f"{r['median_like_rate']:.4f} | {int(r['simulated_price_inr'])}"
        )
    return "\n".join(lines)


def call_gemini_rest(prompt: str, api_key: str) -> dict | None:
    for model in ["gemini-2.5-flash", "gemini-2.0-flash"]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            m = re.search(r"\{.*\}", text, re.S)
            parsed = json.loads(m.group(0) if m else text)
            parsed["model_name"] = f"Live {model}"
            return parsed
        except Exception as e:
            print(f"[Info] {model} call skipped: {e}")
    return None


def eval_picks(picks: list[dict], pool_map: dict, actual_map: dict) -> dict:
    cap_inr = int(BUDGET_INR * MAX_SHARE)
    raw_spent, valid_spent = 0, 0
    raw_views, valid_views = 0.0, 0.0
    violations = []
    clean_picks = []

    for p in picks:
        cid = str(p.get("creator_id", "")).upper().strip()
        posts = int(p.get("posts", 1))
        if cid not in pool_map:
            violations.append(f"Hallucinated/ineligible ID: {cid}")
            continue
        price = int(pool_map[cid]["simulated_price_inr"])
        cost = price * posts
        raw_spent += cost
        raw_views += posts * actual_map.get(cid, 0.0)

        if posts < 1 or posts > 2:
            violations.append(f"{cid}: posts={posts} violates max-2 rule")
            posts = max(1, min(posts, 2))
        if price * posts > cap_inr:
            violations.append(f"{cid}: Rs {price * posts:,} violates 40% cap (Rs {cap_inr:,})")
            posts = min(posts, cap_inr // price)
        if posts <= 0:
            continue
        while posts > 0 and valid_spent + price * posts > BUDGET_INR:
            violations.append(f"{cid}: exceeded Rs 10L budget (trimmed)")
            posts -= 1
        if posts > 0:
            valid_spent += price * posts
            valid_views += posts * actual_map.get(cid, 0.0)
            clean_picks.append({"creator_id": cid, "posts": posts, "cost_inr": price * posts})

    if raw_spent > BUDGET_INR:
        violations.append(f"Total raw spend Rs {raw_spent:,} > Rs {BUDGET_INR:,}")

    return {
        "raw_spent_inr": raw_spent,
        "valid_spent_inr": valid_spent,
        "valid_creators": len(clean_picks),
        "valid_posts": sum(x["posts"] for x in clean_picks),
        "actual_unseen_views": int(round(valid_views)),
        "violations": list(dict.fromkeys(violations)),
        "clean_picks": clean_picks,
    }


def main():
    engine_df = pd.read_csv(ENGINE_CSV)
    test_preds = pd.read_csv(TEST_PRED_CSV)
    actual_map = test_preds.groupby("creator_id")["actual_views"].median().to_dict()
    bt_pool = engine_df[engine_df["creator_id"].isin(actual_map.keys())].copy().reset_index(drop=True)
    pool_map = {r["creator_id"]: r for _, r in bt_pool.iterrows()}

    prompt = build_prompt(bt_pool)
    with open(PROMPT_TXT, "w", encoding="utf-8") as f:
        f.write(prompt)

    # 1. Load existing real LLM JSON OR call live Gemini API if key exists
    llm_resp = None
    if os.path.exists(RESP_JSON):
        with open(RESP_JSON, "r", encoding="utf-8") as f:
            llm_resp = json.load(f)
    else:
        api_key = load_env_key("GEMINI_API_KEY")
        if api_key:
            print("Calling live Gemini API with pre-cutoff table...")
            llm_resp = call_gemini_rest(prompt, api_key)
            if llm_resp:
                with open(RESP_JSON, "w", encoding="utf-8") as f:
                    json.dump(llm_resp, f, indent=2)

    if not llm_resp:
        print("=" * 72)
        print("REAL LLM RESPONSE NEEDED (Zero Fake Data Policy)")
        print(f"Prompt saved to: {PROMPT_TXT}")
        print("Option A (Auto): Add GEMINI_API_KEY=your_key to .env and re-run this script.")
        print(f"Option B (5 sec): Open {PROMPT_TXT}, paste into ChatGPT/Claude/Gemini,")
        print(f"                  save its JSON reply into {RESP_JSON}, and re-run!")
        print("=" * 72)
        return

    # 2. Fair 3-Way Evaluation on Unseen Future Posts (>= 2026-10-25)
    llm_eval = eval_picks(llm_resp.get("picks", []), pool_map, actual_map)

    milp_plan = optimize_campaign(bt_pool, budget_inr=BUDGET_INR, target_niche="all", risk_aversion=0.35, max_budget_share=MAX_SHARE)
    milp_views = int(round(sum(p["posts"] * actual_map.get(p["creator_id"], 0.0) for p in milp_plan["picks"])))

    # Fair Most-Followed baseline (same 40% cap)
    cap_inr = int(BUDGET_INR * MAX_SHARE)
    rem, mf_views, mf_cnt = BUDGET_INR, 0.0, 0
    for _, r in bt_pool.sort_values("subscriber_count_snapshot", ascending=False).iterrows():
        pr = int(r["simulated_price_inr"])
        if pr > cap_inr or pr > rem:
            continue
        slots = min(2, cap_inr // pr, rem // pr)
        if slots > 0:
            rem -= slots * pr
            mf_views += slots * actual_map.get(r["creator_id"], 0.0)
            mf_cnt += 1
    mf_views = int(round(mf_views))

    vs_llm_mult = round(milp_views / max(llm_eval["actual_unseen_views"], 1), 2)
    vs_mf_mult = round(milp_views / max(mf_views, 1), 2)

    summary = {
        "llm_model_name": llm_resp.get("model_name", "Raw LLM Prompt"),
        "budget_inr": BUDGET_INR,
        "max_creator_cap_pct": int(MAX_SHARE * 100),
        "most_followed": {"actual_unseen_views": mf_views, "creators": mf_cnt, "spent_inr": BUDGET_INR - rem},
        "raw_llm": llm_eval,
        "our_3agent_milp": {
            "actual_unseen_views": milp_views,
            "creators": milp_plan["creators_backed"],
            "spent_inr": milp_plan["spent_inr"],
        },
        "milp_multiplier_vs_raw_llm": vs_llm_mult,
        "milp_multiplier_vs_most_followed": vs_mf_mult,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("STEP 7A AUDIT — 3-WAY BENCHMARK (Unseen Future Views >= 2026-10-25)")
    print("=" * 72)
    print(f"1. Most-Followed Baseline  : {mf_views:>10,} views ({mf_cnt} creators, Rs {BUDGET_INR - rem:,})")
    print(f"2. Raw LLM ({summary['llm_model_name']:14s}): {llm_eval['actual_unseen_views']:>10,} views ({llm_eval['valid_creators']} creators, Rs {llm_eval['valid_spent_inr']:,})")
    print(f"3. Our 3-Agent ML + MILP   : {milp_views:>10,} views ({milp_plan['creators_backed']} creators, Rs {milp_plan['spent_inr']:,})")
    print("-" * 72)
    print(f"Our Engine vs Most-Followed: {vs_mf_mult:.2f}x MORE real unseen views")
    print(f"Our Engine vs Raw LLM      : {vs_llm_mult:.2f}x MORE real unseen views")
    print(f"Raw LLM Rule Violations    : {llm_eval['violations'] if llm_eval['violations'] else 'None (valid JSON & budget)'}")
    print("=" * 72)


if __name__ == "__main__":
    main()