# Spend It Right v4 — Quant Influencer Decision Engine

| Resource | Link |
| :--- | :--- |
| **Live Deployed App** | https://iit-guwhati.vercel.app |
| **Public GitHub Repo** | https://github.com/aryanramani1/IIT_GUWHATI |
| **Technical Report PDF (5 pages)** | [docs/Spend_It_Right_Report_v4.pdf](docs/Spend_It_Right_Report_v4.pdf) |
| **UI & Analytical Report PDF (5 pages)** | [docs/Spend_It_Right_Analytical_Report_v4.pdf](docs/Spend_It_Right_Analytical_Report_v4.pdf) *(live UI, fallback states & unseen-slice analysis)* |
| **2-Minute Live Demo Video** | https://youtu.be/yA9EEa5TmII?si=6p2JoLh3omSlFl2s *(script: [docs/DEMO_VIDEO_SCRIPT_2MIN.md](docs/DEMO_VIDEO_SCRIPT_2MIN.md))* |

Spend It Right v4 is a privacy-first, quant-rigorous creator campaign planner for Indian consumer brands. It replaces follower-count guesswork with **causally trained quantile view forecasts (LightGBM + CQR)**, **zero-title Trend Scout & Campaign Auditor agents**, a **Mixed-Integer Linear Program (MILP)** optimizer with break-even shadow pricing, and a **Gemini English/Hinglish intent compiler** guarded by a **deterministic 0-invented-numbers verifier**.

### Results at a Glance

| Benchmark | Verified Result | Source Artifact |
| :--- | :--- | :--- |
| **Zero-Title Dataset** | `402` creators · `7` niches · `66,920` mature posts (`12,073` SHA-256 locked holdout) | `eval/blind_holdout_lock.json` |
| **Blind Holdout (`n = 12,073`)** | Log-MAE **0.8632** vs **0.9192** Recent Median (`7/7` niche wins) · Cov **77.57%** · H/L **13.21x** | `eval/v4_part2_results.json` |
| **Gemini Baseline (`n = 1,000`)** | Log-MAE **0.8424** vs **0.9115** Gemini (`-0.0691`, 95% CI excludes `0`) · Cov **78.80%** vs **68.20%** | `eval/v4_part2_results.json` |
| **Trend Scout Hit Rate** | Pairwise Growing > Fading **42/44 (95.45%)** · Median rel ratio **1.962x** `[1.403, 3.411]` | `eval/v4_part3_results.json` |
| **21-Run Portfolio Backtest** | vs Most-Followed **21/0/0** (`4.024x` med) · vs Greedy **17/0/4** (`1.059x` med) · vs ML+MILP **7/3/11** (`0.982x`) | `eval/v4_part3_results.json` |
| **New Unseen Slice (`n = 2,328`, `18` creators)** | Log-MAE **0.8338** vs **0.8632** Recent Median · Cov **82.09%** · H/L **14.61x** *(separate from locked holdout)* | `eval/v4_new_unseen_results.json` |
| **Safety & Privacy** | `121`-file repo audit: **0** leaks · **0** LLM-invented numbers · `web-ui` `tsc`/`lint`/`build` exit `0` | `eval/part4_verify_results.json`, `eval/part5_verify_results.json` |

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
    H --> I["Next.js Workbench<br/>(8 Internal Views, Light/Dark,<br/>5-Step Guided Demo)"]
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
- **Part 5 Full-Repo Privacy Audit (`eval/part5_verify_results.json`):** `121` unignored files scanned — `0` forbidden title/tag/description/ID columns, `0` YouTube `UC...` channel IDs, `0` creator handles in data/eval/docs/ui, `0` YouTube URLs in data/eval, `0` emails, `0` Indian phone numbers, `0` API keys. *(The 5 new standalone unseen-eval files added later were also scanned separately: `0` hits across all patterns.)*

---

## 2. Locked Blind Holdout & 1,000-Post Gemini Baseline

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
| Gate 3: Full-Pool 80% Coverage in 78%–82% | **BELOW 78% (-0.43 PP)** | **77.57%** (`n = 12,073` SHA-256 locked holdout, `2026-10-29` to `2026-12-23`; calibration **80.02%**; Gemini subset **78.80%**; *separate post-lock 18-creator unseen mature slice in §4: **82.09%** at frozen `q_hat = 0.083451`, **80.41%** at `q_hat = 0.029257`*) |
| Gate 4: Median H/L Width vs v2 `13.95x` | **IMPROVED** | **13.21x** (`-0.74x` narrower vs v2; Gemini subset `12.93x`) |
| Gate 5: Repo Isolation & `.env` Hygiene | **PASS** | `.env` and `.private_raw_cache/` gitignored & untracked |

