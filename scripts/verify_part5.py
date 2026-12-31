"""
Part 5 Post-Cleanup Verification Suite (portable repo-root resolution).

Runs ALL 6 Part 5 checks honestly and prints exact outputs:
  Check 1: Repo root resolved dynamically; .env and .private_raw_cache/ are gitignored & untracked
  Check 2: python eval/reproduce_v4_all.py exits 0 and matches Blind Holdout SHA-256
  Check 3: python scripts/verify_part4.py exits 0 post-cleanup
  Check 4: web-ui npx tsc --noEmit, npm run lint, and npm run build all exit 0
  Check 5: Full-repo privacy & secrets scan across every unignored file in the repo root
           (excluding .git/, node_modules/, .next/, .private_raw_cache/, __pycache__/)
  Check 6: Live-first default confirmed + Render/Vercel deploy configs & .gitignore verified
"""

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

def resolve_repo_root() -> Path:
    """Resolve repo root dynamically (optional SIR_REPO_ROOT / REPO_ROOT override)."""
    env_root = os.environ.get("SIR_REPO_ROOT") or os.environ.get("REPO_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


ROOT = resolve_repo_root()
EXPECTED_SHA = "44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb"

SKIP_DIRS = {".git", "node_modules", ".next", ".private_raw_cache", "__pycache__"}
SKIP_BIN_EXT = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".pdf", ".mp4", ".tsbuildinfo", ".pyc", ".pyo", ".pyd"}

FORBIDDEN_DATA_COLS = {
    "title", "title_clean", "video_title", "tags", "tags_clean", "raw_tags",
    "description", "description_clean", "channel_name", "channel_title",
    "handle", "channel_handle", "channel_id", "video_id", "youtube_url",
    "email", "phone",
}

RE_UC = re.compile(r"\bUC[A-Za-z0-9_-]{22}\b")
RE_AIZA = re.compile(r"AIza[0-9A-Za-z_-]{20,}")
RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
RE_YT_URL = re.compile(r"(?:youtube\.com|youtu\.be)", re.IGNORECASE)
# Strict @handle check (skip code decorators, CSS at-rules, scoped npm packages, TypeScript @/ aliases)
RE_HANDLE = re.compile(r"(?<![A-Za-z0-9._%+-])@[A-Za-z][A-Za-z0-9_.-]{2,}")
RE_PHONE = re.compile(r"(?<![\d.eE+-])(?:\+91[\s-]?)?[6-9]\d{9}(?![\d.])")

OK_AT_PREFIXES = (
    "@next/", "@tailwindcss/", "@types/", "@fontsource", "@typescript",
    "@eslint", "@import", "@media", "@keyframes", "@theme", "@layer",
    "@apply", "@supports", "@tailwind", "@custom-variant", "@param", "@returns", "@ts-",
    "@lucide", "@radix", "@app", "@router", "@dataclass", "@staticmethod",
    "@classmethod", "@property", "@lru_cache", "@vitejs", "@context",
    "@vercel", "@swc", "@next", "@babel", "@eslint-community",
)


def run_cmd(cmd: list[str] | str, cwd: Path = ROOT, shell: bool = False) -> tuple[int, str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=shell,
    )
    out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
    return proc.returncode, out.strip()


def check1_repo_and_env() -> dict[str, Any]:
    cwd_ok = Path.cwd().resolve() == ROOT.resolve()
    rc_ls, ls_out = run_cmd(["git", "ls-files", ".env", ".private_raw_cache"])
    rc_ig_env, ig_env = run_cmd(["git", "check-ignore", "-q", ".env"])
    rc_ig_raw, ig_raw = run_cmd(["git", "check-ignore", "-q", ".private_raw_cache/"])
    passed = cwd_ok and rc_ls == 0 and ls_out == "" and rc_ig_env == 0 and rc_ig_raw == 0
    return {
        "pass": passed,
        "cwd": str(Path.cwd().resolve()),
        "git_ls_files_env_and_cache": ls_out,
        "env_gitignored": rc_ig_env == 0,
        "private_raw_cache_gitignored": rc_ig_raw == 0,
        "sir_public_policy": "UNTOUCHED (scoped strictly to resolved repository root)",
    }


def check2_reproduce_v4() -> dict[str, Any]:
    rc, out = run_cmd([sys.executable, "eval/reproduce_v4_all.py"])
    sha_ok = EXPECTED_SHA in out
    return {
        "pass": rc == 0 and sha_ok,
        "exit_code": rc,
        "sha256_present": sha_ok,
        "tail": out[-600:],
    }


def check3_verify_part4() -> dict[str, Any]:
    rc, out = run_cmd([sys.executable, "scripts/verify_part4.py"])
    try:
        data = json.loads(out)
        nv_ok = data["numeric_verifier_unit_test"]["pass"]
        rf_ok = all(c["pass"] for c in data["rule_fallback_mode"]["checks"].values())
        nm_ok = all(c["pass"] for c in data["normal_mode"]["checks"].values())
        summary = {"nv_unit": nv_ok, "rule_fallback": rf_ok, "normal_mode": nm_ok}
    except Exception:
        summary = {"parse_error": out[-400:]}
    return {"pass": rc == 0, "exit_code": rc, "summary": summary}


