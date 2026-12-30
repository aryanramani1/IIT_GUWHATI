# Spend It Right — Quant Influencer Decision Engine

A creator-campaign allocation prototype combining LightGBM quantile forecasting + Conformalized Quantile Regression (CQR), rule-based trend and audit signals, exact Mixed-Integer Linear Programming (MILP) optimization (`scipy.optimize.milp`), 2,000-draw Monte Carlo simulation, and two UI clients: a legacy static dashboard (`frontend/`) and a Next.js App Router dashboard (`web-ui/`).

> All reported benchmark metrics in this README, `web-ui/`, and `frontend/` come strictly from [`eval/EVAL_REPORT.md`](eval/EVAL_REPORT.md).

---

## System Design

```mermaid
flowchart TD
    A["YouTube Data API v3 (2026-12-28 snapshot)"] --> B["Anonymization & Pre-Cutoff Features (scripts/)"]
    B --> C["LightGBM Quantile + CQR Forecaster (ml/)"]
    B --> D["Trend Scout & Campaign Auditor (ml/)"]
    C --> E["Exact MILP Optimizer & Counterfactual Engine (backend/optimizer.py)"]
    D --> E
    U["Manager Goal / Pushback"] --> F["FastAPI Intent Layer (backend/app.py)"]
    F -->|"Structured JSON only (no LLM numbers)"| G["Gemini API (optional)"]
    F -->|"Visible backup rules fallback"| H["Deterministic Rule Parser"]
    G --> E
    H --> E
    E --> I["Plain-Language Plan, Override Confirmation & Technical Details (web-ui/ + frontend/)"]
    E --> J["Independent Evaluation Suite (eval/)"]
```

---

## Data Source

- **Source:** Public channel and video metadata collected via YouTube Data API v3 (`scripts/collect_dataset.py`).
- **Snapshot date:** `2026-12-28` (single point-in-time snapshot; cumulative lifetime counts).
- **Scale:** `55` anonymized creators (`C01`–`C55`) across `4` niches (`fitness_wellness`: 16, `college_lifestyle`: 15, `skincare_beauty`: 13, `tech_gadgets`: 11) and `5` subscriber tiers (`mid`: 18, `macro`: 13, `mega`: 9, `micro`: 8, `nano`: 7).
- **Posts:** `3,941` anonymized posts spanning `2021-03-15` to `2026-12-21` (`2,087` Shorts, `419` sponsored signals).
- **Temporal splits** (`data/split_metadata.json`, cutoff `2026-10-24T23:59:59Z`): `train` = `1,738`, `calib` = `954`, `test` (unseen holdout) = `1,084` (`51` active creators; `4` silent).
- **Pricing:** Simulated (not real agency quotes): `round_5000(clip(5000 + 25 * subs^0.66, 15000, 950000))`.
- **Privacy:** Channel names, handles, IDs, and URLs are replaced with synthetic IDs (`C01`–`C55`) and `[CREATOR]` / `@handle` / `[LINK]` tokens in anonymized datasets.

---

## Repository Layout

| Path | Purpose |
|---|---|
| `backend/app.py` | FastAPI server serving `/api/bootstrap`, `/api/plan`, `/api/pushback`, `/api/reveal-future`, and `frontend/` static assets |
| `backend/optimizer.py` | Exact MILP optimizer, counterfactual "Why not?" analysis, shadow-price break-even negotiation, 7-point Pareto frontier, and Monte Carlo simulation |
| `ml/` | LightGBM quantile training, CQR calibration, Trend Scout & Campaign Auditor builders, and baseline/audit scripts |
| `scripts/` | Dataset collection (`collect_dataset.py`) and feature engineering (`build_features.py`) |
| `data/` | Anonymized post/creator CSVs, simulated pricing table, trained LightGBM artifacts (`ml/artifacts/`), and historical metadata |
| `frontend/` | Lightweight static HTML/CSS/JS frontend served directly by FastAPI at `/` |
| `web-ui/` | Next.js (App Router) + React + TypeScript + Tailwind CSS + GSAP frontend proxying `/api/*` to FastAPI |
| `eval/` | Independent rolling backtest, ablations, price stress tests, and `EVAL_REPORT.md` |

---

## Quick Start

### 1. Python Backend (`http://127.0.0.1:8000`)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