### Evaluation Sequence (Locked Holdout vs. Post-Lock Unseen Slice)

1. **Pre-lock training & CQR calibration:** Trained LightGBM quantile models (`q10`/`q50`/`q90`) strictly on Train (`43,636` feature-ready rows, `< 2026-09-14`), calibrated CQR strictly on Calibration (`10,005` rows, `2026-09-14` to `< 2026-10-29`) to freeze **`q_hat = +0.083451`** (`80.02%` calibration coverage), and locked the `12,073`-post Blind Holdout (`2026-10-29` to `2026-12-23`) with SHA-256 `44b3e5580f4e1aa889af2e22e09774c1c7baf068e99d82ccdf64dbe6926c95cb` before scoring.
2. **Single-pass locked Blind Holdout (preserved as-is):** Evaluated once across all `12,073` locked Blind Holdout posts (`371` active creators, all `7` niches), yielding **`77.57%`** coverage (`-0.43 pp` vs the `78%` floor — **`BELOW 78% (-0.43 PP)`**). Kept completely untouched without post-hoc holdout re-tuning or re-verification to prevent leakage (`eval/blind_holdout_lock.json`, `eval/v4_part2_results.json`, `eval/v4_part3_results.json`, `ml/artifacts_v4/`, and all `10` protected files remain bit-identical).
3. **Standalone non-destructive post-lock check (§4):** Executed `eval/eval_v4_new_unseen.py` -> `eval/v4_new_unseen_results.json` on the isolated `18`-creator unseen mature slice (`U001–U018`, `2,382` raw mature `>=7d` posts -> **`n = 2,328`** causal predictions, **0 creator/post overlap** with the 402-creator dataset or locked holdout), achieving **`82.09%`** coverage (**Log-MAE `0.8338`**) at frozen **`q_hat = +0.083451`** and **`80.41%`** at `q_hat = 0.029257` from the calibration sweep. Caveats: high-frequency uploaders (`span_days` `2–55`), `fashion_lifestyle` absent (`6` of `7` niches), same `2026-10-29`–`2026-12-23` calendar window, and small `18`-cluster bootstrap 95% CI includes `0` (`[-0.0649, +0.0104]`).

| Mature Evaluation Slice | Posts / Creators / Niches | Coverage at Frozen `q_hat = 0.083451` | vs `78%–82%` Band | Role |
| :--- | :--- | ---: | :--- | :--- |
| **Locked Blind Holdout** *(§2)* | `12,073` / `371` / `7` | **77.57%** (`13.21x` H/L) | `-0.43 pp` below `78%` (**BELOW 78% (-0.43 PP)**) | Primary frozen benchmark (unchanged) |
| **Gemini-Matched Subset** *(§2)* | `1,000` / `296` / `7` | **78.80%** (`12.93x` H/L) | Inside `78%–82%` | Subset of locked holdout |
| **Standalone Unseen Slice** *(§4)* | `2,328` / `18` (`U001–U018`) / `6` | **82.09%** (`14.61x` H/L) | `+0.09 pp` above `82%` *(post-lock diag: `80.41%` at `q_hat = 0.029257`)* | Separate post-lock check (zero overlap) |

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

## 4. Standalone New-Unseen Slice & Calibration `q_hat` Check

Source: `eval/eval_v4_new_unseen.py` -> `eval/v4_new_unseen_results.json` & `eval/v4_new_unseen_predictions.csv`.

> **Preservation & Integrity Note:** All `10` protected files — including `eval/blind_holdout_lock.json` (`44b3e558...6c95cb`), `eval/v4_part2_results.json` (`12,073` locked holdout, **77.57%** coverage, **13.21x** H/L), `eval/v4_part3_results.json`, and `ml/artifacts_v4/` — were verified **bit-identical** before and after running this standalone check. Both leakage unit tests passed (`main=True`, `unseen=True`), `subscriber_count_in_ml_features = false`, and all 5 new files passed the zero-title privacy scan with `0` hits.

### Isolated New Unseen Mature Slice (`n = 2,328` causal predictions, `18` unseen creators `U001–U018`)

