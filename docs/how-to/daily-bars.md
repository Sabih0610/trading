# Broad daily history (many markets, pre-2025)

Daily price history for many markets: crypto, US stocks and ETFs, forex, metals, stock indices,
energy and other commodities (decision D-0069). Its job is **robustness research**: checking
whether a frozen rule (for example swing trial 9) still works on other markets and older years.
It never trains or tunes a rule and is never a live trading input. The 2025+ final test stays
locked: no row known on or after 2025-01-01 is kept, and raw files that would contain one are
never written.

## Sources

| Dataset id | Provider | What | Bars | Licence evidence |
|---|---|---|---|---|
| `daily-crypto-binance-2017-2024` | Binance Vision | ~25 USDT pairs, including delisted ones | daily OHLCV | Vision terms PDF (CC BY-NC-SA; **live trading use of the data or models built from it is not allowed**, so any finding must be re-checked on Kraken before real money) |
| `daily-crypto-kraken-2013-2024` | Kraken | BTC, ETH, SOL and others vs USD | daily OHLCV | Kraken OHLCVT support page (you download the files) |
| `daily-us-stocks-tiingo-2000-2024` | Tiingo | ETFs and large US stocks | daily OHLCV, split/dividend adjusted | Tiingo Terms of Use (updated 2026-12-03): **needs the paid Power plan**, see below. Not acquired yet |
| `daily-fx-metals-indices-histdata-2010-2024` | HistData | 20 FX pairs, gold, silver, 6 stock indices, WTI and Brent | daily OHLC from 1-minute bars, closing 17:00 New York | HistData homepage and FAQ (personal use, download slowly) |
| `daily-energy-eia-1986-2024` | US EIA | WTI, Brent, Henry Hub gas, heating oil, gasoline, propane | daily close only | EIA copyright page (US public domain) |
| `daily-commodities-worldbank-1960-2024` | World Bank Pink Sheet | ~30 commodities | monthly close only | World Bank data licence (CC BY 4.0) |

Close-only series (EIA, World Bank) are context, not tradable bars: they cannot be used where a
rule needs the day's high and low.

## Run it

Data commands refuse to run from a checkout that has a `.env`. Use the credential-free research
worktree (see [private data root](private-data-root.md)), at a committed version:

```powershell
git -C 'F:\trading bot' worktree add --detach 'F:\trading-research' claude/live-trading-bot
Set-Location -LiteralPath 'F:\trading-research'
uv sync --locked
$py = '.\.venv\Scripts\python.exe'
& $py -m tb.ingest.daily_bars_cli --root 'F:\trading-data' register --proposal 'work/research/proposals/daily-crypto-binance-2017-2024.json'
& $py -m tb.ingest.daily_bars_cli --root 'F:\trading-data' build daily-crypto-binance-2017-2024
& $py -m tb.ingest.daily_bars_cli --root 'F:\trading-data' status
```

A build is resumable: every source file is fetched once, hashed and kept, so rerunning after an
interruption only fetches what is missing. A unit that fails (network, a bad file) is listed in
the quality report as `units_failed` and retried on the next run; a kept file that no longer
matches its hash stops the build.

Speed: Binance about 15 minutes; HistData about an hour (it waits between files); Tiingo about
75 seconds per ticker (free tier allows 50 requests an hour), so about 1.5 hours for 70 tickers.

### Tiingo (US stocks and ETFs): paid plan only

Tiingo's Terms of Use (version updated 2026-12-03, sections 1.6 and 1.7) do **not** allow this use
on the free Starter plan: Starter users may not save Tiingo data (or anything derived from it) to
any disk, and Starter plans do not include the right to backtest. The **Power plan** (about
30 USD a month, individual) allows storing the data and backtesting your own models for your own
trading while the subscription is active. If you cancel or downgrade, you must delete every Tiingo
file, including backups. So:

1. Decide whether US stock history is worth the subscription. Until then, HistData's S&P 500 and
   Nasdaq 100 index bars cover the US market as a whole.
2. If yes: subscribe to Power, copy your API token, and in the research shell only (never in a file
   in the repo): `$env:TIINGO_API_KEY = '<token>'`.
3. Register the Tiingo proposal, then build `daily-us-stocks-tiingo-2000-2024`.
4. If you ever cancel: delete `data/*/daily_bars/daily-us-stocks-tiingo-*` in the data root **and
   in the backup**.

The key is sent in a request header, never in a URL, and is never written to disk. Do not paste
Tiingo prices into an AI chat: their terms restrict sending the data to AI services.

### Kraken files

Kraken publishes full-history OHLCVT files from its support page "Downloadable historical OHLCVT
data". Download the complete ZIP in your browser, extract only the `<PAIR>_1440.csv` (daily)
files you need into a folder **outside** the repo and the data root (for example
`F:\kraken-ohlcvt`), then:

```powershell
& $py -m tb.ingest.daily_bars_cli --root 'F:\trading-data' build daily-crypto-kraken-2013-2024 --source-dir 'F:\kraken-ohlcvt'
```

Only the pre-2025 rows are stored; the original files stay where you put them.

## Where it lands

- Bronze: `data/bronze/daily_bars/<dataset-id>/` (raw files where the source can only hold
  pre-2025 rows; otherwise a pre-2025 extract)
- Silver: `data/silver/daily_bars/<dataset-id>/<generation>/bars.parquet` with columns
  `instrument, day, open, high, low, close, volume, known_at`
- Quality: `reports/data_quality/daily_bars/<dataset-id>/<generation>.json` (rows, first and last
  day and gaps per instrument, missing and failed source files)
- Pointer: `data/manifests/daily_bars/<dataset-id>/current.json`

Read Silver in code with `tb.silver.daily_bars.load_silver(root, dataset_id, now)`; it rechecks
the approval, retention and checksum first.

## Honest limits

- **Survivorship bias.** The instrument lists were chosen in 2026, so they lean towards markets
  that survived and grew. Delisted crypto pairs (LUNA, FTT, BCC, VEN) are included on purpose,
  but there is no free survivorship-free US stock list. Treat good results on today's big names
  with suspicion.
- **known_at** is when a bar was surely public: crypto at the next UTC midnight, US stocks at
  20:00 New York, HistData at 17:00 New York, EIA ten days later (it posts weekly), World Bank ten
  days after month end. Research code must use it to avoid lookahead.
- Tiingo prices are adjusted backwards for later splits and dividends: returns are right, but
  price levels before an adjustment are not what traded that day.
