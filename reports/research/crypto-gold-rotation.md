# Crypto/gold rotation: pre-registered test (D-0079)

Status: **rules fixed 2026-12-21, before any result was computed.** The results section is added below
after one run. Nothing above it changes after the run.

## Question

Does rotating between crypto (BTC, ETH, SOL), gold (XAUT) and cash by trend beat simply holding,
**after costs**, on pre-2025 data? This is the long-standing "rotate crypto into gold when crypto's trend
turns down" idea, and the best-documented idea that fits the bot (spot, long-only, no borrowing).

## Data (pre-2025 only; the 2025 holdout rule stays in force)

| Window | Crypto | Gold (XAUT stand-in) | Evaluation |
|---|---|---|---|
| **Main** | Binance `daily-crypto-binance-2017-2024`: BTCUSDT, ETHUSDT, SOLUSDT | HistData XAUUSD daily | 2018-04-05 to 2024-12-30 |
| **Second check** | Kraken `daily-crypto-kraken-2013-2024`: XBTUSD, ETHUSD, SOLUSD | HistData XAUUSD daily | 2014-06-05 to 2024-12-30 |

- **Gold is XAUUSD spot as a stand-in for XAUT,** priced with XAUT's costs. PAXG only starts in 2020.
- **Each price is used only after its `known_at` time.**
  - A crypto daily bar is known at the next 00:00 UTC.
  - A gold bar is known at 22:00 UTC the same day.
- **Missing days carry the last price forward, with no stop check that day.**
- **An asset is eligible once it has 200 of its own bars.**

## Costs (from `config/assets.yaml`, charged per side)

Each cost is fee + spread + slippage:

| Asset | Cost per side |
|---|---|
| BTC | 0.15% |
| ETH | 0.17% |
| SOL | 0.21% |
| Gold (XAUT) | 0.23% |

## Timing

- Decisions are made **weekly, at Friday 00:00 UTC**, using closes known by then: Thursday's crypto close
  and gold's Thursday 22:00 close.
- Fills happen at those closes.
- **Friday is a weekday, so there are no weekend XAUT entries.**

## Rules (two, fixed now)

- **R1, trend rotation (PRIMARY; decides the verdict):**
  - Every crypto whose close is above its 200-bar average is "in trend".
  - If any crypto is in trend, hold the in-trend cryptos in equal weights.
  - Otherwise, if gold is above its 200-bar average, hold gold.
  - Otherwise, hold cash (USDT).
- **R2, dual momentum (reported only):**
  - Rank BTC, ETH, SOL and gold by their 90-day return.
  - Hold the single best one if its return is above 0; otherwise hold cash.

## Two ways to run each rule

- **A, full allocation (the textbook form):**
  - 100% of equity goes to the chosen weights.
  - Trades happen only when the target changes; costs are charged on the turnover.
  - This breaks the bot's current rules (1% risk per trade, 10-day holding cap). It shows only whether
    the *idea* has an edge.
- **B, bot rules (what the bot could actually run today):**
  - Every Friday: sell everything, then buy the targets.
  - Each position's size is the smaller of its weight and **1% of equity ÷ stop distance**, with the stop
    at **1.5 × ATR(14)** below entry. Total exposure is at most 1.0×.
  - A stop is hit when the day's low touches it. The exit is at the stop price, or at the open if the
    price gapped below it.
  - Everything is held at most 7 days.
  - A full round trip of costs is charged every week.
  - The daily-loss limit is not modelled.

## Benchmarks

- **Buy-and-hold BTC.**
- **50/50 BTC/gold,** rebalanced on the first decision of each month, with costs.
- **Buy-and-hold gold.**
- **Random timing (100 seeds, `range(20261221, 20261321)`):**
  - Each week, pick crypto (equal weight among eligible cryptos), gold or cash at random.
  - The odds match how often R1 chose each one.
  - The same form (A or B) applies.

**Metrics:**

- Final multiple and CAGR.
- **Sharpe:** daily returns × √365, risk-free rate 0.
- Maximum drawdown.
- Share of weeks in crypto, gold and cash.
- Calendar-year returns.

## Decision rule (judged on R1, form B; fixed now)

R1-B is **confirmed** only if all five hold:

1. CAGR above 0 after costs, on the main window.
2. Sharpe above buy-and-hold BTC's **and** above 50/50's, on the main window.
3. Sharpe above the 95th percentile of random timing (form B), on the main window.
4. Maximum drawdown at most 0.6 × buy-and-hold BTC's, on the main window.
5. Checks 1–4 also hold on the Kraken window.

**Possible outcomes:**

- **R1-B confirmed:** add it as a paper account, for forward evidence only. No real money without the
  30-day paper gate and an owner decision.
- **R1-B fails but R1-A passes checks 1–5:** the idea works only with longer holds or fuller sizing,
  which today's risk rules (1% risk, 10-day cap) forbid. Changing those rules is the **owner's
  decision**; this study does not change them.
- **Both fail:** recorded as no edge. No re-tuning of the 200-bar average, the 90-day window, the weekly
  timing or the asset list.

