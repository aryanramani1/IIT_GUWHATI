# Spend It Right v4 — Quant Influencer Decision Engine

| Resource | Link |
| :--- | :--- |
| **Live Deployed App** | https://iit-guwhati.vercel.app |
| **Public GitHub Repo** | https://github.com/aryanramani1/IIT_GUWHATI |
| **Technical Report PDF (5 pages)** | [docs/Spend_It_Right_Report_v4.pdf](docs/Spend_It_Right_Report_v4.pdf) |
| **2-Minute Live Demo Video** | `[ADD_UNLISTED_VIDEO_URL_BEFORE_SUBMIT]` *(script: [docs/DEMO_VIDEO_SCRIPT_2MIN.md](docs/DEMO_VIDEO_SCRIPT_2MIN.md))* |

Spend It Right v4 is a privacy-first, quant-rigorous creator campaign planner for Indian consumer brands. It replaces follower-count guesswork with **causally trained quantile view forecasts (LightGBM + CQR)**, **zero-title Trend Scout & Campaign Auditor agents**, a **Mixed-Integer Linear Program (MILP)** optimizer with break-even shadow pricing, and a **Gemini English/Hinglish intent compiler** guarded by a **deterministic 0-invented-numbers verifier**.

---

## System Architecture

```mermaid
flowchart LR
    A["YouTube Data API v3<br/>(Zero-Title Ingest:<br/>402 creators, 7 niches,<br/>66,920 posts)"] --> B["Causal Features<br/>(36 features, 0 text cols,<br/>0 subscriber count in ML)"]
    B --> C["LightGBM Quantile + CQR<br/>(q10 / q50 / q90,<br/>q_hat = +0.083451)"]
    A --> D["Trend Scout Agent<br/>(20 topics: 11 Growing,<br/>5 Stable, 4 Fading)"]
    A --> E["Campaign Auditor Agent<br/>(402 audited: 158 clean,<br/>244 flagged, 85 pilot-capped)"]
    C --> F["MILP Portfolio Optimizer<br/>(40% cap, max 2 posts,<br/>0.78 overlap, risk λ)"]
    D --> F
    E --> F
    G["Gemini 3.5 Flash-Lite<br/>(EN / Hinglish Intent JSON<br/>+ Deterministic Rules Fallback)"] --> F
    F --> H["Programmatic Numeric Verifier<br/>(0 LLM-Invented Numbers Guard)"]
    H --> I["Next.js Live App<br/>(Vercel + Render FastAPI)<br/>5-Step Guided Demo"]
```

---

## 1. Data & Zero-Title Privacy

All public datasets in `data/` use a strict **zero-title privacy schema**: pre-publish numeric, topic, format, and sponsorship flags are extracted in memory before raw video titles, descriptions, tags, channel names, creator handles, channel IDs, video IDs, URLs, emails, and phone numbers are dropped. Raw API responses remain strictly in gitignored `.private_raw_cache/`.

| Split | Date Window (UTC) | Raw Posts | Feature-Ready Rows | Creators | SHA-256 Lock |
| :--- | :--- | ---: | ---: | ---: | :--- |
| **Train** | `2013-12-24` to `< 2026-09-14` | 44,790 | 43,636 | 402 | `4af654579298d62a...` |
| **Calibration** | `2026-09-14` to `< 2026-10-29` (45d) | 10,057 | 10,005 | 402 | `7d0e445d07890d36...` |
| **Blind Holdout** | `2026-10-29` to `2026-12-23` (56d) | **12,073** | **12,073** | **371 active / 31 silent** | `44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb` |
| **Total** | Snapshot `2026-12-30` | **66,920** | **65,714** | **402 (7 niches)** | Locked in `eval/blind_holdout_lock.json` |

- **7 Niches (creators / total posts):** `fashion_lifestyle` (60 / 9,886), `fitness_nutrition` (58 / 10,205), `tech_gadgets` (58 / 10,021), `skincare_beauty` (58 / 9,722), `cooking_food` (58 / 9,479), `finance_student` (57 / 9,115), `college_education` (53 / 8,492).
- **1,206** initial posts (first 3 prior posts per creator) dropped causally; zero NaNs; `leakage_unit_test_passed = true`; `subscriber_count_in_ml_features = false`.
- **Part 5 Full-Repo Privacy Audit (`eval/part5_verify_results.json`):** `121` unignored files scanned — `0` forbidden title/tag/description/ID columns, `0` YouTube `UC...` channel IDs, `0` creator handles in data/eval/docs/ui, `0` YouTube URLs in data/eval, `0` emails, `0` Indian phone numbers, `0` API keys.

