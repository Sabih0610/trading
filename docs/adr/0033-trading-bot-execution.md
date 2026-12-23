# ADR 0033: Trading bot execution layer

- Status: accepted (owner direction 2026-12-06, decisions D-0066 and D-0067)
- Context: 243 registered trials found no passing strategy. The owner asked for a finished bot that
  trades, starting with paper and Binance Spot Testnet, with real money behind an owner-only switch.

## Decision

One deterministic engine (`tb.execution.engine.TradingEngine`) behind a small `Broker` protocol:

| Piece | Module | Notes |
|---|---|---|
| Public market data | `execution/market_data.py` | Key-free `data-api.binance.vision`; allowlisted hosts only |
| Paper broker | `execution/paper.py` | Book price ± registry slippage, registry fee, 1m-kline stop simulation with gap fills at the open |
| Spot adapter | `execution/binance_spot.py` | The only order code; Testnet by default, live only after the go-live gate |
| Live signals | `execution/live_signals.py` | Same SwingFeatures arithmetic and frozen signal table as the backtest |
| State | `execution/state.py` | SQLite (WAL, `synchronous=FULL`), Decimal-as-text |
| Gate and config | `execution/config.py` | `config/live.yaml`; 30-day minimum is compiled |
| CLI and task | `jobs/bot.py`, `scripts/bot/*.ps1` | `tb bot run/status/trades/kill/resume` |

Decision parity: the engine reuses `swing_portfolio._choose`, `initial_exit_plan`,
`passes_cost_filter`, `chandelier_exit`, `holding_deadline`, the unchanged `RiskManager` and
`AccountCircuitBreaker`. The backtest's "decide at the close, fill at the next open" becomes "decide
60 seconds after 00:00 UTC and send the order immediately".

Live-only safety:

- Resting `STOP_LOSS_LIMIT` at the venue (limit 0.5% under the stop), plus a backup stop every tick.
- Circuit breaker every tick, not only at the close.
- Write-ahead order intent with a unique client id; an unknown outcome blocks all other actions
  until the venue confirms or the 2-minute grace period ends.
- Reconciliation against venue balances; a kill-switch file; a single-instance OS lock per mode.
- Entries are skipped more than `entry_window_minutes` after the close; exits are always retried.

## Consequences

- The forbidden-surface test has exactly one reviewed exception line (D-0066).
- Live 2025+ prices exist only in memory and in the bot's own state database, never in the research
  data root. Forward results are evidence, not tuning input.
- Known gaps: the paper broker fills a triggered stop at the stop, or at the open if the price gapped
  through it; it does not model a stop-limit that misses fills. A fee paid in BNB is not
  deducted from the bot's cash. Testnet prices can diverge from mainnet.
