"""Generate web-ui/public/cached_demo_v4.json from REAL v4 backend HTTP responses (zero invented numbers)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "web-ui" / "public" / "cached_demo_v4.json"
PORT = 18009
BASE = f"http://127.0.0.1:{PORT}"


def wait_health(timeout_s: float = 30.0) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            r = requests.get(f"{BASE}/health", timeout=2)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError("Backend did not become healthy in time")


def main() -> None:
    env = os.environ.copy()
    env["DISABLE_GEMINI"] = "1"  # deterministic rules capture without touching .env
    env["GEMINI_API_KEY"] = ""
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        health = wait_health()
        print("Health:", health)

        boot = requests.get(f"{BASE}/api/bootstrap", timeout=15).json()
        goal = "10L skincare launch, balanced risk, no ad fatigue"
        plan10 = requests.post(f"{BASE}/api/plan", json={"goal": goal, "use_goal_parser": True}, timeout=20).json()
        assert plan10.get("plan"), f"plan10 failed: {plan10}"
        top_excluded = (plan10.get("top_unpicked_ids") or [None])[0]
        assert top_excluded, "No top_unpicked_ids found in plan10"

        why_msg = f"Why not {top_excluded}?"
        why_resp = requests.post(f"{BASE}/api/pushback", json={"message": why_msg, "state": plan10["state"]}, timeout=20).json()
        assert why_resp.get("action") == "counterfactual", f"why_resp failed: {why_resp}"

        cut_msg = "budget 6 lakh kar do"
        plan6 = requests.post(f"{BASE}/api/pushback", json={"message": cut_msg, "state": plan10["state"]}, timeout=20).json()
        assert plan6.get("action") == "reoptimized", f"plan6 failed: {plan6}"

        reveal10 = requests.post(
            f"{BASE}/api/reveal-future",
            json={
                "picks": plan10["plan"]["picks"],
                "budget_inr": plan10["state"]["budget_inr"],
                "max_budget_share": plan10["state"]["max_budget_share"],
            },
            timeout=20,
        ).json()
        reveal6 = requests.post(
            f"{BASE}/api/reveal-future",
            json={
                "picks": plan6["plan"]["picks"],
                "budget_inr": plan6["state"]["budget_inr"],
                "max_budget_share": plan6["state"]["max_budget_share"],
            },
            timeout=20,
        ).json()

        payload = {
            "generated_from": "live_v4_backend_http",
            "health": health,
            "bootstrap": boot,
            "demo_goal": goal,
            "top_excluded_creator_id": top_excluded,
            "step1_plan_10L": plan10,
            "step2_why_not_message": why_msg,
            "step2_why_not": why_resp,
            "step3_cut_message": cut_msg,
            "step3_plan_6L": plan6,
            "step5_reveal_10L": reveal10,
            "step5_reveal_6L": reveal6,
        }
        OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUT_PATH.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size:,} bytes)")
        print(
            f"Step1 picks={len(plan10['plan']['picks'])} top_excluded={top_excluded} "
            f"nv={plan10['numeric_verification']} | Step3 budget={plan6['plan']['budget_inr']} "
            f"nv={plan6['numeric_verification']} | Reveal10 actual={reveal10['total_actual_unseen_views']}"
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