---

## 2. Blind Holdout Prediction & 1,000-Post Gemini Baseline

Source: `eval/v4_part2_results.json` (single-pass evaluation on locked Blind Holdout; zero tuning after lock).

### Full Blind Holdout (`n = 12,073` posts, `371` active creators)

| Predictor | Log-MAE | MdAPE | Within 2x | 80% Coverage | Median H/L Width |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **LightGBM + CQR (v4)** | **0.8632** | **60.04%** | **53.42%** | **77.57%** *(raw 74.25%)* | **13.21x** *(hi/lo vol: 20.66x / 8.59x)* |
| Recent Median (last 10) | 0.9192 | 63.39% | 51.03% | — | — |
| Recent Average (last 10) | 1.1717 | 93.02% | 39.57% | — | — |

- **Paired creator-clustered bootstrap (`Model - Recent Median`, 10,000 draws, seed 42):**
  - Log-MAE: **-0.0560** (`[-0.0747, -0.0378]`, better in **100.0%** of draws)
  - Within 2x: **+2.39 pp** (`[+1.29, +3.45]`, better in **100.0%** of draws)
- **Per-Niche Wins (beats Recent Median on Log-MAE in 7 / 7 niches):**

| Niche | Posts | Creators | Model Log-MAE | RecMed Log-MAE | Within 2x | 80% Cov | H/L Width |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `college_education` | 1,410 | 47 | **0.8371** | 0.8992 | 54.82% | 76.24% | 12.34x |
| `cooking_food` | 1,527 | 52 | **0.9597** | 1.0665 | 50.23% | 76.36% | 16.38x |
| `fashion_lifestyle` | 1,822 | 57 | **0.9071** | 0.9258 | 54.67% | 76.67% | 12.45x |
| `finance_student` | 1,900 | 48 | **0.8250** | 0.8709 | 54.47% | 79.84% | 12.74x |
| `fitness_nutrition` | 1,574 | 55 | **0.8598** | 0.9254 | 52.54% | 76.49% | 12.49x |
| `skincare_beauty` | 1,500 | 56 | **0.8531** | 0.9215 | 53.80% | 76.20% | 11.98x |
| `tech_gadgets` | 2,340 | 56 | **0.8215** | 0.8634 | 53.16% | 79.62% | 14.13x |

### Matched 1,000-Post Gemini Baseline (`gemini-3.5-flash-lite`, `0` failed, 50 batches of 20, seed 42)

| Predictor | Log-MAE | MdAPE | Within 2x | 80% Coverage | Median H/L Width |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **LightGBM + CQR (v4)** | **0.8424** | **59.26%** | **54.90%** | **78.80%** | **12.93x** |
| Recent Median (last 10) | 0.9067 | 62.68% | 51.60% | — | — |
| Gemini (`gemini-3.5-flash-lite`) | 0.9115 | 65.37% | 51.20% | 68.20% | 8.39x |
| Recent Average (last 10) | 1.2136 | 103.24% | 38.40% | — | — |

- **Bootstrap (`Model - Gemini`, 296 creators, 10,000 draws, seed 42):** Log-MAE **-0.0691** (`[-0.0972, -0.0418]`), Within 2x **+3.70 pp** (`[+1.05, +6.45]`), Interval Score `IS_log1p` **-0.4160** (`[-0.5724, -0.2704]`).

### Promotion Gates (v2 Reference `1,084` Posts vs v4)

| Gate | Status | Details |
| :--- | :---: | :--- |
| Gate 1: Blind Holdout SHA-256 & Zero Leakage | **PASS** | Hash verified; leakage unit test passed |
| Gate 2: Beats Recent Median (12,073) & Gemini (1,000) | **PASS** | Both 95% Log-MAE CIs strictly below 0 |
| Gate 3: Full-Pool 80% Coverage in 78%–82% | **FAIL** | **77.57%** (`-0.43 pp` below 78%; calibration was 80.02%; Gemini subset 78.80%) |
| Gate 4: Median H/L Width vs v2 `13.95x` | **IMPROVED** | **13.21x** (`-0.74x` narrower vs v2; Gemini subset `12.93x`) |
| Gate 5: Repo Isolation & `.env` Hygiene | **PASS** | `.env` and `.private_raw_cache/` gitignored & untracked |

---

## 3. Agents, Stress Tests & 21-Run Portfolio Backtest

