# 80% Portfolio Range Reliability Test

**Overall Strict Verdict: `FAIL`**
- **Original 55 creators (`set55`):** **`FAIL`** (`cov 70–90%`: **1/5** windows; lower mean interval score than naive: **5/5** windows; **both**: **1/5** windows, need ≥4/5).
- **Fresh 60 creators (`set60`):** **`FAIL`** (`cov 70–90%`: **2/5** windows; lower mean interval score than naive: **5/5** windows; **both**: **2/5** windows, need ≥4/5).

> **Note:** No parameters, seeds, thresholds, or band formulas were tuned after seeing results. The `2026-10-25` holdout was never loaded (`published_dt < 2026-10-25T00:00:00Z` hard-asserted).

---

## 1. Pre-Registered Test Design

- **Windows (5 pre-cutoff rolling windows):** `2026-06-05..07-03`, `2026-07-03..07-31`, `2026-07-31..08-28`, `2026-08-28..09-25`, `2026-09-25..10-25`.
- **Creator sets:**
  - `set55`: `data/creators_anonymized.csv` + `data/posts_anonymized.csv` (`2,857` pre-`2026-10-25` posts).
  - `set60`: `experiments/new_creators_anonymized.csv` + `experiments/new_posts_anonymized.csv` (`3,446` pre-`2026-10-25` posts).
- **Constraints:** Budgets `₹6L`, `₹10L`, `₹15L`; `max_budget_share = 40%`; `max_posts_per_creator = 2`; simulated prices `bf.simulate_creator_price_inr(subs)`; strict pre-cutoff pool (`pre_cutoff_posts >= 3`).
- **Portfolios per `(creator_set, window)`:** `206` total (`1,030` per creator set, `2,060` overall):
  - `3` **Greedy** (median views/price, 1 per budget)
  - `3` **Full system** (`optimize_campaign`, `risk_aversion=0.35`, 1 per budget)
  - `200` **distinct random feasible** portfolios (`67` at ₹6L, `67` at ₹10L, `66` at ₹15L; fixed seeds; mean budget utilization `99.4%–99.6%`).
- **Bands (`n_sims = 2000`):**
  - **Monte Carlo P10–P90 (`MC`):** `backend.optimizer.simulate_portfolio_monte_carlo(picks, n_sims=2000, rho_market=0.25, seed=42)` (repo default, unmodified).
  - **Naive bootstrap P10–P90 (`Naive`):** For each picked creator, resample `posts` view counts with replacement from strictly pre-cutoff posts, sum across picks over `2,000` draws (fixed seeds), take `[P10, P90]`.
- **Primary ground truth:** `y = sum(posts * median_actual_views_in_window(creator_id))`, scoring `0` for silent creators (exact repo convention).
- **Primary Interval Score (Winkler score, α = 0.20, lower is better):**
  `IS(l, u; y) = (u - l) + 10 * max(0, l - y) + 10 * max(0, y - u)`.
- **Fixed Pass Rule:** For **both** creator sets, at least **4 of 5** windows must have `70.0% <= MC coverage <= 90.0%` **AND** `MC mean IS < Naive mean IS`.

---

## 2. Per-Window Results

### Set 55 — Original 55 Creators (`C01..C55`, 206 portfolios/window)

| Window | Elig / Silent | MC Cov (L / H miss) | Naive Cov (L / H miss) | MC Width (med H/L) | Naive Width (med H/L) | MC Mean IS | Naive Mean IS | MC/Naive IS | Cov 70–90% | IS Win | Window |
|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|:---:|:---:|
| `2026-06-05..07-03` | 29 / 3 | 59.22% (26.7% / 14.1%) | 44.17% (48.1% / 7.8%) | 3,864,051 (5.89×) | 6,562,379 (6.03×) | 6,660,242 | 10,213,913 | 0.652× | No | Yes | **FAIL** |
| `2026-07-03..07-31` | 33 / 3 | 86.89% (13.1% / 0.0%) | 53.40% (46.6% / 0.0%) | 4,336,415 (6.13×) | 6,377,804 (5.90×) | 4,527,902 | 7,491,639 | 0.604× | Yes | Yes | **PASS** |
| `2026-07-31..08-28` | 36 / 2 | 93.20% (6.8% / 0.0%) | 48.54% (51.5% / 0.0%) | 3,258,690 (6.21×) | 5,757,320 (6.32×) | 3,356,902 | 7,691,052 | 0.437× | No | Yes | **FAIL** |
| `2026-08-28..09-25` | 45 / 6 | 93.69% (5.3% / 1.0%) | 55.83% (44.2% / 0.0%) | 3,209,460 (5.70×) | 5,030,238 (5.14×) | 3,252,932 | 6,787,704 | 0.479× | No | Yes | **FAIL** |
| `2026-09-25..10-25` | 55 / 4 | 98.06% (1.9% / 0.0%) | 57.28% (42.7% / 0.0%) | 3,382,047 (7.07×) | 5,231,963 (5.43×) | 3,387,467 | 6,369,237 | 0.532× | No | Yes | **FAIL** |
| **Pooled (n=1,030)** | — | **86.21%** (10.8% / 3.0%) | **51.84%** (46.6% / 1.6%) | **3,610,133 (6.13×)** | **5,791,941 (5.66×)** | **4,237,089** | **7,710,709** | **0.550×** | **1/5** | **5/5** | **FAIL (1/5)** |

