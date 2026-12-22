# MarketParquet free sample: data-quality check (2026-12-22)

Quality checks only; **no strategy was run on this 2025-12-22 to 2026-12-21 sample.** Files, scripts and hashes
stay outside the repository: `F:\trading-data\work\research\marketparquet-sample-2026-12-22`.

| Check | Result |
|---|---|
| Trading days | 251 of 251 |
| Duplicates, blanks, prices at or below zero | 0 |
| Open outside the day's high-low range | 3 of 1,689,836 rows (ACP, OGEN, RYDE; all 2026-12-07) |
| Zero-volume rows | 155 |
| Symbols with gaps between their first and last day | 1,791; only 30 traded over $1M a day before the gap |
| Labelled as delisted | 636, spread over all 13 calendar months |
| Stopped over 10 sessions ago without the label | 256; 10 were ordinary tickers trading over $1M a day |
| Closes against stockanalysis.com | 61 of 61 matched (AAPL, KO, CTVA, BLNK, XP) |

The second source may share an upstream supplier, so that match is not proof of independence. The SEC's
price files refused the automated download (403) and were not used.

**Large overnight moves:** 140 moves of roughly 2x or more in stocks trading over $1M a day. Six were looked up:

- Real falls: XP (2026-10-26), KD (2026-02-09), VRRM (2026-05-27).
- **Not real losses, and not adjusted:** CTVA (2026-10-01, spin-off of VYLR), ELME (2026-01-08, $14.67 a share
  paid out).
- **Two companies joined under one ticker:** RNA (Avidity until 2026-02-25, Atrium from 2026-02-27).

The other 134 were not looked up.

**Before any backtest on this source:** handle spin-offs, large payouts and reused tickers; add dividends;
start no earlier than 2012 (the provider says delisted coverage is fuller from then); re-check older years,
which this sample cannot show.

**Owner decision (2026-12-22):** hold off on buying the full history.