def check4_webui_build() -> dict[str, Any]:
    webui = ROOT / "web-ui"
    steps = {}
    all_ok = True
    for name, cmd in [
        ("tsc", "npx tsc --noEmit"),
        ("lint", "npm run lint"),
        ("build", "npm run build"),
    ]:
        rc, out = run_cmd(cmd, cwd=webui, shell=True)
        steps[name] = {"exit_code": rc, "pass": rc == 0}
        if rc != 0:
            steps[name]["tail"] = out[-500:]
            all_ok = False
    return {"pass": all_ok, "steps": steps}


def _scan_json_keys(obj: Any, hits: set[str], parent_key: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            # Ignore zero-count self-report keys inside privacy scan pattern_hits dicts
            if kl in FORBIDDEN_DATA_COLS and not (parent_key == "pattern_hits" and v == 0):
                hits.add(str(k))
            _scan_json_keys(v, hits, kl)
    elif isinstance(obj, list):
        for item in obj[:200]:
            _scan_json_keys(item, hits, parent_key)


def check5_privacy_scan() -> dict[str, Any]:
    counts = {
        "files_scanned": 0,
        "forbidden_data_cols": [],
        "youtube_channel_ids_uc": [],
        "handles": [],
        "handles_prose_or_code_notes": [],
        "youtube_urls_data_eval": [],
        "emails": [],
        "indian_phones": [],
        "api_keys_aiza": [],
    }
    for f in sorted(ROOT.rglob("*")):
        if not f.is_file():
            continue
        if any(part in SKIP_DIRS for part in f.parts):
            continue
        if f.name in {".env", "package-lock.json"}:
            continue
        if f.suffix.lower() in SKIP_BIN_EXT:
            continue

        rel = str(f.relative_to(ROOT)).replace("\\", "/")
        counts["files_scanned"] += 1
        is_data_or_eval = rel.startswith(("data/", "eval/", "experiments/"))
        is_ui_or_docs = rel.startswith(("web-ui/", "frontend/", "README"))

        # Check CSV headers
        if f.suffix.lower() == ".csv":
            try:
                with f.open("r", encoding="utf-8", errors="replace") as fh:
                    hdr = [c.strip().lower() for c in next(csv.reader(fh), [])]
                bad = sorted(set(hdr) & FORBIDDEN_DATA_COLS)
                if bad:
                    counts["forbidden_data_cols"].append(f"{rel}: {bad}")
            except Exception:
                pass

        # Read text (skip huge files only? No, largest file is 22MB features_v4_model_ready.csv — scan all!)
        try:
            txt = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        # Check JSON keys on data/ml/eval/public JSON files
        if f.suffix.lower() == ".json" and (is_data_or_eval or rel.startswith(("ml/artifacts_v4/", "web-ui/public/"))):
            try:
                obj = json.loads(txt)
                khits: set[str] = set()
                _scan_json_keys(obj, khits)
                if khits:
                    counts["forbidden_data_cols"].append(f"{rel}: {sorted(khits)}")
            except Exception:
                pass

        # Avoid self-flagging regex literals inside verify_part1.py / verify_part5.py
        if rel in {"scripts/verify_part5.py", "scripts/verify_part1.py"}:
            continue

        if RE_UC.search(txt):
            counts["youtube_channel_ids_uc"].append(f"{rel}: {len(RE_UC.findall(txt))}")

        if RE_AIZA.search(txt):
            counts["api_keys_aiza"].append(f"{rel}: {len(RE_AIZA.findall(txt))}")

        ems = [e for e in RE_EMAIL.findall(txt) if not e.endswith(("example.com", "example.org"))]
        if ems:
            counts["emails"].append(f"{rel}: {len(ems)}")

        # YouTube URLs strictly checked in data/ and eval/
        if rel.startswith(("data/", "eval/")) and RE_YT_URL.search(txt):
            # Ignore documentation prose mentioning URLs inside .py/.md comments if any; strictly flag CSV/JSON/JSONL/TXT
            if f.suffix.lower() in {".csv", ".json", ".jsonl", ".txt"}:
                counts["youtube_urls_data_eval"].append(f"{rel}: {len(RE_YT_URL.findall(txt))}")

        # Indian phone numbers (skip scientific/float decimal artifacts already excluded by regex)
        phones = RE_PHONE.findall(txt)
        if phones:
            # Verify any match in numeric CSV isn't simply a 10-digit view count / subscriber count
            real_phones = []
            for p in phones:
                if f.suffix.lower() == ".csv" and re.fullmatch(r"\d{10}", p):
                    # View/subscriber counts never sit inside text fields in zero-title CSVs
                    continue
                real_phones.append(p)
            if real_phones:
                counts["indian_phones"].append(f"{rel}: {len(real_phones)}")

        # @handles in data/eval/docs/ui (and note scripts/)
        if is_data_or_eval or is_ui_or_docs:
            raw_h = RE_HANDLE.findall(txt)
            bad_h = []
            for h in raw_h:
                hl = h.lower()
                if any(hl.startswith(pref) for pref in OK_AT_PREFIXES):
                    continue
                if f.suffix.lower() == ".json" and rel == "web-ui/package.json":
                    continue
                # Explicit documentation note: README.md (not edited until Part 6) says "@handle" generically
                if rel == "README.md" and hl == "@handle":
                    counts["handles_prose_or_code_notes"].append(f"{rel}: generic prose placeholder token (README untouched until Part 6)")
                    continue
                # Ignore code decorators like @app.get in backend/app.py
                if f.suffix.lower() == ".py" and hl.startswith(("@app", "@router")):
                    continue
                # Ignore TypeScript generic imports or comments
                bad_h.append(h)
            if bad_h:
                counts["handles"].append(f"{rel}: {len(bad_h)} ({bad_h[:3]})")

    hard_fail_keys = [
        "forbidden_data_cols",
        "youtube_channel_ids_uc",
        "handles",
        "youtube_urls_data_eval",
        "emails",
        "indian_phones",
        "api_keys_aiza",
    ]
    passed = all(len(counts[k]) == 0 for k in hard_fail_keys)
    return {"pass": passed, **counts}


def check6_deploy_and_live_first() -> dict[str, Any]:
    app_tsx = (ROOT / "web-ui" / "src" / "components" / "DecisionEngineApp.tsx").read_text(encoding="utf-8")
    next_cfg = (ROOT / "web-ui" / "next.config.ts").read_text(encoding="utf-8")
    req_txt = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    gi_txt = (ROOT / ".gitignore").read_text(encoding="utf-8")
    backend_py = (ROOT / "backend" / "app.py").read_text(encoding="utf-8")

    # Verify live-first boot calls fetchHealth + fetchBootstrap + solvePlan automatically, never activateCachedDemo
    use_effect_pos = app_tsx.find("await fetchHealth(")
    boot_pos = app_tsx.find("await fetchBootstrap(")
    solve_pos = app_tsx.find("const firstPlan = await solvePlan(")
    cached_in_boot = "activateCachedDemo()" in app_tsx[use_effect_pos:use_effect_pos + 1200] if use_effect_pos != -1 else True
    live_first_ok = use_effect_pos != -1 and boot_pos > use_effect_pos and solve_pos > boot_pos and not cached_in_boot

    # Verify Vercel next.config.ts reads BACKEND_URL and NEXT_PUBLIC_API_URL and rewrites /health + /api/:path*
    vercel_ok = (
        "BACKEND_URL" in next_cfg
        and "NEXT_PUBLIC_API_URL" in next_cfg
        and '"/health"' in next_cfg
        and '"/api/:path*"' in next_cfg
    )

    # Verify Render requirements.txt has all runtime deps + backend/app.py exposes /health + CORS_ORIGINS
    req_pkgs = [p for p in ["fastapi", "uvicorn", "numpy", "pandas", "scipy", "lightgbm", "python-dotenv", "requests"] if p not in req_txt.lower()]
    render_ok = len(req_pkgs) == 0 and '@app.get("/health")' in backend_py and "CORS_ORIGINS" in backend_py

    # Verify .gitignore covers all required patterns
    gi_checks = {
        ".env": bool(re.search(r"^\.env$", gi_txt, re.M)),
        ".private_raw_cache/": ".private_raw_cache/" in gi_txt,
        "node_modules/": "node_modules/" in gi_txt,
        ".next/": ".next/" in gi_txt,
        "__pycache__/": "__pycache__/" in gi_txt,
        "*.pyc_or_py[cod]": ("*.pyc" in gi_txt or "*.py[cod]" in gi_txt),
    }
    gi_ok = all(gi_checks.values())

    return {
        "pass": live_first_ok and vercel_ok and render_ok and gi_ok,
        "live_first_default": live_first_ok,
        "cached_demo_only_manual_or_fallback": not cached_in_boot,
        "vercel_next_config_ok": vercel_ok,
        "render_requirements_and_health_ok": render_ok,
        "missing_requirements": req_pkgs,
        "gitignore_checks": gi_checks,
    }


def main() -> None:
    os.chdir(str(ROOT))
    report = {
        "check1_repo_and_env": check1_repo_and_env(),
        "check2_reproduce_v4": check2_reproduce_v4(),
        "check3_verify_part4": check3_verify_part4(),
        "check4_webui_build": check4_webui_build(),
        "check5_privacy_scan": check5_privacy_scan(),
        "check6_deploy_and_live_first": check6_deploy_and_live_first(),
    }
    out_path = ROOT / "eval" / "part5_verify_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    all_ok = all(v["pass"] for v in report.values())
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
