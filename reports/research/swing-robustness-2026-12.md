# Swing trials 9 and 0 on other markets (2026-12)

## Pre-registered protocol (written 2026-12-08, before any result was computed)

This section is fixed before the study runs. Results are appended below it; any deviation is listed
separately.

**Question.** Do the two frozen rules the paper bot runs (swing trial 9: pullback to SMA20, 1.5 ATR stop;
swing trial 0: breakout above the 20-day high, 1.5 ATR stop) make money on markets and years they were not
picked on? Nothing is tuned: the trial code, signal table, simulator, RiskManager, cost model, 10-day
holding cap and trailing exit are used unchanged (`tb.strategies.swing_rotation`,
`tb.backtest.swing_portfolio.simulate`).

**Data (D-0069, pre-2025 only).** Every instrument with full daily OHLC:
- `daily-crypto-binance-2017-2024`: 27 USDT pairs incl. delisted LUNA, FTT, BCC, VEN.
- `daily-fx-metals-indices-histdata-2010-2024`: 10 FX pairs, gold, silver, 6 stock indices, WTI, Brent.

Close-only series (EIA, World Bank) cannot run these rules and are left out. Kraken is not built yet.

**Adapter (no rule change).**
- Each instrument runs alone (single-asset). The rotation's choice between assets is not tested here;
  the entry and exit rules are.
- Crypto runs under the `BTCUSDT` registry entry; everything else under `XAUTUSDT` (so the gold rules
  apply: no weekend entries, gold costs and limits). FX costs are therefore pessimistic.
- Daily bars are placed on UTC days (opened 00:00, closed next 00:00). HistData bars actually close at
  17:00 New York, before that, so decisions are, if anything, late. Fills are at the next bar's open.
- Weekly bars are built from the daily bars (Monday weeks). A crypto week is complete with 7 days, any
  other with at least 4.
- ATR and confirmed swing lows come from the unchanged `SwingFeatures` research class (it refuses
  2025+). Weekend and holiday gaps of up to 4 days are bridged for non-crypto markets.
- An instrument is split into separate pieces at any gap longer than 7 days. LUNA before and after May
  2022 are different assets. Pieces under 300 days are dropped.
- Each calendar year is a separate account of 10,000 (like the registered folds), with the 10-day entry
  embargo. A year is used only if the piece has at least 300 days of history before 1 January. An open
  position is closed at the year's (or piece's) last close.

**Measured per trial.**
- Per instrument-year: trades, mean net R per trade, net return, maximum drawdown.
- Random-entry benchmark: the same simulator with random entries at the same frequency and the same
  stop, 20 seeds.

**In-sample cells (excluded from the decision).** The trials were picked on BTC, ETH, SOL 2020-2024 and
gold 2021-2024. Excluded: BTCUSDT, ETHUSDT and SOLUSDT 2020-2024; PAXGUSDT 2023-2024; XAUUSD 2021-2024.
They are reported separately.

**Decision rule.** A trial "holds up on other markets" only if all three are true on the out-of-sample
cells:
1. The pooled mean net R per trade is above 0, and the lower bound of its 95% cluster bootstrap CI is above
   0 (clusters = instrument-years, 5000 resamples, seed 20261208).
2. The pooled mean net R is above the 95th percentile of the pooled mean R of the 20 random-entry seeds.
3. The pooled mean net R is above 0 in at least 2 of 3 groups: crypto, FX, other (metals, indices, oil).

Otherwise the verdict is "does not hold up broadly". Results by group, year or instrument are
descriptive only: a good-looking subset found here cannot be promoted, since picking it after seeing
results is the selection bias this study exists to catch.

**Honest limits.**
- Survivorship: the instrument lists were chosen in 2026.
- FX and index costs use gold's cost model, which is pessimistic.
- Two trials share one data set and are not independent tests.
- Binance Vision terms forbid live-trading use of models built from that data, so any finding must be
  re-checked on Kraken before real money.

## Deviations