### Set 60 — Fresh 60 Creators (`N01..N60`, 206 portfolios/window)

| Window | Elig / Silent | MC Cov (L / H miss) | Naive Cov (L / H miss) | MC Width (med H/L) | Naive Width (med H/L) | MC Mean IS | Naive Mean IS | MC/Naive IS | Cov 70–90% | IS Win | Window |
|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|:---:|:---:|
| `2026-06-05..07-03` | 37 / 13 | 43.20% (56.8% / 0.0%) | 6.80% (93.2% / 0.0%) | 1,701,443 (5.46×) | 3,459,636 (5.65×) | 2,730,568 | 7,785,794 | 0.351× | No | Yes | **FAIL** |
| `2026-07-03..07-31` | 38 / 13 | 65.05% (34.0% / 1.0%) | 33.01% (67.0% / 0.0%) | 1,304,580 (5.56×) | 2,650,115 (5.12×) | 1,845,304 | 5,716,930 | 0.323× | No | Yes | **FAIL** |
| `2026-07-31..08-28` | 47 / 11 | 86.41% (7.8% / 5.8%) | 43.69% (54.4% / 1.9%) | 1,820,183 (6.87×) | 2,873,940 (4.84×) | 2,120,641 | 4,721,838 | 0.449× | Yes | Yes | **PASS** |
| `2026-08-28..09-25` | 52 / 13 | 85.92% (14.1% / 0.0%) | 43.20% (56.8% / 0.0%) | 2,268,709 (6.69×) | 4,182,277 (5.32×) | 2,402,169 | 6,971,893 | 0.345× | Yes | Yes | **PASS** |
| `2026-09-25..10-25` | 60 / 13 | 97.09% (2.9% / 0.0%) | 65.53% (34.5% / 0.0%) | 1,904,923 (6.27×) | 3,606,526 (5.37×) | 1,945,855 | 4,838,388 | 0.402× | No | Yes | **FAIL** |
| **Pooled (n=1,030)** | — | **75.53%** (23.1% / 1.4%) | **38.45%** (61.2% / 0.4%) | **1,799,968 (6.18×)** | **3,354,499 (5.25×)** | **2,208,908** | **6,006,969** | **0.368×** | **2/5** | **5/5** | **FAIL (2/5)** |

*(Context only: pooled 1,030-portfolio coverage landed inside 70–90% on both sets — `86.21%` and `75.53%` — and MC beat naive on mean IS in 5/5 windows on both sets, as well as median IS and log-scale IS in 5/5 windows on both sets. Under the fixed per-window pass rule, however, **both sets FAIL** because per-window coverage is unstable.)*

---

## 3. Breakdown by Portfolio Type (Pooled Across All 5 Windows)

| Set | Portfolio Type | n | Silent % | MC Cov | Naive Cov | MC Med H/L | Naive Med H/L | MC Mean IS | Naive Mean IS | MC/Naive IS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `set55` | Greedy | 15 | 20.0% | 100.00% | 46.67% | 5.29× | 4.28× | 8,650,708 | 16,244,053 | 0.533× |
| `set55` | Full system | 15 | 20.0% | 93.33% | 60.00% | 5.43× | 4.14× | 9,153,875 | 10,762,602 | 0.851× |
| `set55` | Random | 1,000 | 66.5% | 85.90% | 51.80% | 6.15× | 5.73× | 4,097,133 | 7,536,930 | 0.544× |
| `set60` | Greedy | 15 | 93.3% | 46.67% | 0.00% | 6.04× | 3.37× | 6,357,835 | 20,911,225 | 0.304× |
| `set60` | Full system | 15 | 100.0% | 60.00% | 6.67% | 6.16× | 4.11× | 7,137,571 | 19,254,143 | 0.371× |
| `set60` | Random | 1,000 | 96.3% | 76.20% | 39.50% | 6.18× | 5.30× | 2,072,744 | 5,584,697 | 0.371× |

