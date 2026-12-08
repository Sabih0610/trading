# Kronos-small evaluation (2026-12)

## Pre-registered protocol (written 2026-12-06 before any test-window forecast was run)

This section was written and saved before any forecast inside the test window was generated or looked at.
Results are appended below it; this section is not edited afterwards (any deviation is listed separately
under "Deviations").

- **Model:** Kronos-small (`NeoQuasar/Kronos-small`, revision `901c26c1332695a2a8f243eb2f37243a37bea320`)
  with `NeoQuasar/Kronos-Tokenizer-base` (revision `0e0117387f39004a9016484a186a908917e22426`), code from
  `shiyu-coder/Kronos` commit `67b630e67f6a18c9e9be918d9b4337c960db1e9a`. CPU only.
- **Data:** Binance Vision spot klines (trade prices) from the private data root, the generation named by
  each per-year manifest in `F:\trading-data\data\manifests\binance_vision\...` (file SHA-256 checked
  against the manifest before use). Only 2023–2024 files are read; nothing from 2025 or later.
- **Assets:** BTCUSDT, ETHUSDT, SOLUSDT, PAXGUSDT.
- **Frequencies:** daily (UTC day, built from the six 4h bars of that day; a day is used only if all six
  4h bars are present) and 4h.
- **Test window:** every target bar must lie in 2024-07-01 00:00 UTC – 2024-12-31 23:59 UTC. Context may
  reach back before July.
- **Forecast origins:** daily: every UTC day whose close is the origin (context ends with that day's
  completed bar), from 2024-06-30 to 2024-12-30. 4h: every 6th 4h bar, i.e. the origin is the 4h bar
  ending at 00:00 UTC, so each forecast covers the next full UTC day.
- **Context:** the last 400 bars ending at the origin (PAXG daily: see the data-availability note below).
- **Horizons:** daily h=1 and h=5; 4h h=6. Daily h=1 is taken as step 1 of the h=5 autoregressive
  generation (identically distributed to a separate h=1 run). Daily h=5 is scored only for origins whose
  5th target day is on or before 2024-12-31.
- **Kronos settings:** `KronosPredictor(max_context=512)`, T=1.0, top_p=0.9, top_k=0, 20 samples per origin.
  The 20 samples are drawn as 20 independent paths through the official `predict_batch` API (20 copies of
  the same context, sample_count=1 each), because the official `sample_count` averages paths internally
  and does not expose them. Point forecast = log(mean of the 20 sampled closes at step h / last close).
  P(up) = fraction of the 20 sampled closes at step h above the last close. Random seed fixed
  (`torch.manual_seed(20261206)` at the start of each asset/frequency run; deterministic order).
- **Baselines:** (a) random walk: forecast log return 0, P(up)=0.5, hit rate defined as 50% (no direction);
  (b) drift: h × trailing 60-bar mean log return (sign gives direction); (c) momentum: sign of the 20-bar
  log return (direction only, no point forecast). An extra reference row "always up" (base rate of up
  moves) is reported for information only; it is not part of the decision rule.
- **Metrics (per asset × frequency × horizon):** directional hit rate on the realised log return
  (sign of point forecast vs sign of actual), Wilson 95% CI; observations with an actual return of exactly
  0 are excluded from hit rates (count reported). MAE of the log-return forecast divided by the random-walk
  MAE (ratio < 1 = better; also for drift). Brier score of P(up) vs 0.25 (constant 0.5). Veto test: long
  signal = 20-bar momentum > 0 (proxy for "a long would be taken"; also reported for "every day long");
  compare mean next-h log return of all signalled longs vs signalled longs kept after vetoing when
  P(up) < 0.45, with the number vetoed, the mean return of the vetoed set, and a moving-block bootstrap
  95% CI (block length 10 origins, 5000 resamples) on the difference (kept minus all). Pooled results
  across the four assets are also reported (note: BTC/ETH/SOL are strongly correlated, so pooled CIs
  overstate the effective sample size; h=5 targets overlap, so hit-rate CIs for h=5 are too narrow).
- **Power:** about 180 daily origins per asset gives a hit-rate CI of about ±7 percentage points; pooled
  over four assets about ±3.6 pp (optimistic because of correlation). Small edges cannot be detected.
- **Decision rule (pre-registered):** Kronos "clearly helps" only if, on daily h=1 or daily h=5, on at
  least 3 of 4 assets it has a hit rate above ALL three baselines AND an MAE ratio < 1, AND the pooled
  (four-asset) hit-rate Wilson 95% CI lower bound is above 50%. Otherwise the verdict is
  "not shown to help; do not integrate". 4h results are reported but do not enter the rule.
