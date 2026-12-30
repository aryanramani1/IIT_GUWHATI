# Spend It Right — Controlled Variant Experiment & Fresh-Creator Validation

**Isolation:** Strictly inside `D:\spend-it-right\experiments\`. `git status --short` confirms **zero edits** to any other folder (`backend\`, `ml\`, `data\`, `scripts\`, `frontend\`, `web-ui\`, `eval\`).

**Holdout discipline:** Rows `>= 2026-10-25` were **never loaded** in Phase 1 or Phase 3.

---

## 1. Phase 1 — Variant Selection on Original 55 Creators (5 Pre-Cutoff Windows Only)

- **Windows:** `2026-06-05..2026-07-03`, `2026-07-03..2026-07-31`, `2026-07-31..2026-08-28`, `2026-08-28..2026-09-25`, `2026-09-25..2026-10-25`
- **Setup:** Strict pre-cutoff pool (`pre_cutoff_posts >= 3`, silent = `0` views), budgets **₹6L / ₹10L / ₹15L**, `cap = 40%`, max `2` posts/creator, identical simulated prices (`simulate_creator_price_inr(subs)`), refit strictly on pre-cutoff data.
- **Data loaded:** `2,857` posts across `55` creators (`max_post_date = 2026-10-24 18:38:01+00:00`, holdout **not loaded**).
- **Pre-registered variants (only these 4 tested):**
  - **A (`A_expected_mean`):** Replace `pred_views_q50` in objective with log-normal expected (mean) views `exp(log(q50) + 0.5 * sigma^2)`, where `sigma = clip((log(hi80) - log(lo80)) / (2 * 1.28155), 0.12, 1.45)`; `low80` unchanged; `risk_aversion = 0.35`.
  - **B (`B_blend_50_50`):** `blended = 0.5 * pred_views_q50 + 0.5 * pre_cutoff_median_views`; `low80`/`high80` scaled by `blended / q50`; `risk_aversion = 0.35`.
  - **C (`C_caps_only_no_mult`):** Keep Agent 2/3 flags and 1-post pilot caps via `backend.optimizer.resolve_agent_conflict(r)`; objective `u_i = (1 - 0.35) * q50 + 0.35 * low80` (no `trend_multiplier`, no `trust_factor`).
  - **D (`D_risk_zero`):** Unmodified `optimize_campaign(..., risk_aversion=0.0, max_budget_share=0.40)`.
- **Pre-registered selection rule:** Rank A/B/C/D by `(cutoff_wins_of_5, median_ratio_15, worst_ratio_15)` strictly on the 5 pre-cutoff windows.

### Phase 1 Results vs. Greedy Median Views/Price

| Variant | Cutoffs Won (/5) | Cutoff Med Ratio | Cutoff Worst Ratio | W / T / L (n=15) | Run Med Ratio | Run Mean Ratio | Run Worst Ratio (Case) | Phase 1 Bar? |
|---|---:|---:|---:|---:|---:|---:|---|---|
| **A — `A_expected_mean`** *(Winner)* | **2 / 5** | 0.9961× | **0.7669×** | 6 / 0 / 9 | 0.9917× | 1.0764× | 0.5415× (`2026-07-03`, 6L) | **FAIL** |
| **D — `D_risk_zero`** | 2 / 5 | 0.9961× | 0.7384× | 6 / 0 / 9 | 0.9917× | 1.0681× | 0.5415× (`2026-07-03`, 6L) | **FAIL** |
| **C — `C_caps_only_no_mult`** | 2 / 5 | 0.9961× | 0.7286× | 5 / 0 / 10 | 0.9863× | 1.0568× | 0.5415× (`2026-07-03`, 6L) | **FAIL** |
| **B — `B_blend_50_50`** | 1 / 5 | 0.9848× | 0.7767× | 5 / 0 / 10 | 0.9657× | 0.9911× | 0.5415× (`2026-07-03`, 6L) | **FAIL** |
| *Ref: current Full System (`q50`)* | *2 / 5* | *0.9961×* | *0.7134×* | *6 / 0 / 9* | *0.9917×* | *1.1394×* | *0.5415× (`2026-07-03`, 6L)* | *FAIL* |

- **Frozen winner saved to `experiments/frozen_winner.json` before Phase 2:** **`A_expected_mean`**.
- **Honest note:** None of A/B/C/D passed the bar on the original 55 creators (`2/5` cutoffs max, worst run `0.5415×`).

---

## 2. Phase 2 — Brand-New Creator Collection (Zero Overlap)

Collected via `experiments/phase2_collect_new_creators.py` using disjoint queries across the same 4 niches (`5K–8M` subs, `≥40` videos, `≥20` posts, `≥90d` span, `max_videos=75`, `age_days >= 7.0`), saved to `experiments/new_creators_anonymized.csv` and `experiments/new_posts_anonymized.csv`.

- Snapshot date (UTC): `2026-12-29`
- **New creators collected:** **`60`** (`N01..N60`: `15` each in `skincare_beauty`, `fitness_wellness`, `college_lifestyle`, `tech_gadgets`; tiers: `20` mid, `15` nano, `14` micro, `10` macro, `1` mega)
- **New posts:** **`4,360`** (`3,446` strictly before `2026-10-25`; range `2021-10-18` to `2026-12-21`)
- **Deduplication audit against `C01..C55`:** `5` overlapping candidates rejected during collection; **`0`** post-collection `(published_at, title)` overlap matches; **`0`** privacy name leaks.

---

## 3. Phase 3 — One-Shot Test of Frozen `A_expected_mean` on 60 New Creators

Run **once** (`experiments/phase3_eval_frozen_on_new.py`), zero tuning, zero re-selection, same 5 pre-cutoff windows (`max_date = 2026-10-24 14:21:42+00:00`), strict pre-cutoff pool (`silent = 0` views), budgets ₹6L / ₹10L / ₹15L, `cap = 40%`.

### Pass / Fail Verdict

| Criterion | Threshold | Cutoff-Level (`n = 5`) | Run-Level (`n = 15`) | Result |
|---|---|---:|---:|---|
| Beats Greedy in ≥ 4 of 5 cutoffs | `>= 4 / 5` | **3 / 5** | 9 / 15 runs (3 / 5 cutoffs) | **FAIL** |
| Median ratio vs Greedy | `>= 1.05×` | **1.2143×** | **1.2324×** | PASS |
| Worst ratio vs Greedy | `>= 0.85×` | **0.9248×** | **0.8605×** (`2026-07-31`, 6L) | PASS |
| **OVERALL VERDICT** | **All 3 required** | **FAIL** | **FAIL** | **FAIL** |

*(Informational context only — not used for selection: current Full System `q50` on the same 60 new creators scored `2 / 5` cutoffs, cutoff median `0.9272×`, cutoff worst `0.8808×`, `6 / 0 / 9` runs, run median `0.9574×`, run worst `0.8248×`.)*

### Per-Cutoff Total Views Across Budgets (₹6L + ₹10L + ₹15L)

| Cutoff Window | Greedy Total | `A_expected_mean` Total | Ratio | Beats Greedy? | Full Ref (`q50`) Total | Post CQR Cov | Post Width (`H/L`) | Log-MAE vs Med |
|---|---:|---:|---:|:---:|---:|---:|---:|---|
| `2026-06-05..2026-07-03` | 704,045 | 651,094 | **0.9248×** | NO | 620,111 (0.8808×) | 80.82% | 16.31× | 0.8393 vs 0.8869 |
| `2026-07-03..2026-07-31` | 723,428 | 878,483 | **1.2143×** | YES | 645,417 (0.8922×) | 81.25% | 20.27× | 0.9454 vs 1.1488 |
| `2026-07-31..2026-08-28` | 3,376,864 | 3,152,893 | **0.9337×** | NO | 3,130,989 (0.9272×) | 80.17% | 20.17× | 0.9571 vs 1.0326 |
| `2026-08-28..2026-09-25` | 3,160,664 | 4,976,844 | **1.5746×** | YES | 4,702,025 (1.4877×) | 81.57% | 17.21× | 0.9077 vs 0.9243 |
| `2026-09-25..2026-10-25` | 4,335,149 | 6,023,900 | **1.3895×** | YES | 5,509,015 (1.2708×) | 81.12% | 15.61× | 0.8763 vs 0.9016 |

### All 15 Run-Level Outcomes (`A_expected_mean` vs. Greedy)

| Cutoff | Budget | Greedy | `A_expected_mean` | Ratio | Full Ref (`q50`) |
|---|---:|---:|---:|---:|---:|
| `2026-06-05` | ₹6L | 177,997 | 185,112 | 1.0400× | 155,581 |
| `2026-06-05` | ₹10L | 204,795 | 185,080 | **0.9037×** | 183,628 |
| `2026-06-05` | ₹15L | 321,253 | 280,902 | **0.8744×** | 280,902 |
| `2026-07-03` | ₹6L | 194,672 | 193,633 | **0.9947×** | 193,633 |
| `2026-07-03` | ₹10L | 230,908 | 317,780 | 1.3762× | 204,876 |
| `2026-07-03` | ₹15L | 297,848 | 367,070 | 1.2324× | 246,908 |
| `2026-07-31` | ₹6L | 613,330 | 527,782 | **0.8605×** | 505,878 |
| `2026-07-31` | ₹10L | 1,117,478 | 1,049,216 | **0.9389×** | 1,049,216 |
| `2026-07-31` | ₹15L | 1,646,056 | 1,575,895 | **0.9574×** | 1,575,895 |
| `2026-08-28` | ₹6L | 758,586 | 1,235,390 | 1.6285× | 1,209,488 |
| `2026-08-28` | ₹10L | 1,077,349 | 1,585,406 | 1.4716× | 1,588,590 |
| `2026-08-28` | ₹15L | 1,324,729 | 2,156,048 | 1.6275× | 1,903,947 |
| `2026-09-25` | ₹6L | 1,055,635 | 1,634,808 | 1.5486× | 1,404,580 |
| `2026-09-25` | ₹10L | 1,446,653 | 1,893,993 | 1.3092× | 1,859,432 |
| `2026-09-25` | ₹15L | 1,832,861 | 2,495,099 | 1.3613× | 2,245,003 |

---

## 4. Remaining Limitations & Honest Interpretation

- **Verdict is `FAIL`** strictly because `A_expected_mean` won **`3/5` cutoffs** instead of the required **`>= 4/5`** (though it passed both median `>= 1.05` and worst `>= 0.85` on both cutoff-level and run-level aggregations).
- **Consistent directional signal:** Switching the objective from median (`q50`) to log-normal expected mean (`A_expected_mean`) improved over the current `Full System` (`q50`) on the 60 brand-new creators (`3/5` vs `2/5` cutoffs, `9/0/6` vs `6/0/9` runs, median `1.2324×` vs `0.9574×`, worst `0.8605×` vs `0.8248×`), **and** LightGBM + CQR beat Recent Median Log-MAE on **all 5/5 cutoffs** while hitting **`80.17%–81.57%`** coverage on completely unseen creators.
- **Snapshot & pricing caveats remain:** `new_creators_anonymized.csv` was collected on `2026-12-29` (cumulative lifetime stats, post-hoc `subscriber_count_snapshot` feeding simulated prices, `max_videos=75` recency skew).
- **Files created (strictly under `experiments\`):**
  - `phase1_select_winner.py`, `phase1_results.json`, `phase1_runs.csv`, `frozen_winner.json`
  - `phase2_collect_new_creators.py`, `new_creators_anonymized.csv`, `new_posts_anonymized.csv`, `new_collection_audit.json`
  - `phase3_eval_frozen_on_new.py`, `phase3_results.json`, `phase3_new_creators_runs.csv`, `REPORT.md`