*(Note: on `set55` in `2026-06-05` and `2026-09-25`, Full system's `n=3` mean IS was slightly higher than naive: `7.69M` vs `6.14M` and `9.27M` vs `9.26M`.)*

---

## 4. Secondary Diagnostics (Non-Verdict)

| Diagnostic | `set55` | `set60` |
|---|---:|---:|
| Active-only subset (0 silent picks) | `n=359`: MC **89.69%** (L=6.1%, H=4.2%) vs Naive 65.74%; IS 4.34M vs 7.19M | `n=38`: MC **92.11%** (L=0.0%, H=7.9%) vs Naive 81.58%; IS 1.47M vs 3.04M |
| `first_k` realized-post ground truth | MC **74.95%** (IS 7.55M) vs Naive 58.74% (IS 9.35M) | MC **67.48%** (IS 8.06M) vs Naive 42.82% (IS 9.50M) |
| Median Winkler IS wins (out of 5 windows) | **5/5** (`3.28M` vs `6.58M` pooled) | **5/5** (`1.53M` vs `4.31M` pooled) |
| Log-scale `log1p` Winkler IS wins (out of 5) | **5/5** (`2.36` vs `3.62` pooled) | **5/5** (`3.10` vs `6.16` pooled) |
| Post-level CQR coverage across windows | `76.62%–82.04%` (`w=13.13–16.61×`) | `80.17%–81.57%` (`w=15.61–20.27×`) |
| Creator-level CQR coverage across windows | `88.24%–96.08%` (`w=12.73–15.35×`) | `80.00%–100.00%` (`w=16.40–20.38×`) |

---

## 5. Key Takeaways & Limitations

1. **Per-window reliability failed (`FAIL`) due to monotonic drift from under-coverage to over-coverage.** On both creator sets, MC coverage swung from severe under-coverage in `2026-06-05` (`59.2%` / `43.2%`) to heavy over-coverage in `2026-09-25` (`98.1%` / `97.1%`). An 80% nominal label cannot be trusted per campaign window.
2. **MC strongly outperformed the naive historical bootstrap on interval score (`5/5` windows on both sets, `0.55×` and `0.37×` lower mean IS).** The naive bootstrap produces far wider mean raw-view intervals (`5.79M` vs `3.61M` on `set55`; `3.35M` vs `1.80M` on `set60`) due to heavy-tailed old viral hits while simultaneously missing low on `46.6%–61.2%` of portfolios because it lacks recency anchoring.
3. **Silent creators drive most low-side misses, especially on `set60` and on top-picked strategies.** `65.15%` (`set55`) and `96.31%` (`set60`) of portfolios contained ≥1 creator who did not publish in the 28–30 day window (scoring `0`). On `set60`, Greedy covered only `46.7%` and Full system covered only `60.0%` (`naive`: `0.0%` and `6.7%`). On active-only portfolios, low-side misses collapsed (`6.1%` / `0.0%`).
4. **Even when every creator posts, bands are ~`6×` wide (`P90/P10`).** That is narrower than post-level CQR (`13×–20×`), but in calm windows (e.g. `2026-09-25`) it over-covers (`97%–98%`).
5. **Other caveats:** Prices are simulated (`bf.simulate_creator_price_inr`); `simulate_portfolio_monte_carlo` uses a fixed `rho_market=0.25`, `seed=42`, and log-normal `posts`-scaling without modeling creator silence probability; naive bootstrap draws `posts` independent historical videos whereas primary ground truth uses `posts * window_median`. In `set60` `2026-07-03`, `92/206` portfolios had `actual_first_k_views > mc_p90` (`65` exceeded `5M` views), driving `mc_mean_is_fk` (`29.6M`) above `naive_mean_is_fk` (`24.0M`).
6. **Artifacts:** [run_portfolio_range_test.py](run_portfolio_range_test.py), [portfolio_range_results.json](portfolio_range_results.json), [portfolio_range_per_window.csv](portfolio_range_per_window.csv), [portfolio_range_per_portfolio.csv](portfolio_range_per_portfolio.csv).
