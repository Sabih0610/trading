# Run the trading bot

The bot trades the frozen **swing rotation trial 9** strategy on Binance spot: BTC, ETH, SOL and
XAUT against USDT, long only, one position at a time (decisions D-0066, D-0067).

> **Honest status.** No strategy in this project has passed its registered test (D-0060). Trial 9
> is the best-looking candidate (about +0.13 R per trade in 2024, roughly 1–2 trades a month), but
> that is not proof of an edge. Run the bot to collect forward evidence. Do not expect profit.

## Modes

| Mode | What happens | Needs |
|---|---|---|
| `paper` (default) | Simulated fills at real Binance public prices, with fees and slippage | Nothing; no keys |
| `testnet` | Real orders on Binance **Spot Testnet** (play money) | `BINANCE_TESTNET_API_KEY` and `BINANCE_TESTNET_API_SECRET` in `.env` |
| `live` | **Real money.** Locked; see [Going live](#going-live) | Everything below |

Each mode keeps its own state in `work/live/<mode>/` (git-ignored): `state.sqlite`, `bot.log`, and
the optional `KILL` file.

## Start it

```powershell
uv run tb bot run --once          # one cycle, then exit (check it works)
uv run tb bot run                 # keep running; Ctrl+C stops it
uv run tb bot run --mode testnet  # Testnet instead of paper
```

To keep it running across reboots, register a scheduled task (one per mode):

```powershell
pwsh -NoProfile -File '.\scripts\bot\install-bot-task.ps1' -Mode paper
```

Only one bot per mode can run at a time; a second copy exits immediately.

## Watch it

```powershell
uv run tb bot status      # cash, open position, halts, recent events
uv run tb bot trades      # closed trades with P&L and R multiple
```

## A second strategy (extra paper accounts)

`config/live.yaml` lists extra **paper-only** accounts under `paper_accounts`. Each runs another
frozen trial with its own 1000 USDT and state folder (`work/live/paper-<name>`), so strategies never
compete for the single position slot. The shipped one is `breakout20`: swing trial 0, a breakout
above the 20-day high with a 1.5 ATR stop (D-0068).
The third, `volume20`, is the same breakout taken only on a day whose volume is above 1.5 times the
average of the 20 days before it (`volume_confirm: true`; D-0074, D-0075).

```powershell
uv run tb bot run --mode paper --account breakout20
pwsh -NoProfile -File '.\scripts\bot\install-bot-task.ps1' -Mode paper -Account breakout20
uv run tb bot report --account breakout20
uv run tb bot run --mode paper --account volume20
pwsh -NoProfile -File '.\scripts\bot\install-bot-task.ps1' -Mode paper -Account volume20
uv run tb bot compare      # every account side by side
```

### The weekly crypto/gold rotation (`rotation`)

The fourth paper account runs a different strategy, `trend_rotation`. It is the first rule to pass a
pre-registered test (D-0079; `reports/research/crypto-gold-rotation.md`).

**Each week:**

- **When:** at the **Friday 00:00 UTC** daily close.
- **What it buys:** every coin among BTC, ETH and SOL whose close is above its 200-day average, in
  equal weights. If none is, it buys XAUT when gold is above its own 200-day average. Otherwise it
  holds USDT.
- **Size and stop:** the RiskManager sizes each position at 0.5% risk (XAUT 0.25%), never above its
  weight. Each gets a resting stop 1.5 × ATR(14) below entry.
- **The next Friday:** it sells everything and buys again.
- **Other days:** it only protects the positions. It records a decision every day.

**Owner-approved paper-only limits (D-0080):**

- Up to **4 positions** at once.
- A **15% fall from the peak** halts it.
- Everything else matches the other accounts: 2% daily loss, 1.0× exposure, 10-day cap, no XAUT
  weekend entries.
- The global limits in `config/risk.yaml` are unchanged: one position, 5% peak halt.
- These limits can never apply to testnet or live: the config and the engine both refuse.

```powershell
uv run tb bot run --mode paper --account rotation
pwsh -NoProfile -File '.\scripts\bot\install-bot-task.ps1' -Mode paper -Account rotation
uv run tb bot status --account rotation
```

## Is it working? (judging the results)

```powershell
uv run tb bot report      # win rate, R per trade, profit factor, drawdown, verdict
```

- **R** is the profit or loss of a trade divided by the amount it planned to risk. +1 R means it
  won what it risked; -1 R means the stop was hit as planned. Mean R above zero, after costs, is
  what an edge looks like.
- **Profit factor** is gross profit divided by gross loss; above 1 means the winners outweigh the
  losers.
- The **95% range** shows how far the true mean R could be from today's average. The verdict says
  "positive edge" only when the whole range is above zero, and gives no verdict at all before
  20 closed trades (the registered threshold). At 1–2 trades a month, expect that to take about a
  year in paper. Treat any result before then as possibly luck.
- The report also compares the bot with the frozen 2024 backtest (+0.13 R per trade, profit factor
  1.93, about 21 trades a year). The dashboard's Trading Bot page shows the same numbers.

The dashboard (`scripts/run-dashboard.ps1`) has a read-only **Trading Bot** page with the equity
curve, the open position, trades and events. Telegram alerts are sent for entries, exits, stops and
halts if `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set; without them, alerts go to the log.

## Stop it

```powershell
uv run tb bot kill              # no new entries; the open position keeps its stop
uv run tb bot kill --flatten    # also sell the open position at market
uv run tb bot resume            # remove the kill switch and clear a halt
```

`resume --clear-peak` also clears the 5% peak-drawdown latch. Use it only after you have looked at
why the bot lost 5%.

## What the bot does every minute

1. Asks the venue what happened to any order whose outcome was unknown (for example after a
   timeout or a crash), before doing anything else, so it never buys twice.
2. Checks the resting stop order. If it filled, it books the exit; if it is missing, it places it again.
3. Reconciles: the venue must hold at least the quantity the bot thinks it owns. If not, the bot
   halts new entries and alerts you.
4. Marks the position to the bid price after costs and runs the circuit breaker: a 2% daily loss
   or a 5% drop from the equity peak sells the position and blocks new entries. The daily halt
   clears at 00:00 UTC; the peak halt stays until you clear it.
5. Applies a backup stop (sells if the bid is at or below the stop) and the 10-day holding cap.
6. Once per day, 60 seconds after 00:00 UTC, reads the completed daily and weekly candles and
   applies the frozen backtest rules: trail the stop at 3 ATR (never lower), exit if the weekly
   trend is lost, and, if flat, enter the asset with the strongest 12-week momentum whose
   pullback-to-SMA20 signal fired. The RiskManager sizes the entry to at most 0.5% of the bot's
   equity at risk (0.25% for XAUT). No new XAUT entries are made on weekends. If the bot was down
   for more than 2 hours after the close, it skips that day's entry rather than entering late.

The bot only uses up to `capital_cap_usdt` (default 1000 USDT) of the account, and it only sells
what it bought.

## Settings

Edit `config/live.yaml` (only a human may). The main settings are `mode`, `capital_cap_usdt`,
`symbols`, `entry_window_minutes` and `stop_limit_buffer_bps`. Risk limits stay in
`config/risk.yaml` and the asset list in `config/assets.yaml`.

## Testnet keys

1. Log in at <https://testnet.binance.vision> with GitHub and create an HMAC API key.
2. Put the key and secret in `.env` as `BINANCE_TESTNET_API_KEY` and `BINANCE_TESTNET_API_SECRET`.
3. Run `uv run tb bot run --mode testnet --once`.

Testnet prices can differ from the real market. Signals always come from real (mainnet) public
prices; Testnet only executes the orders.

## Going live

Real-money mode refuses to start unless **all** of these hold:

1. `live_trading_enabled: true` and `mode: live` in `config/live.yaml`.
2. `BINANCE_API_KEY` and `BINANCE_API_SECRET` are in `.env`. Create the key with **spot trading
   only**: no withdrawals, no other products, and restricted to your IP address.
3. At least 30 days of paper or Testnet operation are recorded (AGENTS.md §1).
4. You sign the go-live file. `uv run tb bot go-live-template` prints it and its location
   (`work/live/live/GO-LIVE.json`). Its `capital_cap_usdt` must be at least the cap in the config.

Start small. The bot can lose the whole capital cap, for example through a price gap past the
stop, a venue outage, or simply because the strategy has no edge.

## Running the paper accounts on GitHub (laptop off)

The job `.github/workflows/paper-bot.yml` runs all paper accounts three times each morning, at 00:07,
00:37 and 01:13 UTC (05:07, 05:37 and 06:13 in Pakistan). One run is enough; the others cover late or
skipped starts, and repeats change nothing (D-0083).

1. Push the branch and merge it into `main`. GitHub only runs schedules from `main`.
2. Run once: `pwsh -NoProfile -File scripts/bot/start-cloud-paper.ps1`. It copies the laptop's paper accounts
   to GitHub, switches the job on and starts the first run.
3. Open the repository's **Actions** tab, then **Paper bot**. Each run shows a table with days and equity.

- **Public:** the repository is public, so the paper results are too. They hold no keys or personal data.
- **Failed run:** GitHub marks it red. The next run continues from the last saved state.
- **Stop it:** `gh variable set PAPER_BOT_APPROVED --body false`. A kill file on the laptop does not reach it.
- **Limits:** starts can be late or skipped; entries are refused after 02:00 UTC. GitHub switches schedules
  off after 60 days without repository activity, and deletes saved state after 90 days without a run.
- **After adding or renaming a paper account** the job refuses the old state until it is seeded again.
- **Laptop bots** are separate copies. Compare both for a few days before removing the laptop tasks.
- Real-money mode can never run here.