Built from the untouched `.private_raw_cache/` cohort excluded during Part 1 (`span_days` `2–55`, `2,382` raw mature `>=7d` posts from `2026-10-29T04:00:25Z` to `2026-12-23T20:09:07Z`; `54` dropped for the first 3 prior posts per creator; **0 creator overlap and 0 post overlap** with the 402-creator dataset or locked Blind Holdout; `YOUTUBE_API_KEY` not configured for a fresh post-`2026-12-30` scrape).

| Predictor | n | Log-MAE | MdAPE | Within 2x | 80% Coverage | Median H/L Width |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **LightGBM + CQR (v4, frozen `q_hat = 0.083451`)** | 2,328 | **0.8338** | 60.11% | **54.25%** | **82.09%** *(raw 79.17%)* | **14.61x** |
| Recent Median (last 10) | 2,328 | 0.8632 | **59.78%** | 53.48% | — | — |
| Recent Average (last 10) | 2,328 | 1.1635 | 91.40% | 40.59% | — | — |

- **10,000-draw creator-clustered bootstrap (`Model - Recent Median`, `n = 18` creator clusters, seed 42):**
  - Log-MAE diff: **-0.0295**, 95% CI `[-0.0649, +0.0104]` (`92.65%` draws better; CI includes `0` due to small cluster count)
  - Within-2x diff: **+0.77 pp**, 95% CI `[-1.76, +3.26]` (`71.59%` draws better; CI includes `0`)

#### Per-Niche Breakdown (6 Present Niches; `fashion_lifestyle` Absent)

| Niche | Posts | Creators | Model Log-MAE | RecMed Log-MAE | Within 2x | 80% Cov | H/L Width |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `college_education` | 908 | 7 | **0.8021** | 0.8658 | 53.08% | 81.94% | 13.70x |
| `cooking_food` | 299 | 2 | **0.7202** | 0.7312 | 63.21% | 86.29% | 13.27x |
| `finance_student` | 439 | 3 | 0.8007 | **0.7464** | 61.50% | 82.92% | 12.53x |
| `fitness_nutrition` | 179 | 2 | **0.7094** | 0.7136 | 62.01% | 84.92% | 13.90x |
| `skincare_beauty` | 196 | 2 | **0.9096** | 0.9764 | 46.94% | 75.51% | 14.10x |
| `tech_gadgets` | 307 | 2 | **1.1097** | 1.1663 | 38.76% | 79.80% | 25.42x |

### Calibration `q_hat` Check *(separate post-lock check; does not alter locked Holdout `77.57%`)*

| Reference / Target | `q_hat` | Calibration (`n = 10,005`) | New Unseen Mature (`n = 2,328`) |
| :--- | ---: | ---: | ---: |
| Raw pre-CQR | `0.000000` | 76.93% (12.55x) | 79.17% (12.37x) |
| **Frozen deployed (`80%` target on calib)** | **`0.083451`** | 80.01% (14.83x)* | 82.09% (14.61x) |
| Min `q_hat` for `>= 78%` on **calib** | `0.029257` | 78.01% (13.31x) | 80.41% (13.11x) |
| Min `q_hat` for `>= 78%` on **unseen** *(diag only)* | `0.000000` | 76.93% (12.55x) | 79.17% (12.37x) |
| Min `q_hat` for `>= 80%` on **unseen** *(diag only)* | `0.023864` | 77.83% (13.16x) | 80.11% (12.97x) |

- Locked Blind Holdout read-only reference: `n = 12,073`, `q_hat = 0.083451`, **77.57%** coverage, **13.21x** H/L width.
- *(`80.01%` vs `80.02%` in `v4_part2_results.json` is a 1-row difference from applying the 6-decimal rounded `q_hat = 0.083451` stored in `intel_v4_meta.json` in view space. Full `78%–90%` sweep lives in `eval/v4_new_unseen_results.json`.)*

### Separate Immature `<7d` Post-Holdout Diagnostic *(in-memory only; NOT comparable to mature `7d+` holdout)*

Window `2026-12-24T00:34:55Z` to `2026-12-30T09:24:24Z` (`n = 1,473` posts across `317` of the `402` main creators). Views were still accumulating on snapshot `2026-12-30`, biasing actuals low:
- Overall Model: Log-MAE **0.9543** (vs **1.0306** Recent Median), MdAPE **73.50%**, Within 2x **47.32%**, Coverage **69.72%**, H/L **12.47x**.
- By age bucket: `< 2d` (`n = 332`) cov **58.43%**, Log-MAE **1.2096**; `2–3.9d` (`n = 443`) cov **73.36%**, Log-MAE **0.8643**; `4–6.9d` (`n = 698`) cov **72.78%**, Log-MAE **0.8901**.