- **Sensitivity:** none planned. If one is run it will be clearly labelled secondary and cannot change
  the verdict.
- **PAXG daily data availability:** the PAXG dataset starts in December 2023, so at the first daily
  origins fewer than 400 daily bars exist (about 210 on 2024-06-30, rising to about 395 by 2024-12-30).
  PAXG daily uses all available daily bars up to 400. This is a data limit, not a choice made after
  seeing results.
- **Smoke test:** the pipeline is checked once on a single pre-window origin (2024-03, inside Kronos's
  likely training period) for errors and timing only; that output is not used for any result.


## Deviations

- **The first run (local CPU) was stopped by the owner on 2026-12-07** before it finished: only BTC daily and
  BTC/ETH/SOL 4h completed. Partial scoring of those sets showed no skill (hit rates 44.6–55.6%, all below
  "always up"; MAE ratios 1.17–2.41). It cannot reach a verdict under the rule above and is superseded.
- **The test was re-registered and run on Kaggle (GPU T4) over two years**, as the owner asked: notebook
  `kronos-kaggle/kronos_2y_eval.ipynb` (source `kronos_2y_eval.py`), private Kaggle kernel
  `kronos-2y-eval`, version 1. Its protocol sits at the top of the notebook and was pushed before any
  forecast ran. Changes from the protocol above: test window 2023-01-01 to 2024-12-30 (the 2024-12-31 bar
  is only final at 2025-01-01 00:00 UTC, inside the holdout); daily bars are Binance Vision 1d klines
  downloaded inside the notebook and checked against Binance's `.CHECKSUM` files (not the private data
  root), so PAXG now has full 400-day context; daily only (4h dropped, it never entered the rule); origins
  batched (16 per batch), seed 20261206 + first origin index. Model, sampling, baselines, metrics and the
  decision rule are unchanged. Kronos-base (revision `2b554741eca47781b64468546e77fef3e85130e6`) was run
  as a secondary model that cannot change the verdict.

## Results (Kaggle run, 2026-12-07)

**Verdict: not shown to help; do not integrate.** Kronos-small passed the asset test on 0 of 4 assets at
both horizons; pooled hit-rate lower bounds 48.3% (1 day) and 46.3% (5 days). Kronos-base, the larger
model, was no better (0 of 4; 48.4% and 47.2%).

- Direction: pooled hit rate 50.1% (1 day) and 48.1% (5 days): a coin flip, below "always up" (50.8%,
  54.9%).
- Size: the point forecast misses by 2–4 times more than predicting no change (MAE ratio 2.05–4.38 for
  small, 2.96–7.12 for base); the simple drift baseline is about 1.02–1.08.
- Probabilities: Brier 0.34–0.47 against 0.25 for a constant 50%: confident and wrong.
- As a veto on momentum longs: no reliable effect. Every bootstrap interval for small includes zero except
  ETH 1 day, where vetoing **hurt** (-0.46% vs -0.03%). Kronos-base on SOL 5 days kept +8.15% vs +2.53%,
  but its interval includes zero, it is the secondary model, and it is one cell of twenty; chasing it
  would be selecting after seeing results.
- Caveat in Kronos's favour: it was probably trained on data covering 2023–2024, so this test was easier
  for it than live trading would be. It still found nothing.

Raw samples, the results JSON and the run log stay outside the repo in `F:\kronos-eval\kaggle-out`
(they contain Binance Vision prices).