- Legacy static UI is served directly at `http://127.0.0.1:8000/`.
- Optional `.env` keys (never committed): `YOUTUBE_API_KEY` (only needed to re-run `scripts/collect_dataset.py`), `GEMINI_API_KEY` (optional structured-intent parser for goals/pushback; falls back visibly to deterministic rules when unset or failing), `GEMINI_MODEL` (defaults to `gemini-3.5-flash-lite`).

### 2. Next.js Frontend (`http://localhost:3000`)

```powershell
cd web-ui
npm install
npm run dev
```

Verify TypeScript, lint, and production build inside `web-ui/`:

```powershell
npx tsc --noEmit
npm run lint
npm run build
```

`/api/*` requests proxy to `http://127.0.0.1:8000` (override with `BACKEND_URL`).

### 3. Re-Run Independent Evaluation

```powershell
python eval/run_evaluation.py
```

Writes `eval/evaluation_results.json`, `eval/base_comparison_runs.csv`, `eval/price_stress_runs.csv`, and `eval/cqr_per_cutoff.csv`.

---

## Evaluation Summary (Source: `eval/EVAL_REPORT.md`)

Strict pre-cutoff candidate pool (`pre_cutoff_posts >= 3`; silent future creators score `0` views). Budgets: **₹6L / ₹10L / ₹15L**, primary cap **40%**, max **2 posts/creator**, identical simulated prices across strategies.

### Strategy Comparisons (`cap = 40%`, unless noted)

| Scenario | Split | Comparison | n | W / T / L | Median Lift | Worst-Case Ratio |
|---|---|---|---:|---:|---:|---|
| Base | Rolling (5 cutoffs) | Full vs Greedy Med Views/Price | 15 | 6 / 0 / 9 | 0.992× (-0.83%) | 0.542× (`2026-07-03`, 6L) |
| Base | Holdout (`2026-10-25`) | Full vs Greedy Med Views/Price | 3 | 3 / 0 / 0 | 1.200× (+20.01%) | 1.139× (`2026-10-25`, 10L) |
| Base | All | Full vs Greedy Med Views/Price | 18 | 9 / 0 / 9 | 1.002× (+0.17%) | 0.542× (`2026-07-03`, 6L) |
| Base | Rolling (5 cutoffs) | Full vs Most-Followed | 15 | 15 / 0 / 0 | 3.721× (+272.05%) | 1.662× (`2026-07-31`, 6L) |
| Base | Holdout (`2026-10-25`) | Full vs Most-Followed | 3 | 3 / 0 / 0 | 2.846× (+184.63%) | 2.647× (`2026-10-25`, 15L) |
| Base | All | Full vs Most-Followed | 18 | 18 / 0 / 0 | 3.488× (+248.83%) | 1.662× (`2026-07-31`, 6L) |
| Base | All | Greedy Med VPP vs Most-Followed | 18 | 18 / 0 / 0 | 3.884× (+288.44%) | 1.676× (`2026-07-31`, 6L) |
| Base | Rolling (5 cutoffs) | Full vs ML+MILP (no A2/A3) | 15 | 3 / 6 / 6 | 1.000× (+0.00%) | 0.754× (`2026-07-31`, 6L) |
| Base | Holdout (`2026-10-25`) | Full vs ML+MILP (no A2/A3) | 3 | 1 / 0 / 2 | 0.997× (-0.25%) | 0.996× (`2026-10-25`, 10L) |
| Base | All | Full vs ML+MILP (no A2/A3) | 18 | 4 / 6 / 8 | 1.000× (+0.00%) | 0.754× (`2026-07-31`, 6L) |
| Base | Rolling (5 cutoffs) | ML+MILP (no A2/A3) vs Greedy | 15 | 8 / 0 / 7 | 1.022× (+2.23%) | 0.542× (`2026-07-03`, 6L) |
| Base | Holdout (`2026-10-25`) | ML+MILP (no A2/A3) vs Greedy | 3 | 3 / 0 / 0 | 1.190× (+18.97%) | 1.143× (`2026-10-25`, 10L) |
| Base | Holdout 10L | Full vs Raw LLM (`claude`)* | 1 | 1 / 0 / 0 | 1.068× (+6.80%) | 1.068× (`2026-10-25`, 10L) |
| Base | Rolling / 6L / 15L | Full vs Raw LLM (`claude`)* | — | No saved JSON | — | Campaign-selection JSON exists for Holdout 10L only |
| Cap 100% | All | Full vs Most-Followed | 18 | 13 / 0 / 5 | 1.128× (+12.83%) | 0.198× (`2026-07-03`, 15L) |
| Cap 100% | All | Full vs Greedy Med Views/Price | 18 | 6 / 4 / 8 | 1.000× (+0.00%) | 0.192× (`2026-07-03`, 15L) |
| Cap 100% | All | Full vs ML+MILP (no A2/A3) | 18 | 2 / 9 / 7 | 1.000× (+0.00%) | 0.292× (`2026-07-03`, 15L) |
| First-K Posts | Rolling (5 cutoffs) | Full vs Greedy Med Views/Price | 15 | 7 / 0 / 8 | 0.972× (-2.76%) | 0.375× (`2026-07-03`, 6L) |
| First-K Posts | Holdout (`2026-10-25`) | Full vs Greedy Med Views/Price | 3 | 3 / 0 / 0 | 1.174× (+17.37%) | 1.102× (`2026-10-25`, 6L) |