Source: `eval/v4_part3_results.json` (zero raw titles read; strict pre-cutoff data `< 2026-10-29`).

- **Zero-Title Intelligence:** `20` topics (`11` Growing, `5` Stable, `4` Fading) and `402` creators audited (`158` clean, `244` flagged, `85` pilot-capped `< 0.80`).
- **Trend Scout Directional Hit Rate (Blind Holdout):**
  - Pairwise Growing > Fading: **42 / 44 (95.45%)**; Growing > Fading median relative views: **100.0%**
  - Topic-level relative median ratio: **1.962x** (`[1.403, 3.411]`); Post-level exclusive: **1.797x** (`[1.500, 2.179]`)
  - Pre-to-holdout median ratio: **1.252x** (`[0.927, 1.589]`); Growing > `1.0x` niche baseline: **36.36%**
- **Campaign Auditor Synthetic Fraud Stress Test (`158` clean base, `32` injected = `20.25%`, seed 42):**
  - Detection: **Precision 100.00%**, **Recall 28.12%**, **F1 43.90%**, Pilot-capped **0.00%**
  - By pattern: `view_spike_low_eng` **8/11 (72.73%)**, `stealth_gradual_inflation` **1/10 (10.00%)**, `bot_comment_distortion` **0/11 (0.00%)**
  - Average fraud spend % across 21 stress runs (`₹5L`, `₹10L`, `₹20L`): Full **28.19%** vs Greedy **29.30%** (`-1.11 pp`) vs No-Auditor **29.94%** (`-1.75 pp`); organic views retained **40,478,952** vs Greedy **40,465,517** (`1.000x`).

### 21-Run Portfolio Backtest (7 Niches x `₹6L / ₹10L / ₹15L`, Cap 40%, Max 2 Posts, Risk 0.35)

| Comparison | Runs | W / T / L | Median Ratio [95% CI] | p10 | Worst Case |
| :--- | ---: | :---: | :--- | ---: | :--- |
| **Full vs Most-Followed** | 21 | **21 / 0 / 0** | **4.024x** `[2.133, 5.980]` | 1.566x | 1.275x (`skincare_beauty / ₹10L`) |
| **Full vs Greedy Med Views/Price** | 21 | **17 / 0 / 4** | **1.059x** `[1.023, 1.166]` | 0.977x | 0.724x (`skincare_beauty / ₹10L`) |
| ML+MILP (no A2/A3) vs Greedy | 21 | 17 / 0 / 4 | 1.096x `[1.052, 1.246]` | 0.879x | 0.648x (`skincare_beauty / ₹10L`) |
| **Full vs ML+MILP (no A2/A3)** | 21 | **7 / 3 / 11** | **0.982x** `[0.933, 1.021]` | 0.911x | 0.858x (`fitness_nutrition / ₹6L`) |
| Greedy Med VPP vs Most-Followed | 21 | 20 / 0 / 1 | 2.380x `[2.013, 5.128]` | 1.694x | 0.866x (`finance_student / ₹15L`) |

> **Honest takeaway:** On raw realized views, adding Agents 2 & 3 trails ML+MILP alone (`7/3/11`, `0.982x` median) because Trend/Auditor penalties deliberately trade raw median chase for volatility/flag caution. Most of the headline gap vs Most-Followed comes from simulated subscriber-tier pricing where Greedy alone wins `20/0/1` (`2.380x`).

---

## 4. AI-Native Experience & Verification

- **English + Hinglish Pushback:** Supports `"budget 6 lakh kar do"`, `"C302 ko kyun nahi liya"`, `"risky creators hata do"`, `"sirf cooking creators chahiye"`, `"only cooking creators"`, and out-of-scope `"only gaming creators"` (asks 1 clarifying question). Word-boundary currency guard prevents `"only cooking creators"` from mutating budget.
- **0-Invented-Numbers Verifier (`backend/numeric_verifier.py`):** Post-checks outgoing prose against authoritative plan/CQR/agent/user numbers. Negative unit test injected 4 fake tokens (`9,876,543`, `+47.3%`, `7.8x`, `₹2,50,000`) and blocked all 4 (`verified: false, blocked: true`).
- **5-Step Guided Demo & Cold-Start Defense:** Top strip steps reviewers through: (1) Skincare `₹10L` Goal (`7` picks, `₹16.33L` expected), (2) dynamic `Why not C302?` (40% cap block + `₹3,95,000` break-even target, `-58.4%`), (3) `budget 6 lakh kar do` Before/After diff (`C340` dropped, `C307` added, avg reliability `0.931 → 0.886`), (4) Approve Plan with override audit, (5) Reveal locked Blind Holdout (`₹10L`: `4.04M` actual vs `488K` MF, `8.28x`; `₹6L`: `785K` vs `71K` MF, `11.04x`). Live backend is always tried first; Render cold starts display `"Waking up backend API…"` with auto-retry and an optional **Instant Cached v4 Demo Mode** button powered by real pre-computed v4 outputs (`web-ui/public/cached_demo_v4.json`).
- **Verification Suite Results:** `scripts/verify_part4.py` (`PASS` in both `rule_fallback` and live `normal` modes; `GET /health` → `{"status":"ok","version":"v4","creators":402,"niches":7}`; `web-ui` `tsc`/`lint`/`build` exit `0`) and `scripts/verify_part5.py` (all 6/6 checks `PASS`, exit `0`).

