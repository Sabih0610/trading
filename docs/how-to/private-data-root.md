# Private data root

Since 2026-12-06 (decision D-0065), all genuine, git-ignored research data and its rights evidence live in
**one private data root outside git**:

| Location | Purpose |
|---|---|
| `F:\trading-data` | The private data root: `data/` (bronze/silver/gold plus manifests), `work/` (rights evidence, research registry, artifacts, Stage 3 private results, gate logs), `reports/` (private data-quality details), `logs/` |
| `C:\trading-data-backup` | Backup on a **different physical disk** (C: is the NVMe drive; D:, E: and F: share one HDD) |
| `F:\trading-p11d` | The dedicated sealed XAUT collector checkout. **Not** part of the data root: files under `data/bronze/forward_sealed/` must never be opened, hashed, scanned or copied (see [sealed collector](sealed-xaut-collector.md)) |

Before this, the data was scattered across task worktrees (`trading-p11e`, `-p11i`, `-p11k`, `-p12a`), so
deleting a worktree folder could destroy irreplaceable rights evidence. The move is recorded file by file,
with SHA-256 hashes, in `F:\trading-data\work\consolidation\consolidation-2026-12-06.json`.

## What is in it

| Registry (`work/research/registry/…`) | Dataset | Source |
|---|---|---|
| `vision/binance-vision-spot-1m-2020-2024.json` | BTCUSDT, ETHUSDT, SOLUSDT 1m spot klines, 2020–2024 | Binance Vision (P11e) |
| `vision/binance-vision-paxg-1m-2023-12-2024.json` | PAXGUSDT 1m, Dec 2023 – Dec 2024 (data-only gold proxy) | Binance Vision (P11k) |
| `forex/histdata-xauusd-eurusd-m1-2020-2024.json` | XAUUSD and EURUSD M1 (data-only) | HistData (P11e) |
| `treasury/us-treasury-par-yield-2020-2024.json` | US Treasury par yields | US Treasury (P11i) |
| `sec_fsds/sec-fsds-2019q3-2024q4.json` | SEC Financial Statement Data Sets, AAOIFI screen inputs | SEC EDGAR (P12a) |
| `cftc_cot/cftc-cot-gold-2016-2024.json` | COMEX gold Commitments of Traders | CFTC (P12e) |
| `daily_bars/daily-*.json` | Broad daily history: crypto, US stocks/ETFs, FX, metals, indices, energy, commodities | Six providers, see [daily bars](daily-bars.md) (D-0069) |

Also present: the daily/weekly `swing-v1` gold layers (P11n), Stage 3 private results under
`work/stage3/` (P11f, P11g, P11p; never rerun these batches), and the SEC contact file
`work/config/sec-user-agent.txt`. All six registries were verified loadable, with rights and retention
intact, from the new root on 2026-12-06.

## Using it

The data CLIs take `--root`. They refuse to run when a `.env` exists in the root or in the code checkout,
so run them from a **credential-free checkout** (no `.env`), never from the owner checkout:

```powershell
git -C 'F:\trading bot' worktree add 'F:\trading-research' main   # once; never put a .env in it
Set-Location -LiteralPath 'F:\trading-research'
uv sync --locked
.\.venv\Scripts\python.exe -m tb.ingest.history.vision_cli --root 'F:\trading-data' status
```

`tb.backtest.swing_stage3` now takes `--data-root` (the PAXG validation set is in the same root). Its
registered P11p result already exists, so the runner refuses to execute again, by design.

## Rules

- Never commit anything from the data root, and never add a `.env` to it.
- Never copy data into the owner checkout (`F:\trading bot`), and never edit bronze files.
- Rights and retention expire as recorded in each registry. Do not extend them; delete expired data on
  schedule.
- Keep 2025+ data out (the code refuses it); the sealed XAUT archive stays in `F:\trading-p11d`.

## Refreshing the backup

After any genuine build, refresh and verify the backup:

```powershell
robocopy 'F:\trading-data' 'C:\trading-data-backup' /MIR /COPY:DAT /DCOPY:T /R:1 /W:1 /NFL /NDL /NP
```

Exit codes 0–7 mean success (1 = files copied). `/MIR` deletes backup files that no longer exist in the
source, so check the source is complete first. An offline copy (external disk) is still recommended.