*\*Future-knowledge caveat: saved `data/llm_baseline_response.json` (`claude`) was prompted on only the 51 active holdout creators (omitting silent `C17`, `C21`, `C31`, `C33`).*

### Price Stress Tests (`cap = 40%`, fixed seeds, 396 runs)

| Stress Scenario | Split | Comparison | n | W / T / L | Median Lift | Worst-Case Ratio |
|---|---|---|---:|---:|---:|---|
| `noise_pm20` (`101..110`) | Rolling | Full vs Greedy | 150 | 56 / 0 / 94 | 0.980× (-2.02%) | 0.325× (`2026-07-03`, 15L, s=103) |
| `noise_pm20` (`101..110`) | Holdout | Full vs Greedy | 30 | 29 / 0 / 1 | 1.128× (+12.84%) | 0.985× (`2026-10-25`, 15L, s=110) |
| `noise_pm20` (`101..110`) | All | Full vs ML+MILP (no A2/A3) | 180 | 42 / 56 / 82 | 1.000× (+0.00%) | 0.353× (`2026-07-03`, 15L, s=103) |
| `noise_pm30` (`201..210`) | Rolling | Full vs Greedy | 150 | 59 / 1 / 90 | 0.975× (-2.45%) | 0.487× (`2026-07-03`, 6L, s=210) |
| `noise_pm30` (`201..210`) | Holdout | Full vs Greedy | 30 | 30 / 0 / 0 | 1.179× (+17.89%) | 1.005× (`2026-10-25`, 10L, s=209) |
| `noise_pm30` (`201..210`) | All | Full vs ML+MILP (no A2/A3) | 180 | 34 / 55 / 91 | 0.997× (-0.35%) | 0.640× (`2026-07-31`, 6L, s=203) |
| `size_bias_mega_tax` (`+0.20`) | Rolling | Full vs Greedy | 15 | 4 / 0 / 11 | 0.938× (-6.15%) | 0.628× (`2026-07-31`, 6L) |
| `size_bias_mega_tax` (`+0.20`) | Holdout | Full vs Greedy | 3 | 3 / 0 / 0 | 1.207× (+20.74%) | 1.109× (`2026-10-25`, 15L) |
| `size_bias_small_premium` (`-0.20`) | Rolling | Full vs Greedy | 15 | 8 / 2 / 5 | 1.002× (+0.17%) | 0.730× (`2026-07-03`, 6L) |
| `size_bias_small_premium` (`-0.20`) | Holdout | Full vs Greedy | 3 | 3 / 0 / 0 | 1.175× (+17.46%) | 1.067× (`2026-10-25`, 15L) |

Campaign-selection `Raw LLM (claude)` on stress scenarios has no saved perturbed-price JSON. (For live post-level Gemini forecasting on all 1,084 holdout posts, see below.)

### Full-Pool Post-Level CQR Coverage, Width & Log-MAE

| Scope | Posts (`n`) | 80% CQR Cov | Median Width (`H/L`) | Model Log-MAE | Recent-Med Log-MAE | MdAPE (Model vs Med) | Within 2× |
|---|---:|---:|---:|---:|---:|---|---:|
| Rolling (5 cutoffs) | 1,704 | 79.99% | 14.93× | 0.8662 | 0.9016 | 61.75% vs 64.23% | 52.1% |
| Holdout (`2026-10-25`) | 1,084 | 80.72% | 13.95× | 0.8141 | 0.8576 | 59.36% vs 63.22% | 53.8% |
| All Evaluated | 2,788 | 80.27% | 14.58× | 0.8460 | 0.8845 | 60.94% vs 63.83% | 52.8% |

