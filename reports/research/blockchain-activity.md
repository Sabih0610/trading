# Blockchain activity (idea 15): pre-registered

Status: **rules fixed 2026-12-22, before the data was downloaded.** Results are added at the end after one
run. Nothing above the results section changes afterwards.

## Data

- **Source:** Coin Metrics community API, no key, licence CC BY-NC 4.0 (non-commercial). The owner approved
  the download on 2026-12-22 after being told about the licence. Kept outside the repository.
- **Series:** daily `AdrActCnt` (active addresses) and `CapMVRVCur` (market value / realised value) for BTC
  and ETH, requested **only up to 2024-12-30**. SOL is not used.
- **Timing:** a day's value counts as known one full day after that day ends. A Friday 00:00 UTC decision
  uses values up to Wednesday.
- **Known weakness:** this is today's version of the history. Any later corrections by the provider would
  be information we could not have had at the time.

Prices, costs, bot limits and both windows are as in `five-idea-batch.md`.

## Rules (weekly, Friday 00:00 UTC; each coin has weight 1/2 and is held 7 days)

- **C1 cheap:** hold a coin if its MVRV is below the median of its previous 1,460 days (at least 730 needed).
- **C2 growing use:** hold a coin if its 30-day average of active addresses is above the same average 90
  days earlier.

## Decision rule

The same six checks as `five-idea-batch.md`, against the same random comparison (every circular shift of the
decisions by 5 or more weeks). These two rules belong to the same owner request as the five before them, so
the p limit is 0.05 / 7 = **0.007**.

Fails are final: no change of metric, window or threshold afterwards. This adds 2 trials.

## Results (run once on 2026-12-22)

**Neither rule passed.**

| Rule | CAGR | Sharpe (needs 1.04) | Max drawdown | Trades | p (needs 0.007) | Earlier years | CAGR at double costs | Verdict |
|---|---|---|---|---|---|---|---|---|
| C1 cheap | +4.9% | 0.85 | 9% | 371 | 0.494 | +2.3% | +3.6% | fail |
| C2 growing use | +7.9% | 1.43 | 9% | 368 | 0.026 | +6.7% | +6.5% | fail |

- **C1:** no better than the same trades on the wrong dates.
- **C2 met five of six checks** and missed the random comparison. It has the highest Sharpe of the rules run
  at the bot's real risk so far (rotation: 1.26). With seven rules tested, the chance that at least one
  reaches p 0.026 by luck is roughly 17% if the tests were independent, so this is a lead, not evidence of
  an edge. The rule is not re-tuned.

**Checks:** separately written signal code matched all 371 C1 and all 370 C2 signals. The data had 5,280 BTC and
3,442 ETH days, ending 2024-12-30; nine early ETH valuation values were missing.
Data (SHA-256 `3557a17b...7ad19b`), output and verification script:
`F:\trading-data\work\research\blockchain-activity-2026-12-22`.
