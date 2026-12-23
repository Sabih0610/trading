# Review: trading bot (branch `claude/live-trading-bot`, 2026-12-06)

Template: `prompts/REVIEW_CLAUDE.md`. Scope: `src/tb/execution/`, `src/tb/jobs/bot.py`, the
`SwingFeatures` holdout hook, `config/live.yaml`, the allowlist change in `config/assets.yaml`, the
forbidden-surface exception, scripts and docs.

**Caveat:** Claude built this code and reviewed it. AGENTS.md expects a different builder and
reviewer. A second, independent review is still required (see the review queue).

## Verdict

Ready to run in **paper** and **Testnet**. Real money stays locked by design. One blocker was found
and fixed during review; no blocker is open.

## Rule checks (AGENTS.md)

| Rule | Result |
|---|---|
| Spot only; no futures, margin, loans, staking, earn or transfer endpoints | Pass. The adapter calls only `order`, `account`, `exchangeInfo`, `ticker/bookTicker`, `time` and `myTrades`; a test pins this exact path set. The scan exception is one exact line in one file; three tests show it cannot spread. |
| Long-only | Pass. The engine's only BUY is an entry while flat. Sales are capped at owned quantity in the engine, the paper broker and the adapter (which checks the balance before sending). Randomized test: sold ≤ bought on every path. |
| RiskManager has the final say | Pass. Every entry goes through the unchanged `RiskManager.evaluate_entry`, with the venue's live lot and notional filters. No config ceiling was widened. |
| Risk ceilings | Pass. 0.5% planned risk (0.25% for XAUT), 2% daily loss and 5% peak drawdown, checked every minute on marked equity; one position; 10-day cap enforced every tick. |
| XAUT weekend entries | Pass. Blocked by the engine and by `check_session`; tested. |
| Secrets | Pass. Keys come only from `.env`; HMAC secrets never appear in URLs or logs (tested); Telegram failures never log the token (tested). |
| 2025+ holdout | Pass with a documented exception (D-0067). Research `SwingFeatures` still refuses 2025 (tested). `LiveSwingFeatures` lifts it for live klines held in memory. The execution package imports no research-data loader (tested). |
| No lookahead | Pass. Only fully closed candles are used, on the venue clock (tested: the in-progress daily bar is excluded). |
| 30 days of paper before real money | Pass. Compiled minimum of 30 recorded operating days in the go-live gate (tested). |

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| B-1 | blocker | After a timed-out entry that the venue had actually filled, the retried daily decision could buy a second time. Only the RiskManager's drawdown check blocked it, and only because the cash spent looked like a loss. | **Fixed**: the engine refuses to enter while a position or pending order exists. A mutation test shows the scenario test now fails if this guard is removed. |
| B-2 | major | The strategy has no proven edge (D-0060: insufficient evidence; trial 9 is a frozen informational pick). | Accepted by the owner for forward evidence (D-0067). Do not read paper profit as validation. |
| B-3 | major | Same-agent build and review. | Open: needs an independent reviewer. |
| B-4 | minor | Paper fills a triggered stop at the stop price, or at the minute's open on a gap. It does not model a real stop-limit that the market skips past. | Documented. On the venue, the bot's backup stop sells at market if the price is below the stop and the stop order has not filled. |
| B-5 | minor | A commission paid in BNB is not deducted from the bot's cash ledger. | Documented. The default fee asset is the traded asset or USDT. |
| B-6 | minor | Raising a trailing stop cancels the old order before placing the new one, which leaves a gap of a few seconds without a venue stop. | Accepted. The backup stop covers this gap while the bot runs. |
| B-7 | minor | Testnet prices can differ from mainnet. A stop computed from mainnet signals can be "already crossed" on Testnet. | Handled: if the venue rejects the stop because it would trigger immediately, the bot sells at market. |
| B-8 | minor | If the bot is down for more than `entry_window_minutes` after 00:00 UTC, it skips that day's entry. | Deliberate: no late entries at a different price than the backtest. Exits are always retried. |
| B-9 | minor | The bot's cash allocation is set once, at first start (`min(capital_cap_usdt, free USDT)`). | Documented. A cap change after start needs a fresh state folder. |
| B-10 | minor | `docs/state/progress.json` had tab characters in place of `\t` in two Windows paths. | Fixed. |

## Tests added (independent of any builder tests)

- `tests/scenario/test_live_bot_engine.py` (19): risk-sized entry with a resting stop; idempotent
  ticks and restarts; timeout after the fill (exactly one buy); an order that never reached the
  venue; a stop at about −1 R; a gap through the stop filled at the open (R < −2, reported honestly);
  the 10-day cap; trend exit with no same-close re-entry; a trailing stop that only rises and is
  never duplicated; kill and flatten; missed entry window; XAUT weekend block; asset allowlist;
  reconcile halt; the daily-loss circuit and its UTC reset; long-only paper broker; state round
  trip; a randomized property (cash equals the venue balance, holdings cover the position,
  sold ≤ bought, bounded R).
- `tests/unit/test_live_bot_components.py` (36): adapter host selection, HMAC signature, long-only
  pre-checks, stop order shape, rejection and throttle mapping, path allowlist, clock offset; market
  data host allowlist, filter parsing and floor rounding, malformed and unordered klines; config
  rejection of unsafe values; every go-live condition; live and research feature parity before
  2025; the research holdout still enforced; no unfinished bar; the holdout lift confined to one
  module; no research-loader imports; Telegram failure safety.
- `tests/scenario/test_forbidden_endpoints.py` (+5): the exception is exact, single-file and still
  scanned for every other surface.

## Existing tests changed (owner policy D-0066, not weakened)

| Test | Change | What still holds |
|---|---|---|
| `tests/unit/test_crypto_strategy_retirement.py` | The BTC/ETH/SOL allowlist must now equal exactly `("swing_rotation",)` instead of empty (D-0051 superseded) | Every retired Stage 3 crypto strategy and all 162 frozen cells are still refused; every asset-schema guard is unchanged |
| `tests/review/full_audit/test_security.py` independent order scan | Removes only the one exact reviewed adapter line before scanning | All other patterns still scan the adapter; the line must appear exactly once |
| `tests/review/full_audit/test_security.py` query-string scan | In the adapter only, the Binance HMAC `signature` parameter is allowed in the query | API keys, secrets and tokens stay banned from query strings everywhere; the key travels only in a header (component test) |
| `tests/scenario/test_forbidden_endpoints.py` | One exact reviewed line, plus 5 tests that it cannot spread | Every other forbidden surface |

A first dashboard version imported the execution package. Two existing guard tests caught it, and
the page was rewritten to read the bot database through a read-only SQLite connection. Those guard
tests were not changed.

Two failures in the first full run were environmental and passed on rerun: the git-history credential
scan hit its 120-second git timeout, and one Hypothesis property test in `test_silver_market.py`
failed once.

## Gate

See the commit message for the final gate numbers (ruff, ruff format, mypy strict on `src/`, full
pytest). The real paper smoke tick on 2026-12-06 read all four markets from Binance public data in
4.4 s and correctly took no entry (all four in a weekly downtrend).
