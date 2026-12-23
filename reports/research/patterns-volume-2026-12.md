# Chart patterns and volume-confirmed breakouts on all markets (2026-12)

## Pre-registered protocol (written 2026-12-11, before any result was computed)

This section is fixed before the study runs. Results are appended below it; any deviation is listed
separately.

**Why.** The owner shared common chart-pattern lessons (bull flag, double bottom, breakouts, support,
trendlines, descending triangle) and asked whether any of it is worthwhile. Two ideas from them were never
tested broadly:
1. The frozen **pattern** trials (bull flag or double bottom, confirmed by the first close above the
   neckline or flag high, inside the weekly uptrend filter). In P11p they made too few trades on the four
   assets to judge, and they were never run on the D-0069 markets.
2. **Breakouts confirmed by high volume.** Two lessons say a real breakout comes with well-above-average
   volume. Trial 0's breakout ignores volume.

The descending triangle predicts a fall; long-only rules cannot trade it, and the trend filter already
avoids falling markets. RSI, MACD, Fibonacci and candlestick names are not tested: the lessons give no fixed
settings (Fibonacci depends on hand-picked swing points) and no evidence.

**Four new trials (the project's trial count goes from 243 to 247).**
- **P30, P40, P60:** registered swing trials 18, 21 and 24, i.e. pattern window 30, 40 or 60 days with a
  1.5 ATR stop, completely unchanged (`tb.strategies.signals.pattern_signal`).
- **V20:** trial 0 (20-day breakout, 1.5 ATR stop) with one extra entry condition: the breakout day's volume
  must be above 1.5 times the mean volume of the previous 20 days. A missing or zero volume fails. Nothing
  else changes. The 1.5 is fixed here and will not be varied.

**Data and method.**
- Exactly as in `swing-robustness-2026-12.md` and `trial9-kraken-confirm-2026-12.md`.
- **Same machinery:** the adapter, simulator, costs, splitting, warm-up, one account per year, and 20
  random-entry seeds.
- **Same in-sample exclusions:**
  - Binance and HistData: BTCUSDT, ETHUSDT, SOLUSDT 2020-2024; PAXGUSDT 2023-2024; XAUUSD 2021-2024.
  - Kraken: XBTUSD, ETHUSD, SOLUSD 2020-2024; PAXGUSD 2023-2024.
- **Main set:** Binance crypto plus HistData FX, metals, indices and oil, out-of-sample.
- **Kraken set:** the 11 USD pairs, out-of-sample. The EUR pairs are not used.
- **V20 needs real volume, so it runs on crypto only:** Binance crypto out-of-sample, and Kraken. HistData
  has no traded volume.

**Stricter bar for multiple testing.** With four new tries, confidence intervals are 98.75% (95% split
over 4, Bonferroni): bootstrap percentiles 0.625 and 99.375, 5000 resamples, clusters = instrument-years,
seed 20261211.

**Decision rule.**
- **A pattern trial (P30, P40, P60) "works"** only if all of these hold:
  1. Main set: the pooled mean net R per trade has its 98.75% CI lower bound above 0.
  2. Main set: the mean is above the 95th percentile of the 20 random-entry seeds' pooled mean R.
  3. Main set: the mean is above 0 in at least 2 of the 3 groups (crypto, FX, other).
  4. Kraken set: the 98.75% CI lower bound is above 0 and the mean is above the random 95th percentile.
- **V20 "works"** only if all of these hold on both Binance crypto out-of-sample and the Kraken set:
  1. The 98.75% CI lower bound is above 0.
  2. The mean is above the random 95th percentile.
  3. The mean is above plain trial 0's mean on the same cells. Trial 0 is rerun here, in the same way,
     for this comparison.

Anything else is "does not work". Subsets (a group, a year, a coin) are descriptive and cannot be
promoted. A trial that works is still not a pass of the registered kind and allows no real money: it would
earn a place in forward paper trading and a later registered test on unseen data.

**Honest limits.**
- The same historical prices have now been used for several studies; only the forward paper record and
  the locked 2025 data are unseen.
- Survivorship: instrument lists were chosen in 2026.
- Non-crypto markets use gold's cost model, which is pessimistic for FX.

## Deviations

None. The study script is `scripts/research/patterns_volume.py`, run from the research worktree at
`9c9f0cd`.

## Results (2026-12-11)

**Patterns (P30, P40, P60): do not work.** The three windows gave almost identical trades.

| | P30 | P40 | P60 |
|---|---|---|---|
| Main set: trades, mean R | 690, -0.005 | 691, -0.006 | 691, -0.006 |
| 98.75% CI | -0.063 to +0.058 | -0.065 to +0.056 | -0.067 to +0.057 |
| Random 95th percentile | +0.076 | +0.076 | +0.076 |

- **By group (P30):** crypto +0.19 R (186 trades), FX -0.10 (128), other -0.07 (376).
- **Kraken:** +0.222 R per trade, below the random 95th percentile (+0.250).

**V20 (20-day breakout + volume above 1.5 × the 20-day average): works under the registered rule.**

| | Binance crypto out-of-sample | Kraken USD out-of-sample |
|---|---|---|
| V20 trades, mean R | 262, +0.207 | 139, +0.234 |
| 98.75% CI | +0.075 to +0.357 | +0.025 to +0.472 |
| Random 95th percentile | +0.170 | +0.225 |
| Plain trial 0, same cells | 336 trades, +0.164 | 183 trades, +0.205 |

All three checks pass on both sets.
- On Kraken, V20 clears the random bar narrowly, as trial 0 did.
- The two sets cover the same years, so this is a crypto-only result on already-used history.

Per the protocol, V20 earns a place in forward paper trading and a later registered test on unseen data
(forward record or the locked 2025 data by owner decision). It allows no real money.
