# Batch test of untested crypto and gold ideas: pre-registered

Status: **rules fixed 2026-12-22, before any result was computed.** Results are added at the end after
one run. Nothing above the results section changes afterwards.

Owner request (2026-12-22): "test all of them which arent tested yet". This covers the ideas that can be
tested on data already held. Idea numbers are those of the list given to the owner.

## Data (pre-2025 only)

- Loader, calendar, price timing, costs per side and gold stand-in: as in `crypto-gold-rotation.md`.
- **Main window:** Binance, 2018-04-05 to 2024-12-30.
- **Earlier years:** Kraken, 2014-06-05 to 2018-04-04. Unlike the rotation study, the second window does
  not overlap the first. Kraken and Binance quote the same coins, so overlapping years are not
  independent evidence.
- **Idea 16 only:** US Treasury 10-year par yield (held from 2020-10) and the HistData dollar index
  UDXUSD. Its only window is 2021-02-04 to 2024-12-30, so it cannot pass check 5.

## Rules

| Id | Rule | Timing |
|---|---|---|
| S6 trend blend | Each eligible coin's score is the share of its 50, 100 and 200-bar averages it closes above. Weight = score / number of eligible coins. Gold gets (1 - total coin weight) x its own score. The risk budget is also multiplied by the score. | Weekly, Friday 00:00 UTC |
| S11 sharp fall | Buy a coin or gold when its 3-bar return is below -2 x its 30-bar daily volatility x sqrt(3). Weight 1/4. Hold 5 days. | Daily |
| S12a turn of month | Hold all eligible coins equally from the close of the second-last day of the month to the close of the 3rd. | Monthly |
| S12b Monday | Hold all eligible coins equally from Sunday's close to Monday's close. | Weekly |
| S16 gold, rates and dollar | Hold gold for the week if the 10-year yield and the dollar index are both below their values 60 observations earlier. | Weekly, Friday 00:00 UTC |

Idea 7 (smaller positions in wild markets) is **not a separate trial**: sizing by risk to an ATR stop
already does it in every bot-rules run.

## How each rule is run (the bot's real limits)

- Risk per position 0.5% of equity (gold 0.25%), stop at 1.5 x ATR(14), exposure at most 1.0x.
- Every position is sold at the rule's own exit, always within 7 days, and pays a full round trip.
- Gold is not bought when the fill would land on a Saturday or Sunday (UTC).
- 2% daily loss: when a day's marked close is 2% or more below the previous one, everything is sold at that
  close.
- Not modelled: the one-position limit and the 5% peak halt. A pass would need the same owner exception
  as D-0080.

## Random comparison

Seed 20261222. Each comparison keeps the rule's holding time and number of trades but uses the wrong dates:

- **Weekly rules (S6, S16, R1):** every circular shift of the decisions by 5 or more whole weeks.
- **S11:** 500 random circular shifts of at least 30 days.
- **S12a:** 500 schedules; each month starts its hold on a random day of the month.
- **S12b:** 500 schedules; each week picks a random weekday.

An entry that lands before its asset is eligible, or on a gold weekend fill, is dropped.
p = (1 + comparisons with a Sharpe at least as high) / (1 + comparisons).

*Amended 2026-12-22 before any result was computed: the first draft shifted S12a and S12b in time too, but
shifting them by whole months or weeks recreates the same rule, so they could never have passed.*

## Decision rule

A rule **passes** only if all six hold:

1. CAGR above 0 on the main window.
2. Sharpe above buy-and-hold BTC's and the 50/50 BTC/gold mix's (S16: above buy-and-hold gold's).
3. p at most **0.01**: 0.05 divided by the 5 rules tested.
4. Maximum drawdown at most 0.6 x buy-and-hold BTC's (S16: no more than buy-and-hold gold's).
5. CAGR above 0 in the earlier, non-overlapping years.
6. CAGR still above 0 on the main window with costs doubled.

Fails are final: no change of averages, thresholds, holding days or weekdays afterwards. A pass earns a
paper account proposal only.

The same code also runs the D-0079 rotation (R1) under these real limits and this stricter random
comparison. That is a **re-check of an existing result**, reported whatever it shows. It is not a new trial.

This adds 5 trials.

## Results (run once on 2026-12-22)

**No rule passed.**

| Rule | CAGR | Sharpe (needed) | Max drawdown | Trades | p (needs 0.01) | Earlier years | CAGR at double costs | Verdict |
|---|---|---|---|---|---|---|---|---|
| S6 | +9.1% | 1.30 (1.04) | 10% | 796 | 0.047 | +11.5% | +5.9% | fail |
| S11 | -1.7% | -0.84 (1.04) | 11% | 97 | 0.994 | +0.8% | -2.1% | fail |
| S12a | +1.3% | 0.36 (1.04) | 11% | 209 | 0.419 | +2.7% | +0.6% | fail |
| S12b | -0.6% | -0.11 (1.04) | 16% | 905 | 0.315 | +1.1% | -3.4% | fail |
| S16 | -0.5% | -0.63 (0.74) | 3% | 45 | 0.633 | n/a | -1.1% | fail |
| R1 | +8.9% | 1.26 (1.04) | 9% | 567 | 0.076 | +13.0% | +6.4% | re-check |

- **S6 trend blend** met five of six checks and missed the random comparison (p 0.047 against 0.01). Its
  daily returns correlate 0.93 with the D-0079 rotation, so it is the same bet, not a second edge.
- **S11, S12b and S16 lost money.** S12a made about 1% a year, no better than random dates.
- **R1 re-check (the running rotation):** at the bot's real risk it made +8.9% a year, stayed
  profitable in the earlier years and at double costs, but **did not clear even the ordinary 5% level
  against this stricter comparison (p 0.076)**. D-0079 compared it with a fresh random pick each week,
  which breaks up trends; shifting its own decisions in time is the fairer test. The D-0079 verdict stands
  as registered, but the evidence that its *timing* adds value is weaker than it suggested. Also, the
  D-0079 Kraken window mostly repeated the same coins and years as its Binance window.

**Checks:** the simulator reproduces the D-0079 bot-rules run exactly on both exchanges. Separately written
signal code matched every S11 entry (97), S6 coin score (607) and S16 week (204).
Raw output: `F:\trading-data\work\research\five-idea-batch-2026-12-22`.