- **Secondary low-cost run (added 2026-12-08 after a one-market trial run, before the full study).** The
  trial run on BTCUSDT and EURUSD showed EURUSD makes 0-5 trades a year. Cause: gold's cost model (38 bps
  round trip) and the frozen five-times cost hurdle (2 ATR must be at least 5 × the round trip) need a
  daily ATR of about 0.95%, more than most FX pairs move. A second run is added in which non-crypto
  markets use 1 bp fee, 2 bp spread and 1 bp slippage (6 bp round trip, roughly an FX or index broker).
  It is labelled secondary and cannot change the verdict, which stays on the registered run.
- The in-sample exclusion list in the protocol was applied as written. The run covered 55 pieces
  (LUNA, FTT and the five HistData indices split at gaps longer than 7 days; the indices' 2017-02 data hole
  splits them) and 351 out-of-sample instrument-years per trial.

## Results (2026-12-08)

**Verdict, both trials: does not hold up broadly.** Neither passes the registered rule. The study script is
`scripts/research/swing_robustness.py`; it was run from the research worktree at `9c9f0cd`.

| Registered run (gold costs for non-crypto) | Trial 9 (pullback SMA20) | Trial 0 (breakout 20) |
|---|---|---|
| Out-of-sample instrument-years / trades | 351 / 1410 | 351 / 953 |
| Mean net R per trade (95% CI) | +0.003 (-0.036 to +0.044) | +0.048 (+0.012 to +0.086) |
| Random entries, same stop: median / 95th pct | +0.001 / +0.057 | +0.012 / +0.084 |
| Check 1: CI above 0 | fail | pass |
| Check 2: beats random 95th pct | fail | fail |
| Check 3: positive in 2 of 3 groups | fail (crypto only) | pass (crypto, other) |
| In-sample trades / mean R (excluded) | 159 / +0.10 | 111 / +0.08 |

By group (registered run; mean net R per trade, 95% CI, and the random-entry median and 95th percentile
for the same cells):

| Group | Trial 9 | Random 9 | Trial 0 | Random 0 |
|---|---|---|---|---|
| Crypto (91 instrument-years) | +0.144 (+0.072 to +0.220) | +0.030 / +0.096 | +0.164 (+0.082 to +0.251) | +0.066 / +0.148 |
| FX (140) | -0.108 (-0.177 to -0.040) | -0.119 / +0.034 | -0.103 (-0.155 to -0.054) | -0.128 / -0.016 |
| Other: metals, indices, oil (120) | -0.090 (-0.129 to -0.050) | -0.049 / -0.012 | +0.007 (-0.024 to +0.036) | -0.046 / +0.008 |

Secondary low-cost run (cannot change the verdict): more FX and index trades, the same picture.
- Trial 9: +0.019 (-0.012 to +0.050); FX -0.034, other -0.028.
- Trial 0: +0.045 (+0.019 to +0.073), below the random 95th percentile of +0.109; FX -0.028, other +0.038.
- Both still fail.

What it means (descriptive only; nothing here can be promoted):
- **Outside crypto the rules do not work.** On forex they lose about 0.1 R per trade at registered costs and
  are still slightly negative with cheap costs. On metals, indices and oil, trial 9 loses and trial 0 is
  flat, no better than random entries.
- **On crypto both are positive** in other coins and in 2019, and trial 9 there (+0.14 R) is above every
  random-entry seed but one. That fits the bot's current market, but it is one group picked out after
  seeing results, crypto 2019-2024 was mostly a rising market, and Binance Vision data cannot support live
  use. Only an independent check could confirm it: Kraken history, or forward paper/Testnet evidence.
- **The in-sample result leaned on SOL.** In the cells the trials were picked on, BTC and ETH were near
  0 R and SOL carried it (trial 9 +0.80 R per trade on SOL).
- **The edges are small even where positive.** +0.15 R per trade at a few trades a year per coin is
  a fraction of a percent of account a year at the bot's risk per trade.
- **Weak years:** 2014-2018 and 2022 were negative for both trials across markets; 2020-2021 and 2024
  were the good years.

Per-instrument-year rows stay private (they derive from licensed prices); only these aggregates are
published.