---

## 5. AI-Native Experience, Interactive Workbench & Verification

- **English + Hinglish Pushback:** Supports `"budget 6 lakh kar do"`, `"C302 ko kyun nahi liya"`, `"risky creators hata do"`, `"sirf cooking creators chahiye"`, `"only cooking creators"`, and out-of-scope `"only gaming creators"` (asks 1 clarifying question). Word-boundary currency guard prevents `"only cooking creators"` from mutating budget.
- **0-Invented-Numbers Verifier (`backend/numeric_verifier.py`):** Post-checks outgoing prose against authoritative plan/CQR/agent/user numbers. Negative unit test injected 4 fake tokens (`9,876,543`, `+47.3%`, `7.8x`, `₹2,50,000`) and blocked all 4 (`verified: false, blocked: true`).
- **5-Step Guided Demo & Cold-Start Defense:** Top workflow bar steps reviewers through: (1) Skincare `₹10L` Goal (`7` picks, **1.63M** expected views / `1,633,000`, unvalidated band `423K–15.12M`), (2) dynamic `Why not C302?` (40% cap block + `₹3,95,000` break-even target, `-58.4%`), (3) `budget 6 lakh kar do` Before/After diff (`1,633,000 → 768,023` views, `47.0%` retained, `C340` dropped, `C307` added, avg reliability `0.931 → 0.886`, downside floor `-47.4%`), (4) Approve Plan with override audit, (5) Reveal locked Blind Holdout (`₹10L`: `4,036,211` actual vs `487,637` MF, `8.28x`; `₹6L`: `784,852` actual vs `71,068` MF, `11.04x`). Live backend is always tried first; Render cold starts display `"Waking up backend API…"` with auto-retry and an optional **Instant Cached v4 Demo Mode** button powered by real pre-computed v4 outputs (`web-ui/public/cached_demo_v4.json`).
- **Interactive Frontend Workbench (`web-ui/`, commit `8406eb0`):** Shopify-inspired Admin layout with internal **8-view sidebar switching** (Goal & Risk, Budget & Views KPI, Creator Allocation, Agent Signals, Pushback Diff, Falsifiability, Approve & Holdout, Technical Analytics — instant top-scroll reset, no page reloads), **Light/Dark theme switcher**, restrained **GSAP motion** (`gsap.context()` respecting `prefers-reduced-motion`), and toggleable **Web Audio tactile switch sound** (`src/lib/sound.ts`).
- **Verification Results:**
  - `scripts/verify_part4.py`: `PASS` in both `rule_fallback` and live `normal` modes (`GET /health` -> `{"status":"ok","version":"v4","creators":402,"niches":7}`).
  - `scripts/verify_part5.py`: all `6/6` checks `PASS` (exit `0`).
  - `web-ui`: `npx tsc --noEmit`, `npm run lint`, and `npm run build` all exit `0` (`/` `72.2 kB`, First Load JS `175 kB`; verified clean prod SSR on `next start` and clean dev SSR on `next dev`, `HTTP 200`, zero runtime error markers).

---

## 6. Honest Limitations (Reality Boundary)

1. **Simulated fees:** `simulated_price_inr` uses a monotonic subscriber-tier formula, not live agency quotes.
2. **Whole-plan interval unvalidated:** Full Blind Holdout post-level 80% coverage landed at `77.57%` (`-0.43 pp` below 78% Gate 3); plan-level low-to-high bands are labeled *"not validated for a whole plan"*.
3. **Auditor blind spots:** Rule-based Auditor catches view spikes with low engagement (`72.73%`), but misses bot-comment distortion (`0.00%`) and gradual stealth inflation (`10.00%`).
4. **Post-hoc subscriber snapshot:** `subscriber_count_snapshot` (`2026-12-30`) is excluded from ML features, but feeds simulated pricing and Most-Followed ranking.
5. **Viral shocks & silence:** 3x+ viral spikes cannot be predicted pre-publish; silent creators score 0 views in holdout windows.
6. **Legacy optimizer cross-niche map:** Unmodified `backend/optimizer.py` applies weight `1.00` to `skincare_beauty`/`tech_gadgets` and default `0.40` to the 5 newer v4 niche keys when multiple niches are active together (noted transparently in API `plan_summary.niche_weight_note` and UI).
7. **New-unseen cohort & maturity caveats:** The standalone 18-creator unseen slice (`U001–U018`) covers high-frequency uploaders (`span_days` `2–55`), omits `fashion_lifestyle`, shares the `2026-10-29` to `2026-12-23` calendar window (zero creator/post overlap), and has wide bootstrap CIs (`n = 18` clusters). Post-`2026-12-23` uploads (`1,473` rows) are `<7d` immature on snapshot `2026-12-30` and are reported strictly as a separate diagnostic.

