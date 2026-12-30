"""
Part 4 Verification Suite (D:\\sir-v4).

Runs against the real FastAPI backend via uvicorn + requests (since httpx/httpx2
are not installed in this venv for Starlette TestClient):
  - Rule-fallback mode (DISABLE_GEMINI=1)
  - Normal mode (live GEMINI_API_KEY / GEMINI_MODEL from .env — never printed)

Checks:
  (a) GET /health == {"status": "ok", "version": "v4", "creators": 402, "niches": 7}
  (b) All 5 Guided Demo steps end-to-end (dynamic "Why not <excluded_id>?", Future Reveal)
  (c) Hinglish queries + "only cooking creators" + "sirf cooking creators chahiye" + out-of-scope "only gaming creators"
  (d) Programmatic LLM Number Verifier positive & negative unit tests
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.numeric_verifier import collect_authoritative_numbers, verify_llm_text  # noqa: E402


def wait_health(base: str, timeout_s: float = 35.0) -> dict[str, Any]:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            r = requests.get(f"{base}/health", timeout=2)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError(f"Server at {base} did not start within {timeout_s}s")


def start_server(port: int, disable_gemini: bool) -> subprocess.Popen:
    env = os.environ.copy()
    if disable_gemini:
        env["DISABLE_GEMINI"] = "1"
        env["GEMINI_API_KEY"] = ""
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def run_mode(mode_name: str, port: int, disable_gemini: bool) -> dict[str, Any]:
    base = f"http://127.0.0.1:{port}"
    proc = start_server(port, disable_gemini=disable_gemini)
    results: dict[str, Any] = {"mode": mode_name, "checks": {}}
    try:
        # (a) Health
        health = wait_health(base)
        ok_health = health == {"status": "ok", "version": "v4", "creators": 402, "niches": 7}
        results["checks"]["health"] = {"pass": ok_health, "data": health}

        # Bootstrap check
        boot = requests.get(f"{base}/api/bootstrap", timeout=20).json()
        ok_boot = (
            boot.get("version") == "v4"
            and boot.get("total_creators") == 402
            and boot.get("niche_count") == 7
            and len(boot.get("creators", [])) == 402
            and len(boot.get("topics", [])) == 20
        )
        results["checks"]["bootstrap"] = {
            "pass": ok_boot,
            "total_creators": boot.get("total_creators"),
            "niche_count": boot.get("niche_count"),
            "topics": len(boot.get("topics", [])),
        }

        # (b) 5 Guided Demo steps
        goal = "10L skincare launch, balanced risk, no ad fatigue"
        s1 = requests.post(f"{base}/api/plan", json={"goal": goal, "use_goal_parser": True}, timeout=30).json()
        top_excl = (s1.get("top_unpicked_ids") or [None])[0]
        s1_nv = s1.get("numeric_verification") or {}
        ok_s1 = bool(
            s1.get("plan")
            and s1["plan"]["budget_inr"] == 1_000_000
            and top_excl
            and s1_nv.get("verified") is True
            and s1_nv.get("llm_invented_numbers") == 0
        )

        s2_msg = f"Why not {top_excl}?"
        s2 = requests.post(f"{base}/api/pushback", json={"message": s2_msg, "state": s1["state"]}, timeout=30).json()
        s2_nv = s2.get("numeric_verification") or {}
        ok_s2 = bool(
            s2.get("action") == "counterfactual"
            and s2.get("counterfactual", {}).get("creator_id") == top_excl
            and s2_nv.get("verified") is True
            and s2_nv.get("llm_invented_numbers") == 0
        )

        s3 = requests.post(f"{base}/api/pushback", json={"message": "budget 6 lakh kar do", "state": s1["state"]}, timeout=30).json()
        diff = s3.get("diff") or {}
        s3_nv = s3.get("numeric_verification") or {}
        ok_s3 = bool(
            s3.get("action") == "reoptimized"
            and s3.get("plan", {}).get("budget_inr") == 600_000
            and diff.get("budget_before") == 1_000_000
            and diff.get("budget_after") == 600_000
            and "low80_before" in diff
            and "avg_trust_after" in diff
            and s3_nv.get("verified") is True
            and s3_nv.get("llm_invented_numbers") == 0
        )

        # Step 4 (approval summary structure derived strictly from Step 3 plan + active overrides field)
        ok_s4 = bool(s3.get("plan_summary") and "active_overrides" in s3["plan_summary"] and "what_could_prove_wrong" in s3["plan_summary"])

        # Step 5 (Reveal Blind Holdout)
        s5 = requests.post(
            f"{base}/api/reveal-future",
            json={
                "picks": s3["plan"]["picks"],
                "budget_inr": s3["state"]["budget_inr"],
                "max_budget_share": s3["state"]["max_budget_share"],
            },
            timeout=20,
        ).json()
        ok_s5 = bool(
            "2026-10-29 to 2026-12-23" in str(s5.get("window", ""))
            and s5.get("total_creators") == len(s3["plan"]["picks"])
            and s5.get("v4_portfolio_benchmark")
            and s5.get("three_way_benchmark") is None
        )
        results["checks"]["guided_demo_5_steps"] = {
            "pass": all([ok_s1, ok_s2, ok_s3, ok_s4, ok_s5]),
            "step1_picks": len(s1.get("plan", {}).get("picks", [])),
            "step1_top_excluded": top_excl,
            "step1_nv": s1_nv,
            "step2_action": s2.get("action"),
            "step2_nv": s2_nv,
            "step3_budget": s3.get("plan", {}).get("budget_inr"),
            "step3_diff_keys": sorted(list(diff.keys())),
            "step3_nv": s3_nv,
            "step4_has_override_audit": ok_s4,
            "step5_window": s5.get("window"),
            "step5_actual_views": s5.get("total_actual_unseen_views"),
            "step5_vs_mf": s5.get("advantage_vs_most_followed"),
        }

        # (c) Hinglish + Currency word-boundary queries + cooking/gaming niche checks
        cases = [
            ("budget 6 lakh kar do", "set_budget", lambda p, r: p.get("budget_inr") == 600_000 and r.get("action") == "reoptimized"),
            (f"{top_excl} ko kyun nahi liya", "counterfactual", lambda p, r: p.get("creator_id") == top_excl and r.get("action") == "counterfactual"),
            ("risky creators hata do", "set_min_trust", lambda p, r: float(p.get("min_trust", 0)) >= 0.85 and r.get("action") == "reoptimized"),
            ("only cooking creators", "set_niche", lambda p, r: p.get("target_niche") == "cooking_food" and r.get("action") == "reoptimized" and r["plan"]["budget_inr"] == 1_000_000),
            ("sirf cooking creators chahiye", "set_niche", lambda p, r: p.get("target_niche") == "cooking_food" and r.get("action") == "reoptimized" and r["plan"]["budget_inr"] == 1_000_000),
            ("only gaming creators", "unsupported_niche", lambda p, r: p.get("unsupported_niche") == "gaming" and r.get("action") == "clarification"),
        ]
        q_results = []
        all_q_pass = True
        for msg, exp_action, extra_fn in cases:
            resp = requests.post(f"{base}/api/pushback", json={"message": msg, "state": s1["state"]}, timeout=30).json()
            pi = resp.get("parsed_intent") or {}
            pm = resp.get("parser_meta") or {}
            nv = resp.get("numeric_verification") or {}
            passed = (
                pi.get("action") == exp_action
                and bool(extra_fn(pi, resp))
                and nv.get("verified") is True
                and nv.get("llm_invented_numbers") == 0
            )
            if not passed:
                all_q_pass = False
            q_results.append({
                "message": msg,
                "expected_action": exp_action,
                "parsed_intent": pi,
                "source": pm.get("source"),
                "model": pm.get("model"),
                "fallback_used": pm.get("fallback_used"),
                "nv_verified": nv.get("verified"),
                "pass": passed,
            })
        results["checks"]["hinglish_and_niche_queries"] = {"pass": all_q_pass, "cases": q_results}

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    return results


def test_numeric_verifier() -> dict[str, Any]:
    plan = {
        "budget_inr": 1_000_000,
        "spent_inr": 980_000,
        "expected_views_q50": 1_250_000,
        "expected_views_low80": 600_000,
        "expected_views_high80": 2_400_000,
        "picks": [
            {
                "creator_id": "C287",
                "posts": 2,
                "total_cost_inr": 300_000,
                "pred_views_q50": 450_000,
                "pred_views_low80": 200_000,
                "pred_views_high80": 900_000,
                "trust_factor": 1.0,
            }
        ],
    }
    allowed = collect_authoritative_numbers(plan=plan, user_text="10L skincare launch")

    pos_text = "Booked 2 posts for ₹3,00,000 from your ₹10L budget; expected 450K views (total plan 1.25M views)."
    pos = verify_llm_text(pos_text, allowed)

    neg_text = "This plan guarantees 9,876,543 views (+47.3% lift and 7.8x ROI) for ₹2,50,000."
    fallback = "Deterministic fallback: explanation blocked because unverified numbers were detected."
    neg = verify_llm_text(neg_text, allowed, fallback_text=fallback)

    return {
        "pass": bool(pos["verified"] and pos["llm_invented_numbers"] == 0 and (not neg["verified"]) and neg["blocked"] and neg["llm_invented_numbers"] >= 3 and neg["text"] == fallback),
        "positive": pos,
        "negative": neg,
    }


def main() -> None:
    report: dict[str, Any] = {
        "note": "Uses live uvicorn + requests because httpx/httpx2 are not installed in D:\\spend-it-right\\venv.",
        "numeric_verifier_unit_test": test_numeric_verifier(),
        "rule_fallback_mode": run_mode("rule_fallback", 18011, disable_gemini=True),
        "normal_mode": run_mode("normal", 18012, disable_gemini=False),
    }

    out_path = ROOT / "eval" / "part4_verify_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

    all_ok = (
        report["numeric_verifier_unit_test"]["pass"]
        and all(c["pass"] for c in report["rule_fallback_mode"]["checks"].values())
        and all(c["pass"] for c in report["normal_mode"]["checks"].values())
    )
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