R2 and every per-year number are reported only and cannot turn a fail into a pass. The study adds 4 trials
(R1 and R2, each in forms A and B) to the project's running trial count.

## Results (run once on 2026-12-21)

**Verdict by the pre-registered rule: R1-B CONFIRMED.** All four checks passed on Binance, and again on
Kraken. This is the project's first strategy to pass a pre-registered test.

- **Mechanics check (before the run):** buy-and-hold BTC matched the raw price ratio exactly (13.68×).
  Always-in-BTC under the bot's rules never lost more than 1.1% in a week.
- **Raw output:** `F:\trading-data\work\research\rotation-2026-12-21\rotation.json`.

### Main window, Binance (2018-04-05 to 2024-12-30)

| | Multiple | CAGR | Sharpe | Max drawdown |
|---|---|---|---|---|
| Buy-and-hold BTC | 13.7× | +47% | 0.92 | 77% |
| 50/50 BTC/gold | 7.8× | +36% | 1.06 | 51% |
| Buy-and-hold gold | 2.0× | +10% | 0.77 | 21% |
| **R1-A** (full allocation) | 58.1× | +83% | 1.30 | 75% |
| **R1-B** (bot rules) | **2.9×** | **+16.9%** | **1.18** | **21%** |
| R2-A / R2-B (reported only) | 60.4× / 1.3× | +84% / +4% | 1.17 / 0.58 | 76% / 15% |

- **Random timing, Sharpe (median / 95th percentile):** A 0.72 / 1.12; B 0.73 / 1.14.
- **R1 weeks:** crypto 61%, gold 21%, cash 18%.
- **R1-B trading:** 569 entries, 165 stopped out, average position 19% of equity.

### Kraken window (2014-06-05 to 2024-12-30)

| | Multiple | CAGR | Sharpe | Max drawdown |
|---|---|---|---|---|
| Buy-and-hold BTC | 140.8× | +60% | 1.02 | 84% |
| 50/50 BTC/gold | 37.3× | +41% | 1.12 | 53% |
| **R1-A** | 1216× | +96% | 1.38 | 75% |
| **R1-B** | **5.6×** | **+17.6%** | **1.33** | **17%** |

- **Random timing, B Sharpe (median / 95th percentile):** 0.82 / 1.12.

### Checks

| Check | R1-A (Binance / Kraken) | R1-B (Binance / Kraken) |
|---|---|---|
| 1 CAGR > 0 | pass / pass | pass / pass |
| 2 Sharpe beats BTC and 50/50 | pass / pass | pass / pass |
| 3 Sharpe beats random 95th percentile | pass / pass | pass (1.18 vs 1.14) / pass (1.33 vs 1.12) |
| 4 Drawdown ≤ 0.6 × BTC's | **fail** (75% vs 77%) / **fail** | pass / pass |

### Robustness (run after the verdict; reported only, cannot change it)

R1-B Sharpe in each variant (BTC buy-and-hold: 0.92 on Binance, 1.02 on Kraken):

| Variant | Binance | Kraken |
|---|---|---|
| Average length 100 / 150 / 250 | 1.30 / 1.37 / 0.99 | 1.36 / 1.45 / 1.26 |
| Decision day Mon / Tue / Wed / **Thu** / Fri / Sat / Sun | 0.96 / 1.05 / 0.93 / **1.18** / 1.27 / 1.01 / 0.82 | 1.01 / 1.08 / 1.17 / **1.33** / 1.15 / 1.08 / 1.06 |
| Without SOL | 1.17 | 1.42 |
| BTC only + gold | **0.70** | **0.95** |
| Costs doubled | **0.74** | **0.92** |

**Reading:**

- **What holds up:**
  - Positive CAGR in every variant.
  - About 20% maximum drawdown in the bot-rules form, versus 75–84% for holding BTC.
  - The pattern holds on both exchanges and for every average length tried.
- **What is fragile:**
  1. **Margin over random timing is thin on Binance** (1.18 vs 1.14). On 4 of the 7 decision days,
     Binance's Sharpe falls below that bar. The pre-chosen Thursday is one of the better days.
  2. **Costs:** doubling them drops the Sharpe below buy-and-hold BTC. Weekly round trips are expensive.
  3. **The edge needs the basket.** BTC-only plus gold does not beat holding BTC, so most of the benefit
     comes from holding several in-trend coins plus the gold and cash switches.
  4. **Survivorship:** ETH and SOL are in the list *because* they survived and grew. Random timing uses
     the same list, so the relative checks are fair, but the absolute returns are flattering.
- **R1-A's huge multiples come from single years:** ETH 2017 (+4342% on Kraken) and SOL 2021 (+595% on
  Binance). They also failed the drawdown check, since 75% drawdowns are unacceptable.
- **What R1-B really offers:** about **+17% a year with about 20% worst drawdowns**, because the 1% risk
  rule keeps only about 19% of equity invested.

**Next step, as decided in advance:** run R1-B as a paper account, for forward evidence only. No real
money before the 30-day paper gate and an owner decision. No re-tuning from the robustness table.