---

## 7. Reproducibility, Commands & Deployment

### One-Command v4 Metrics Summary
```bash
python eval/reproduce_v4_all.py
```

### Standalone Unseen Slice Evaluation (Non-Destructive)
```bash
# Re-run on untouched local .private_raw_cache/ 18-creator unseen slice
python eval/eval_v4_new_unseen.py --prepare-cache-unseen

# Run on any future freshly scraped zero-title unseen CSV slice (e.g., post-2026-12-30 matured 7d+)
python eval/eval_v4_new_unseen.py \
  --posts-csv path/to/new_posts_anonymized.csv \
  --creators-csv path/to/new_creators_anonymized.csv \
  --history-posts-csv data/posts_v4_anonymized.csv
```

### Verification Suites
```bash
python scripts/verify_part4.py
python scripts/verify_part5.py
```

### Run Locally
```bash
# Backend (Terminal 1, from repo root)
pip install -r requirements.txt
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000

# Frontend (Terminal 2)
cd web-ui
npm install
npm run dev
```

*(Note: stop `next dev` before running `next build` in `web-ui/`, or remove `.next/` afterwards, since both share the same `.next` build folder.)*

### Cloud Deployment Config
- **Render (Backend):** Build `pip install -r requirements.txt` · Start `uvicorn backend.app:app --host 0.0.0.0 --port $PORT` · Health check `/health` · Env: `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `CORS_ORIGINS=https://iit-guwhati.vercel.app`.
- **Vercel (Frontend):** Root directory `web-ui` · Env: `BACKEND_URL` (or `NEXT_PUBLIC_API_URL`) pointing to the Render service URL. `next.config.ts` rewrites `/health` and `/api/:path*` to the backend.

---

## 8. Key Repository Structure

```text
├── backend/
│   ├── app.py                        # FastAPI v4 API (/health, /api/bootstrap, /api/plan, /api/pushback, /api/reveal-future)
│   ├── optimizer.py                  # Exact MILP portfolio optimizer + shadow-price negotiation
│   └── numeric_verifier.py           # Deterministic 0-LLM-invented-numbers post-check guard
├── data/
│   ├── creators_v4_anonymized.csv    # 402 zero-title anonymized creators (C001–C402)
│   ├── posts_v4_anonymized.csv       # 66,920 zero-title mature posts
│   ├── features_v4_model_ready.csv   # 65,714 strictly causal feature-ready rows
│   ├── creators_v4_pricing_simulated.csv
│   ├── unseen_cache_creators_v4.csv  # 18 isolated unseen creators (U001–U018)
│   └── unseen_cache_posts_v4.csv     # 2,382 isolated unseen mature posts (UP000001–UP002382)
├── docs/
│   ├── Spend_It_Right_Report_v4.pdf  # 5-page technical report
│   └── DEMO_VIDEO_SCRIPT_2MIN.md     # 2-minute live demo script
├── eval/
│   ├── blind_holdout_lock.json       # SHA-256 lock (12,073 posts, 2026-10-29 to 2026-12-23)
│   ├── v4_part2_results.json         # Full blind holdout + 1,000-post Gemini baseline
│   ├── v4_part3_results.json         # Trend Scout + Auditor stress + 21-run portfolio backtest
│   ├── eval_v4_new_unseen.py         # Standalone non-destructive unseen evaluator + q_hat check
│   ├── v4_new_unseen_results.json    # 18-creator unseen slice + q_hat sweep + <7d diagnostic
│   ├── v4_new_unseen_predictions.csv # 2,328 causal predictions on unseen slice
│   └── reproduce_v4_all.py           # 1-command lock check & Part 2/3 summary
├── ml/
│   └── artifacts_v4/                 # Frozen LightGBM q10/q50/q90 + CQR + Trend/Auditor JSONs
├── scripts/
│   ├── build_features_v4.py          # Causal feature builder + leakage unit test
│   ├── verify_part4.py               # v4 backend, Hinglish, Guided Demo & verifier suite
│   └── verify_part5.py               # Full-repo privacy, deploy & build audit
└── web-ui/                           # Next.js 15 + TypeScript + Tailwind + GSAP + Web Audio workbench
```
