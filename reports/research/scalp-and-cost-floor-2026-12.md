# Owner's "$1 at a time" scalping idea and the fast-trading cost floor (2026-12-11)

Descriptive study requested by the owner; no strategy is registered or promoted, and the trial count is unchanged.
Scripts: `scripts/research/scalp_sim.py`, `scripts/research/scalp_cost_floor.py`. Binance 1-minute bars for
BTCUSDT, ETHUSDT and SOLUSDT, 2020-2024; each file's checksum is verified, and nothing from 2025 is used.

## The rule as simulated

- Each day in a 12-hour window (12:00-24:00 UTC), buy $100. Sell at +1% (the $1), then buy again at once.
- Profit is withdrawn, so every trade uses $100.
- Costs are 0.14% per side (the bot's registry), and also 0.
- Three versions:
  - **A:** -1% stop.
  - **B:** no stop; sell at the window end.
  - **C:** never sell at a loss.

| Average per month, 5 years (registry costs) | BTC | ETH | SOL |
|---|---|---|---|
| A: -1% stop | -$63 | -$90 | -$203 |
| B: sell at window end | -$16 | -$18 | -$31 |
| C: never sell at a loss | +$2.6 | +$2.9 | +$5.3 |
| A with zero costs | +$2.2 | +$1.2 | -$5.3 |

- **A** wins about half its trades. At these costs it has no positive months (0 of 51 on each coin).
- **B** wins 60-75% of trades but loses overall: a few bad days cost more than many $1 wins. It was
  positive in 3-6 of 51 months.
- **C** shows "100% wins", but $100 sat in a losing coin for up to 849 (BTC), 1149 (ETH) and 1111 (SOL)
  days. It made almost nothing in 2022-2023, and it depends on the coin eventually recovering (LUNA and FTT
  never did).

## The cost floor

- Delay from this PC to Binance: about 0.25 s per request (api.binance.com), 0.7 s for the public data host.
- Spreads: about 0.01 in price, under 0.02% on BTC, ETH, SOL and XAUT. Fees dominate: 0.1% per side on the
  standard tier.
- Win rate needed to break even if wins and losses are the size of the typical move:

| Holding time | BTC | ETH | SOL |
|---|---|---|---|
| 1-15 min | impossible | impossible | impossible (86% at 15 min) |
| 1 hour | 90% | 82% | 68% |
| 4 hours | 70% | 65% | 59% |
| 1 day | 57% | 55% | 53% |

**Conclusion.** At retail fees, any holding time under about an hour cannot pay its costs, however fast
the decision. Speed is not the bottleneck; fees are. Fast trading needs near-zero fees (market-maker or VIP
tiers), which a small account cannot get.