### Kronos-small: daily, 2023-01-01 to 2024-12-30
| Horizon | Asset | n | Kronos hit (95% CI) | Drift | Momentum | Always up | MAE ratio Kronos | MAE ratio drift | Brier (0.25 = coin) | Veto on momentum longs: kept vs all (CI) |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1d | BTCUSDT | 730 | 48.8% (45.2%–52.4%) | 50.0% | 50.5% | 51.4% | 3.369 | 1.024 | 0.369 | +0.29% vs +0.27% (-0.29…+0.33 pp) |
| 1d | ETHUSDT | 730 | 48.4% (44.7%–52.0%) | 50.1% | 47.1% | 51.4% | 2.051 | 1.019 | 0.344 | -0.46% vs -0.03% (-0.81…-0.03 pp) |
| 1d | SOLUSDT | 728 | 52.3% (48.7%–55.9%) | 47.0% | 48.4% | 50.8% | 4.382 | 1.021 | 0.358 | +0.88% vs +0.58% (-0.42…+0.97 pp) |
| 1d | PAXGUSDT | 700 | 51.0% (47.3%–54.7%) | 48.9% | 48.8% | 49.6% | 3.410 | 1.013 | 0.361 | +0.00% vs +0.05% (-0.18…+0.10 pp) |
| 1d | POOLED | 2888 | 50.1% (48.3%–51.9%) | 49.0% | 48.7% | 50.8% | 3.473 | 1.021 | 0.358 | +0.13% vs +0.22% (-0.35…+0.15 pp) |
| 5d | BTCUSDT | 726 | 49.0% (45.4%–52.7%) | 48.8% | 51.2% | 55.4% | 3.911 | 1.076 | 0.414 | +1.02% vs +1.05% (-2.04…+1.79 pp) |
| 5d | ETHUSDT | 726 | 47.0% (43.4%–50.6%) | 52.5% | 45.9% | 54.8% | 2.211 | 1.046 | 0.391 | -1.04% vs +0.01% (-3.05…+0.69 pp) |
| 5d | SOLUSDT | 726 | 50.4% (46.8%–54.0%) | 45.9% | 51.0% | 55.1% | 4.065 | 1.079 | 0.389 | +3.46% vs +2.53% (-2.76…+4.25 pp) |
| 5d | PAXGUSDT | 716 | 46.1% (42.5%–49.8%) | 49.9% | 49.9% | 54.2% | 3.882 | 1.041 | 0.432 | -0.16% vs +0.26% (-0.93…+0.06 pp) |
| 5d | POOLED | 2894 | 48.1% (46.3%–50.0%) | 49.3% | 49.5% | 54.9% | 3.532 | 1.067 | 0.406 | +0.69% vs +0.97% (-1.65…+0.99 pp) |

**Verdict (Kronos-small):** not shown to help; do not integrate. h1: 0/4 assets pass, pooled lower bound 48.3%; h5: 0/4 assets pass, pooled lower bound 46.3%

_Secondary model, reported only:_

### Kronos-base: daily, 2023-01-01 to 2024-12-30
| Horizon | Asset | n | Kronos hit (95% CI) | Drift | Momentum | Always up | MAE ratio Kronos | MAE ratio drift | Brier (0.25 = coin) | Veto on momentum longs: kept vs all (CI) |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1d | BTCUSDT | 730 | 46.8% (43.3%–50.5%) | 50.0% | 50.5% | 51.4% | 5.915 | 1.024 | 0.401 | +0.16% vs +0.27% (-0.62…+0.36 pp) |
| 1d | ETHUSDT | 730 | 52.3% (48.7%–55.9%) | 50.1% | 47.1% | 51.4% | 2.982 | 1.019 | 0.368 | -0.11% vs -0.03% (-0.58…+0.45 pp) |
| 1d | SOLUSDT | 728 | 49.9% (46.2%–53.5%) | 47.0% | 48.4% | 50.8% | 5.332 | 1.021 | 0.383 | +0.94% vs +0.58% (-0.73…+1.63 pp) |
| 1d | PAXGUSDT | 700 | 51.9% (48.2%–55.5%) | 48.9% | 48.8% | 49.6% | 7.122 | 1.013 | 0.394 | -0.04% vs +0.05% (-0.28…+0.06 pp) |
| 1d | POOLED | 2888 | 50.2% (48.4%–52.0%) | 49.0% | 48.7% | 50.8% | 4.963 | 1.021 | 0.386 | +0.18% vs +0.22% (-0.41…+0.31 pp) |
| 5d | BTCUSDT | 726 | 47.1% (43.5%–50.7%) | 48.8% | 51.2% | 55.4% | 4.727 | 1.076 | 0.435 | +2.36% vs +1.05% (-2.03…+4.20 pp) |
| 5d | ETHUSDT | 726 | 50.3% (46.6%–53.9%) | 52.5% | 45.9% | 54.8% | 2.964 | 1.046 | 0.431 | +1.25% vs +0.01% (-1.43…+4.21 pp) |
| 5d | SOLUSDT | 726 | 50.1% (46.5%–53.8%) | 45.9% | 51.0% | 55.1% | 5.353 | 1.079 | 0.433 | +8.15% vs +2.53% (-1.09…+12.94 pp) |
| 5d | PAXGUSDT | 716 | 48.7% (45.1%–52.4%) | 49.9% | 49.9% | 54.2% | 5.890 | 1.041 | 0.471 | +0.00% vs +0.26% (-1.18…+1.00 pp) |
| 5d | POOLED | 2894 | 49.1% (47.2%–50.9%) | 49.3% | 49.5% | 54.9% | 4.617 | 1.067 | 0.442 | +2.89% vs +0.97% (-0.79…+4.80 pp) |

**Verdict (Kronos-base):** not shown to help; do not integrate. h1: 0/4 assets pass, pooled lower bound 48.4%; h5: 0/4 assets pass, pooled lower bound 47.2%