---

## 5. Honest Limitations (Reality Boundary)

1. **Simulated fees:** `simulated_price_inr` uses a monotonic subscriber-tier formula, not live agency quotes.
2. **Whole-plan interval unvalidated:** Full Blind Holdout post-level 80% coverage landed at `77.57%` (`-0.43 pp` below 78% Gate 3); plan-level low-to-high bands are labeled *"not validated for a whole plan"*.
3. **Auditor blind spots:** Rule-based Auditor catches view spikes with low engagement (`72.73%`), but misses bot-comment distortion (`0.00%`) and gradual stealth inflation (`10.00%`).
4. **Post-hoc subscriber snapshot:** `subscriber_count_snapshot` (`2026-12-30`) is excluded from ML features, but feeds simulated pricing and Most-Followed ranking.
5. **Viral shocks & silence:** 3x+ viral spikes cannot be predicted pre-publish; silent creators score 0 views in holdout windows.
6. **Legacy optimizer cross-niche map:** Unmodified `backend/optimizer.py` applies weight `1.00` to `skincare_beauty`/`tech_gadgets` and default `0.40` to the 5 newer v4 niche keys when multiple niches are active together (noted transparently in API `plan_summary.niche_weight_note` and UI).

---

## 6. Reproducibility & Deployment

### One-Command v4 Metrics Summary
```bash
python eval/reproduce_v4_all.py
```

### Verification Suites
```bash
python scripts/verify_part4.py
python scripts/verify_part5.py
```

### Run Locally
```bash
# Backend (from repo root)
pip install -r requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8000

# Frontend (separate terminal)
cd web-ui
npm install
npm run dev
```

### Cloud Deployment Config
- **Render (Backend):** Build `pip install -r requirements.txt` · Start `uvicorn backend.app:app --host 0.0.0.0 --port $PORT` · Health check `/health` · Env: `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `CORS_ORIGINS=https://iit-guwhati.vercel.app`.
- **Vercel (Frontend):** Root directory `web-ui` · Env: `BACKEND_URL` (or `NEXT_PUBLIC_API_URL`) pointing to the Render service URL. `next.config.ts` rewrites `/health` and `/api/:path*` to the backend.

### Post-Lock Calibration & Isolated Unseen Slice (`eval/v4_new_unseen_results.json`)

> **Integrity Note:** The SHA-256 locked Blind Holdout (`n = 12,073`, `2026-10-29` to `2026-12-23`, `q_hat = 0.083451`, **77.57%** coverage, **13.21x** median H/L width) and all existing benchmark artifacts remain untouched and unchanged.

- **Calibration Split (`n = 10,005`) `q_hat` Check:**
  - Frozen `q_hat = 0.083451` yields **80.01%** empirical coverage (`14.83x` median H/L width).
  - Minimum `q_hat = 0.029257` reaches **78.01%** coverage on the calibration split (`13.31x` median H/L width).
- **Isolated New Unseen Mature Slice (`n = 2,328` causal predictions across `18` unseen creators `U001–U018`, `2,382` mature `>=7d` posts, zero overlap with the 402 main creators or locked holdout):**
  - **LightGBM + CQR (`q_hat = 0.083451`):** **0.8338** Log-MAE (vs. **0.8632** Recent Median), **60.11%** MdAPE, **54.25%** Within 2x, **82.09%** 80% coverage, and **14.61x** median H/L width.
  - **Caveat:** `fashion_lifestyle` is not represented among these `18` unseen creators (`U001–U018`), and creator-clustered bootstrap CIs (`n = 18` clusters) include `0`.
