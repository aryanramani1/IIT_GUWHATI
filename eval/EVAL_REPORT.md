# Spend It Right — Post-Fix Strict-Pool Evaluation & Leakage Report

**Scope:** Fixed pool-filter leakage in `backend\app.py` and (on **29 Dec 2026**) fixed one Trend Scout rule bug in `ml/build_agents_2_and_3.py` (see note below). Kept LightGBM (`ml/train_influencer_intel.py`, `ml/artifacts/*`) and `backend/optimizer.py` completely untouched.

> **29 Dec 2026 Trend Scout Bug-Fix Note:** This rule was fixed on **29 Dec 2026** after a wrong label was seen (`C09` received `smartphones_cameras` `"emerging"` `1.18×` because only 2 of 36 recent posts matched the word `"unboxing"` on handbag/jewellery posts). In `ml/build_agents_2_and_3.py`: (1) removed `"unboxing"` from `smartphones_cameras`, and (2) required at least `3` recent posts **AND** `10%` of recent posts to match a creator topic, falling back to multiplier `1.00` and label `"thin_signal"` when none qualifies. Rules were set once and not tuned after seeing results.

- Updated files: `backend/app.py` (pool filter fix), `ml/build_agents_2_and_3.py` (29 Dec Trend Scout rule fix)
- Evaluation script & outputs (all under `eval\`): `eval/run_evaluation.py`, `eval/evaluation_results.json`, `eval/base_comparison_runs.csv`, `eval/price_stress_runs.csv`, `eval/cqr_per_cutoff.csv`, `eval/EVAL_REPORT.md`
- Runtime: `61.2 s`

---

## 1. Pool Filter Leakage Fix (`backend\app.py`)

### Issues Found & Fixed
1. **`POST /api/reveal-future` oracle filter (`backend/app.py`, `bt_pool`):**
   - *Before:* `bt_pool = CREATORS_DF[CREATORS_DF["creator_id"].isin(ACTUAL_FUTURE_MAP.keys())]` — filtered the `Most-Followed` baseline pool using post-cutoff activity (only creators who posted after `2026-10-25`).
   - *After:* `bt_pool = CREATORS_DF[CREATORS_DF["pre_cutoff_posts"] >= 3].copy()` (uses strictly pre-cutoff post count) and scores silent creators with `ACTUAL_FUTURE_MAP.get(r["creator_id"], 0.0)`.
2. **Load-time pre-cutoff guard & future-column stripping (`backend/app.py`):**
   - Enforces `CREATORS_DF = CREATORS_DF[CREATORS_DF["pre_cutoff_posts"] >= 3]` on load and drops `test_window_posts` from `CREATORS_DF` so `/api/bootstrap` never exposes future-window post counts prior to reveal.
3. **Updated `reality_boundary` in `GET /api/bootstrap`:**
   - Explicitly records remaining `2026-12-28` snapshot limitations instead of claiming `"zero-leakage"`.
4. **Verified directly in Python (`eval/run_evaluation.py`):**
   - `bootstrap_total_creators = 55`, `bootstrap_exposes_test_window_posts = False`, `bootstrap_min_pre_cutoff_posts = 23`
   - `reveal_future_mf_actual_views = 329,427` (matches strict pre-cutoff pool `329,427`; `reveal_future_matches_strict_pool = True`)
   - `reality_boundary_count = 5`

### Remaining Leakage / Snapshot Caveats (NOT "Zero-Leakage")
1. **Late-dated `subscriber_count_snapshot` (`2026-12-28`, 7 days after holdout ends `2026-12-21`):** Excluded from ML `FEATURE_COLS`, **but** still feeds simulated prices (`round_5000(clip(5000 + 25 * subs^0.66, 15000, 950000))`), `Most-Followed` ranking, unpicked sorting in `build_full_response`, and original channel selection/survivorship (`5K–8M` subs, `≥40` videos, `≥20` posts, `≥90d` span in `scripts/collect_dataset.py`).
2. **Cumulative `2026-12-28` API snapshot metrics:** `views`, `likes`, `comments`, `likes_hidden`, `comments_disabled`, titles, and tags reflect lifetime `2026-12-28` state rather than fixed day-7 / day-30 post-publish snapshots. `max_videos=75` causes recency skew (25% of creators start on/after `2026-08-08`).
3. **Hardcoded `TEST_CUTOFF` globals in `ml/build_agents_2_and_3.py`:** Overridden in-memory inside `try/finally` during rolling refits without editing `ml\`.
4. **Simulated pricing:** No real agency fee quotes/invoices exist; dead-sub creators like `C25` (`1.67M` subs → `₹325K/post`, `2,843` pre-cutoff median views) structurally penalize `Most-Followed` at the `40%` cap.
5. **Holdout reuse risk:** `v2` iteration labels across `STEP 3–6` indicate design choices were iterated while inspecting the `2026-10-25` holdout.
6. **Plan-level `Raw LLM` future-knowledge caveat:** Saved `data/llm_baseline_response.json` (`claude`) was a plan-level campaign-selection prompt on `2026-10-25`, ₹10L, 40% cap, using only the 51 active holdout creators (omitting silent `C17`, `C21`, `C31`, `C33`). (For the separate post-level holdout forecasting baseline run with `gemini-3.5-flash-lite`, see Section 4.)
7. **Silent-creator evaluation in `POST /api/reveal-future`:** Creator rows with no future posts remain `actual_unseen_views: null, within_80_cqr: null` (compatible with existing `web-ui`), and `tot_actual` sums over evaluated picks while `Most-Followed` scores silent picks as `0`.

---

## 2. Clean Summary Table — Strict Pre-Cutoff Pool (`pre_cutoff_posts >= 3`, Silent = `0` Views)

### A. Strategy Comparisons (`cap = 40%`, budgets ₹6L / ₹10L / ₹15L, max 2 posts/creator, identical prices)

| Scenario | Split | Comparison | n | W / T / L | Median Lift | Worst-Case Ratio (Case) |
|---|---|---|---:|---:|---:|---|
| **Base** | Rolling (5 cutoffs) | Full vs Greedy Med Views/Price | 15 | **6 / 0 / 9** | **0.992× (-0.83%)** | **0.542×** (`2026-07-03`, 6L) |
| **Base** | Holdout (`2026-10-25`) | Full vs Greedy Med Views/Price | 3 | **3 / 0 / 0** | **1.200× (+20.01%)** | 1.139× (`2026-10-25`, 10L) |
| **Base** | All | Full vs Greedy Med Views/Price | 18 | **9 / 0 / 9** | **1.002× (+0.17%)** | **0.542×** (`2026-07-03`, 6L) |
| **Base** | Rolling (5 cutoffs) | Full vs Most-Followed | 15 | 15 / 0 / 0 | **3.721× (+272.05%)** | 1.662× (`2026-07-31`, 6L) |
| **Base** | Holdout (`2026-10-25`) | Full vs Most-Followed | 3 | 3 / 0 / 0 | **2.846× (+184.63%)** | 2.647× (`2026-10-25`, 15L) |
| **Base** | All | Full vs Most-Followed | 18 | 18 / 0 / 0 | **3.488× (+248.83%)** | 1.662× (`2026-07-31`, 6L) |
| **Base** | All | Greedy Med VPP vs Most-Followed | 18 | 18 / 0 / 0 | **3.884× (+288.44%)** | 1.676× (`2026-07-31`, 6L) |
| **Base** | Rolling (5 cutoffs) | Full vs ML+MILP (no A2/A3) | 15 | **3 / 6 / 6** | **1.000× (+0.00%)** | **0.754×** (`2026-07-31`, 6L) |
| **Base** | Holdout (`2026-10-25`) | Full vs ML+MILP (no A2/A3) | 3 | **1 / 0 / 2** | **0.997× (-0.25%)** | 0.996× (`2026-10-25`, 10L) |
| **Base** | All | Full vs ML+MILP (no A2/A3) | 18 | **4 / 6 / 8** | **1.000× (+0.00%)** | **0.754×** (`2026-07-31`, 6L) |
| **Base** | Rolling (5 cutoffs) | ML+MILP (no A2/A3) vs Greedy | 15 | 8 / 0 / 7 | **1.022× (+2.23%)** | 0.542× (`2026-07-03`, 6L) |
| **Base** | Holdout (`2026-10-25`) | ML+MILP (no A2/A3) vs Greedy | 3 | 3 / 0 / 0 | **1.190× (+18.97%)** | 1.143× (`2026-10-25`, 10L) |
| **Base** | Holdout 10L | Full vs Plan-Level Raw LLM (`claude`)* | 1 | 1 / 0 / 0 | **1.068× (+6.80%)** | 1.068× (`2026-10-25`, 10L) |
| **Base** | Rolling / 6L / 15L | Plan-Level Raw LLM (`claude`) | — | **NOT RUN** | — | No saved campaign-selection JSON (see Section 4 for post-level Gemini baseline) |
| **Cap 100%** | All | Full vs Most-Followed | 18 | 13 / 0 / 5 | **1.128× (+12.83%)** | **0.198×** (`2026-07-03`, 15L) |
| **Cap 100%** | All | Full vs Greedy Med Views/Price | 18 | 6 / 4 / 8 | **1.000× (+0.00%)** | **0.192×** (`2026-07-03`, 15L) |
| **Cap 100%** | All | Full vs ML+MILP (no A2/A3) | 18 | 2 / 9 / 7 | **1.000× (+0.00%)** | **0.292×** (`2026-07-03`, 15L) |
| **First-K Posts** | Rolling (5 cutoffs) | Full vs Greedy Med Views/Price | 15 | 7 / 0 / 8 | **0.972× (-2.76%)** | **0.375×** (`2026-07-03`, 6L) |
| **First-K Posts** | Holdout (`2026-10-25`) | Full vs Greedy Med Views/Price | 3 | 3 / 0 / 0 | **1.174× (+17.37%)** | 1.102× (`2026-10-25`, 6L) |

*\*Plan-level Raw LLM (`claude`) carries the future-knowledge caveat noted above (prompted only on the 51 active creators). See Section 4 for the post-level `gemini-3.5-flash-lite` holdout baseline (`1,084/1,084` posts).*

### B. Price Stress Tests (Strict Pre-Cutoff Pool, `cap = 40%`, Fixed Seeds, 396 Runs)

| Stress Scenario | Split | Comparison | n | W / T / L | Median Lift | Worst-Case Ratio (Case) |
|---|---|---|---:|---:|---:|---|
| `noise_pm20` (seeds `101..110`) | Rolling | Full vs Greedy | 150 | **56 / 0 / 94** | **0.980× (-2.02%)** | **0.325×** (`2026-07-03`, 15L, s=103) |
| `noise_pm20` (seeds `101..110`) | Holdout | Full vs Greedy | 30 | **29 / 0 / 1** | **1.128× (+12.84%)** | **0.985×** (`2026-10-25`, 15L, s=110) |
| `noise_pm20` (seeds `101..110`) | All | Full vs Greedy | 180 | **85 / 0 / 95** | **0.996× (-0.38%)** | **0.325×** (`2026-07-03`, 15L, s=103) |
| `noise_pm20` (seeds `101..110`) | All | Full vs Most-Followed | 180 | 179 / 0 / 1 | **3.104× (+210.44%)** | 0.402× (`2026-07-03`, 15L, s=103) |
| `noise_pm20` (seeds `101..110`) | All | Full vs ML+MILP (no A2/A3) | 180 | **42 / 56 / 82** | **1.000× (+0.00%)** | 0.353× (`2026-07-03`, 15L, s=103) |
| `noise_pm30` (seeds `201..210`) | Rolling | Full vs Greedy | 150 | **59 / 1 / 90** | **0.975× (-2.45%)** | **0.487×** (`2026-07-03`, 6L, s=210) |
| `noise_pm30` (seeds `201..210`) | Holdout | Full vs Greedy | 30 | 30 / 0 / 0 | **1.179× (+17.89%)** | 1.005× (`2026-10-25`, 10L, s=209) |
| `noise_pm30` (seeds `201..210`) | All | Full vs Greedy | 180 | **89 / 1 / 90** | **0.999× (-0.10%)** | **0.487×** (`2026-07-03`, 6L, s=210) |
| `noise_pm30` (seeds `201..210`) | All | Full vs Most-Followed | 180 | 179 / 0 / 1 | **3.333× (+233.27%)** | 0.840× (`2026-06-05`, 15L, s=207) |
| `noise_pm30` (seeds `201..210`) | All | Full vs ML+MILP (no A2/A3) | 180 | **34 / 55 / 91** | **0.997× (-0.35%)** | 0.640× (`2026-07-31`, 6L, s=203) |
| `size_bias_mega_tax` (`(s/med)^+0.20`) | Rolling | Full vs Greedy | 15 | **4 / 0 / 11** | **0.938× (-6.15%)** | **0.628×** (`2026-07-31`, 6L) |
| `size_bias_mega_tax` (`(s/med)^+0.20`) | Holdout | Full vs Greedy | 3 | 3 / 0 / 0 | **1.207× (+20.74%)** | 1.109× (`2026-10-25`, 15L) |
| `size_bias_mega_tax` (`(s/med)^+0.20`) | All | Full vs Most-Followed | 18 | 18 / 0 / 0 | **4.168× (+316.75%)** | 1.128× (`2026-06-05`, 10L) |
| `size_bias_mega_tax` (`(s/med)^+0.20`) | All | Full vs ML+MILP (no A2/A3) | 18 | **6 / 4 / 8** | **1.000× (+0.00%)** | 0.628× (`2026-07-31`, 6L) |
| `size_bias_small_premium` (`(s/med)^-0.20`) | Rolling | Full vs Greedy | 15 | **8 / 2 / 5** | **1.002× (+0.17%)** | **0.730×** (`2026-07-03`, 6L) |
| `size_bias_small_premium` (`(s/med)^-0.20`) | Holdout | Full vs Greedy | 3 | 3 / 0 / 0 | **1.175× (+17.46%)** | 1.067× (`2026-10-25`, 15L) |
| `size_bias_small_premium` (`(s/med)^-0.20`) | All | Full vs Most-Followed | 18 | 17 / 0 / 1 | **1.570× (+56.98%)** | 0.962× (`2026-06-05`, 15L) |
| `size_bias_small_premium` (`(s/med)^-0.20`) | All | Full vs ML+MILP (no A2/A3) | 18 | **3 / 8 / 7** | **1.000× (+0.00%)** | 0.833× (`2026-07-31`, 6L) |
| All stress scenarios | All | Plan-Level Raw LLM (`claude`) | — | **NOT RUN** | — | No saved perturbed-price JSON (see Section 4 for post-level Gemini baseline) |

### C. Full-Pool Post-Level CQR Coverage, Width & Log-MAE vs Recent Median

| Scope | Posts (`n`) | 80% CQR Cov | Median Width (`H/L`) | Model Log-MAE | Recent-Med Log-MAE | MdAPE (Model vs Med) | Within 2× |
|---|---:|---:|---:|---:|---:|---|---:|
| **Rolling Post-Level** (5 cutoffs) | 1,704 | **79.99%** | **14.93×** | **0.8662** | 0.9016 | 61.75% vs 64.23% | 52.1% |
| **Holdout Post-Level** (`2026-10-25`) | 1,084 | **80.72%** | **13.95×** | **0.8141** | 0.8576 | 59.36% vs 63.22% | 53.8% |
| **All Evaluated Post-Level** | **2,788** | **80.27%** | **14.58×** | **0.8460** | **0.8845** | **60.94% vs 63.83%** | **52.8%** |

*(Creator-level median-view CQR diagnostic: Rolling `n=180`, `91.11%` cov, `13.38×` ratio, Log-MAE `0.5738`; Holdout `n=51`, `94.12%` cov, `13.72×` ratio, Log-MAE `0.4235`; All `n=231`, `91.77%` cov, `13.54×` ratio, Log-MAE `0.5406`.)*

### D. Before vs After Pool-Filter Leakage Fix (`3` of `18` Rows Changed — All in `2026-06-05`)

| Cutoff & Budget | Most-Followed (Oracle → Strict) | Greedy (Oracle → Strict) | Full System (Oracle → Strict) |
|---|---:|---:|---:|
| `2026-06-05`, ₹6L | `3,126,681 → 338,080` | `1,813,600 → 1,512,857` | `3,384,114 → 3,172,742` |
| `2026-06-05`, ₹10L | `492,586 → 492,586` | `7,435,850 → 1,914,420` | `6,886,210 → 6,076,132` |
| `2026-06-05`, ₹15L | `3,643,586 → 882,870` | `8,142,222 → 7,709,137` | `8,040,466 → 7,160,039` |

All other 15 rows (including `2026-10-25` holdout) were unchanged because silent creators happened not to be selected by those strategies in those windows.

---

## 3. `NOT RUN` Items (Exact Reasons)

1. **Plan-level Raw LLM (`claude`) on rolling cutoffs (`2026-06-05` .. `2026-09-25`):** No saved plan-level campaign-selection JSON responses exist for those cutoffs. (A separate post-level holdout forecasting baseline with `gemini-3.5-flash-lite` was run on all `1,084` holdout posts; see Section 4.)
2. **Plan-level Raw LLM (`claude`) on ₹6L, ₹15L, `cap=100%`, strict pre-cutoff pool (unconditioned), and all price-stress scenarios:** `data/llm_baseline_response.json` (`claude`) was prompted strictly for `2026-10-25`, ₹10L, `40%` cap, `active_in_window` 51-creator pool, and unperturbed simulated prices. (See Section 4 for the post-level `gemini-3.5-flash-lite` holdout forecasting run.)
3. **Real historical invoice/agency quote backtest:** No real agency fee data exists in `data/`.
4. **Point-in-time historical subscriber counts & day-7/day-30 post views:** YouTube Data API snapshot was collected once on `2026-12-28`.

---

## 4. Holdout Post-Level LLM Baseline (`eval/run_llm_post_baseline.py`)

**Setup (frozen before running, single run, no prompt changes after seeing results):**
- **Model:** `gemini-3.5-flash-lite`
- **Run date (UTC):** `2026-12-29T08:21:17Z`
- **Posts evaluated:** All `1,084` unseen holdout posts (`2026-10-25` to `2026-12-21`), shuffled deterministically with seed `42` into `55` batches of `20` (last batch `4`), `temperature=0.0`, `responseMimeType="application/json"`.
- **Frozen inputs & raw logs:**
  - Prompt: `eval/llm_post_baseline_prompt.txt` (`sha256: d9f9bf0bec86...`)
  - Post list (no actuals): `eval/llm_post_baseline_posts.csv` (`sha256: e3a3be3b878e...`)
  - Raw API replies (`55` batches, `117,487` bytes): `eval/llm_post_baseline_raw.jsonl`
  - Matched predictions CSV: `eval/llm_post_baseline_predictions.csv`
  - Summary JSON: `eval/llm_post_baseline_results.json`
- **Information parity & leakage check:** Sent only the exact `36` pre-publish features in `FEATURE_COLS` (plus exact 1-to-1 `expm1` inverses for the 3 `log1p` features: `log_duration`, `same_type_anchor_log`, `overall_ewma_log`). Never sent `actual_views`, `actual_likes`, `actual_comments`, `target_*`, `baseline_recent_*`, `pred_views_*`, `post_id`, or `creator_id`. Automated leakage check passed before every batch.
- **Call reliability:** Attempted `1,084`, valid `1,084`, **failed `0`** (`0` failed batches, HTTP `200` on all `55/55` batches). `1,083/1,084` replies satisfied `low80 <= pred_views <= high80` (raw values kept unmodified).

### Results on Exact Same Holdout Posts (`n = 1,084`)

| Method | `n` | Log-MAE | MdAPE | Within 2× | 80% Coverage | Median H/L Width |
|---|---:|---:|---:|---:|---:|---:|
| **LightGBM + CQR Model** | 1,084 | **0.8141** | **59.36%** | **53.8%** | **80.72%** | 13.95× |
| **Recent Average (10)** | 1,084 | 1.0789 | 90.44% | 43.5% | N/A (point) | — |
| **Recent Median (10)** | 1,084 | 0.8576 | 63.22% | 52.3% | N/A (point) | — |
| **Gemini (`gemini-3.5-flash-lite`)** | 1,084 | 0.8546 | 63.31% | 52.5% | 65.31% | 6.43× |

- **Takeaway:** On the exact same `1,084` holdout posts, the LightGBM + CQR model outperformed `gemini-3.5-flash-lite` on Log-MAE (`0.8141` vs `0.8546`), MdAPE (`59.36%` vs `63.31%`), Within 2× (`53.8%` vs `52.5%`), and 80% interval coverage (`80.72%` vs `65.31%`). Gemini beat the recent 10-post average sharply and roughly tied the recent 10-post median (`0.8546` vs `0.8576` Log-MAE; `63.31%` vs `63.22%` MdAPE). Its predicted 80% ranges were narrower (`6.43×` vs `13.95×`) and under-covered by `14.69` percentage points (`222` actuals below `low80`, `154` above `high80`).
- **Context caveat:** Gemini ran zero-shot on tabular pre-publish stats without fine-tuning on the training split, whereas LightGBM was trained on this dataset's pre-cutoff `train` split and calibrated on `calib`. The portfolio-level `Raw LLM (claude)` result in Section 2 remains a separate saved campaign-selection artifact (different task and prompt).

### Paired Cluster Bootstrap by Creator (`eval/run_paired_bootstrap.py`)

- **Method:** Saved predictions only (`eval/llm_post_baseline_predictions.csv`), paired cluster bootstrap by `creator_id` (`51` active holdout creators, `1,084` posts, `10,000` draws, seed `42`, Winkler interval score `α = 0.20`).
- **Batching caveat:** Gemini saw **`20` posts per API call** (shuffled with seed `42`; last batch had `4` posts).
- **Saved output:** `eval/paired_bootstrap_results.json`.

| Comparison (`model - other`) | Metric | Obs Diff | 95% CI | Model Better % | Excludes 0 |
|---|---|---:|---|---:|---|
| Model vs Gemini | Log-MAE *(lower better)* | **-0.0404** | `[-0.0558, -0.0262]` | 100.00% | Yes |
| Model vs Gemini | Within 2× (pp) *(higher better)* | +1.29 | `[-0.92, +3.52]` | 86.44% | No |
| Model vs Gemini | 80% Interval Score, `log1p` *(lower better)* | **-0.3244** | `[-0.4672, -0.1765]` | 100.00% | Yes |
| Model vs Gemini | 80% Interval Score, raw views *(lower better)* | +63,242 | `[-7,264, +161,026]` | 4.22% | No |
| Model vs Recent Median | Log-MAE *(lower better)* | **-0.0435** | `[-0.0731, -0.0155]` | 99.94% | Yes |
| Model vs Recent Median | Within 2× (pp) *(higher better)* | +1.48 | `[-1.61, +4.70]` | 80.59% | No |

Observed levels: Model (`log-MAE 0.8141`, `within-2x 53.78%`, `IS_log1p 3.9277`, `IS_raw 988,311`), Gemini (`log-MAE 0.8546`, `within-2x 52.49%`, `IS_log1p 4.2521`, `IS_raw 925,070`), Recent Median (`log-MAE 0.8576`, `within-2x 52.31%`, no interval).
