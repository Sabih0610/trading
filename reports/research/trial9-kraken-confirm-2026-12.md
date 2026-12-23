# Trial 9 on crypto: confirmation on Kraken data (2026-12)

## Pre-registered protocol (written 2026-12-11, before any Kraken price was downloaded or read)

This section is fixed before the test runs. Results are appended below it; any deviation is listed
separately.

**Why.** No strategy has passed a registered test (243 trials, D-0072). The only positive sign that has
appeared twice is swing trial 9 (pullback to SMA20, 1.5 ATR stop) on crypto:
- the informational 2024 cell: +0.13 R per trade on 21 trades;
- other coins and years on Binance data: +0.144 R per trade, above the random-entry 95th percentile
  (see `swing-robustness-2026-12.md`).

That crypto result was picked out after seeing results, and Binance Vision terms forbid live-trading use of
models built from their data. This test either confirms it on independent Kraken data or drops it. The
owner chose this test on 2026-12-11.

**Data.** `daily-crypto-kraken-2013-2024` (D-0069): Kraken's own daily OHLCVT files
(`<PAIR>_1440.csv`) from Kraken's published full-history archive, pre-2025 rows only. Pairs in the
decision: XBTUSD, ETHUSD, SOLUSD, LTCUSD, XRPUSD, ADAUSD, DOTUSD, LINKUSD, XDGUSD, BCHUSD, PAXGUSD. XBTEUR and
ETHEUR repeat BTC and ETH, so they are reported only.

**Method (unchanged from the robustness study).** `scripts/research/swing_robustness.py`'s adapter,
simulator call, cost model (crypto under the `BTCUSDT` registry entry), splitting at gaps longer than 7
days, 300-day warm-up, one account per calendar year, and 20 random-entry seeds. Nothing in trial 9 is
changed. In-sample cells are excluded as before: XBTUSD, ETHUSD and SOLUSD 2020-2024; PAXGUSD 2023-2024.

**Two parts.**
- **Part A (replication, different exchange).** All out-of-sample USD-pair instrument-years. Same years
  and coins as the Binance study, so this checks the result is not a Binance data artefact.
- **Part B (new years).** Years 2014-2018. The Binance study had no usable cells before 2019, so these
  market-years were never looked at.

**Decision rule.** Trial 9 is "confirmed on Kraken" only if all of these are true:
1. Part A: pooled mean net R per trade above 0, with the 95% cluster bootstrap lower bound above 0
   (clusters = instrument-years, 5000 resamples, seed 20261211).
2. Part A: pooled mean net R above the 95th percentile of the 20 random-entry seeds' pooled mean R.
3. Part B: pooled mean net R above 0 (point estimate). Part B is small, so only the direction is
   required.

Otherwise the verdict is "not confirmed": trial 9 on crypto is treated as chance, and the crypto hint
is dropped. Trial 0 is run alongside, reported only, and cannot change the verdict.

**Even if confirmed:**
- This is still not a pass of the registered Stage 3 kind, and it allows no real money by itself. It would
  justify a fresh, registered crypto-only trial 9 test plus the forward paper/Testnet record.
- Kraken's real taker fees (0.25-0.40%) are above the registry's cost model; a confirmed result must be
  re-checked at Kraken's fees before any live use on Kraken.

**Honest limits.**
- Part A shares market history with the Binance study (same coins, same years), so it is a data check,
  not a new-period test.
- Part B is the only truly new period, and it has few trades.
- Survivorship: the pair list was chosen in 2026.

## Deviations

- **Download.** Instead of the full 9.5 GB archive, only Kraken's archive index (0.9 MB) and the 13 daily
  members were fetched from `assets.kraken.com` by HTTP range requests (2.2 MB in total). Each member was
  checked against its ZIP CRC32 (owner approved, 2026-12-11). The build kept pre-2025 rows only
  (35,298 rows; every pair complete through 2024-12-30; no failed files). LTCUSD has five gaps longer than
  7 days, so only its last piece (2017 onward) is long enough to use.
- None to the method or the rule.

## Results (2026-12-11)

**Verdict: not confirmed.** Trial 9 makes money on Kraken crypto, but no more than random long entries
with the same stop and exits. It fails check 2, so the crypto hint for trial 9 is dropped.

| Trial 9 (primary) | Result | Check |
|---|---|---|
| Part A: 46 out-of-sample USD instrument-years, 300 trades | +0.137 R per trade (95% CI +0.048 to +0.227) | 1: pass |
| Random entries, same exits, 20 seeds | median +0.089, 95th percentile +0.146 | 2: **fail** |
| Part B: new years 2015-2018 (8 cells, 69 trades) | +0.236 R per trade | 3: pass |

- **What failing check 2 means.** In crypto, being long with a 1.5 ATR stop, a trailing exit and the
  trend filter earns about +0.09 R per trade even with random entry days. Trial 9's pullback timing adds
  about +0.05 R on top, which is within what chance gives. The profit is the market and the exits, not
  the signal.
- **By pair (Part A):** ETH +0.37, ADA +0.26, LTC +0.21, BTC +0.17, DOGE +0.14, LINK +0.07, BCH +0.02,
  PAXG -0.01, XRP -0.11.
- **By year:** 2018, 2020 and 2022 were negative. The trend filter kept it almost out of the 2018 crash
  (1 trade, -0.44 R).
- **Other figures:** in-sample cells (excluded) +0.10 R; EUR pairs (report only) +0.10 R.

**Trial 0 (secondary; cannot change the verdict).** It passed all three checks on Kraken:
- Part A: +0.205 R per trade (CI +0.073 to +0.351), on 183 trades, just above the random 95th percentile
  of +0.200.
- Part B: +0.299 R per trade.
- Trial 0 also beat the random 95th percentile on Binance crypto (+0.164 against +0.148).

This is the first result in the project that beats random entries on two data sources. It is still not
evidence that may be promoted:
- it was the secondary trial here;
- Kraken Part A repeats the Binance years;
- it clears the random bar only narrowly;
- it trades about 4 times a year per coin.

Only data that no study has looked at can test it: the forward paper record (the `breakout20` paper
account already runs trial 0), or the locked 2025 holdout, whose use needs a separate owner decision.