### Holdout Post-Level LLM Baseline (`eval/run_llm_post_baseline.py`)

Model: `gemini-3.5-flash-lite` · Run date: `2026-12-29T08:21:17Z` · Single run, frozen prompt & post list, `0` failed calls (`1,084/1,084` valid, exact same 36 pre-publish model features + 3 `expm1` inverses, zero actual views sent).

| Method | `n` | Log-MAE | MdAPE | Within 2× | 80% Coverage | Median H/L Width |
|---|---:|---:|---:|---:|---:|---:|
| LightGBM + CQR Model | 1,084 | **0.8141** | **59.36%** | **53.8%** | **80.72%** | 13.95× |
| Recent Average (10) | 1,084 | 1.0789 | 90.44% | 43.5% | N/A (point) | — |
| Recent Median (10) | 1,084 | 0.8576 | 63.22% | 52.3% | N/A (point) | — |
| Gemini (`gemini-3.5-flash-lite`) | 1,084 | 0.8546 | 63.31% | 52.5% | 65.31% | 6.43× |

### Paired Cluster Bootstrap by Creator (`10,000` draws, seed `42`, `n = 1,084` posts across `51` creators)

Saved predictions only (`eval/run_paired_bootstrap.py`, `eval/paired_bootstrap_results.json`). **Note:** Gemini saw **`20` posts per API call** (shuffled with seed `42`; last batch had `4` posts).

| Comparison (`model - other`) | Metric | Obs Diff | 95% CI | Model Better % | Excludes 0 |
|---|---|---:|---|---:|---|
| Model vs Gemini | Log-MAE *(lower better)* | **-0.0404** | `[-0.0558, -0.0262]` | 100.00% | Yes |
| Model vs Gemini | Within 2× (pp) *(higher better)* | +1.29 | `[-0.92, +3.52]` | 86.44% | No |
| Model vs Gemini | 80% Interval Score, `log1p` *(lower better)* | **-0.3244** | `[-0.4672, -0.1765]` | 100.00% | Yes |
| Model vs Gemini | 80% Interval Score, raw views *(lower better)* | +63,242 | `[-7,264, +161,026]` | 4.22% | No |
| Model vs Recent Median | Log-MAE *(lower better)* | **-0.0435** | `[-0.0731, -0.0155]` | 99.94% | Yes |
| Model vs Recent Median | Within 2× (pp) *(higher better)* | +1.48 | `[-1.61, +4.70]` | 80.59% | No |

### Known Limitations

- **Simulated pricing:** Prices follow `round_5000(clip(5000 + 25 * subs^0.66, 15000, 950000))` — no real agency quotes or invoices exist. Low-view, high-subscriber creators (e.g., `C25`: `1.67M` subs, `₹325K/post`, `2,843` pre-cutoff median views) heavily penalize Most-Followed at the 40% cap.
- **Snapshot limitations:** `subscriber_count_snapshot` (`2026-12-28`, post-holdout) feeds simulated pricing, Most-Followed ranking, unpicked sorting, and initial channel selection/survivorship. `views`, `likes`, `comments`, `likes_hidden`, `comments_disabled`, titles, and tags reflect cumulative `2026-12-28` state rather than fixed day-7 / day-30 post-publish snapshots. `max_videos=75` introduces recency skew.
- **Agents 2 & 3 on raw views:** In `eval/EVAL_REPORT.md`, adding Trend Scout and Campaign Auditor did not improve raw realized view yield over ML+MILP alone (`4/6/8` overall, `1.000×` median, worst `0.754×`).
- **Holdout reuse risk:** `v2` labels in `ml/` and `scripts/` indicate pipeline design iterated while inspecting the `2026-10-25` holdout.
- **Portfolio-level `Raw LLM (claude)` scope:** Saved campaign-selection JSON exists only for `2026-10-25`, ₹10L, `40%` cap (51 active creators). Post-level holdout forecasting with `gemini-3.5-flash-lite` has now been run on all `1,084` holdout posts (see above); rolling/stress portfolio-level LLM selection runs have no saved JSON.
- **Unavailable historical data:** Point-in-time historical subscriber counts, day-7/day-30 post views, and real agency invoices are unavailable in `data/`.
