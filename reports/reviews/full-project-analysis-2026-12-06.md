# Full project analysis (2026-12-06)

Reviewer: Claude, at the owner's request ("analyse everything so we can complete the project").
Scope: the whole repository on `main` at `5a909c3` (2026-11-09), its 12 worktree folders on `F:\`, the
machine state (data, scheduled tasks, `.env` names only), and every living document. Method: I read the
living docs and the P11–P12 reports myself, five parallel read-only reviews covered all 240 source modules
and the tests/scripts/docs, and the quality gate ran in a clean clone without a `.env`. Findings marked
**(verified)** I confirmed in the code myself. All other findings come from the reviewers' line-by-line reads
and should be confirmed before fixing.

The analysis itself changed nothing. Stage 0 housekeeping (§3) followed on the same branch at the owner's request; see `PROGRESS.md` and decision D-0065.

---

## 0. Bottom line

1. **The research platform is real and well built:** about 45k lines of strictly typed source and about 26k
   lines of tests. Lint, format and strict mypy are clean. Data pipelines, rights gating, the holdout lock,
   no-lookahead proofs and a deterministic risk manager all exist and are tested.
2. **There is no trading bot yet.** `src/tb/execution/` and `src/tb/jobs/` are empty. No code places, tracks or
   reconciles an order on any venue. There is no live decision loop, no scheduler, no alerting and no broker
   client (IBKR or signed Binance). The paper lab accepts only synthetic fixtures, by schema.
3. **No strategy has an edge yet:** 243 registered trials (162 intraday crypto: 0 pass; 54 intraday gold:
   0 promising; 27 swing: insufficient evidence).
4. **One methodology flaw (verified) biased those verdicts toward "insufficient evidence".** The 5%
   peak-drawdown latch never resets inside a multi-year training replay, so a cell stops trading for years
   after its first drawdown. See §4, finding M-1.
5. **The latest direction is US halal stocks on an IBKR cash account** (owner-approved 2026-11-08). The
   SEC/AAOIFI screen inputs (P12a), the cost/settlement model (P12b) and the CFTC gold data (P12e) are built.
   Price data (stage S2), the strategies (P12d is a draft only) and any IBKR code do not exist.
6. **The machine moved drives (E:/D: → F:).** Every worktree link, the `.venv`, the pre-commit hook and one
   hard-coded path are broken. PowerShell 7 is not installed. The sealed XAUT recorder is no longer
   scheduled. The living docs stop at 2026-11-06.
7. **The test suite is healthy:** 1976 pass. The 41 failures on this PC are caused only by the 260-character
   path limit and the missing PowerShell 7 (§2.1).

Completing the project therefore means three things: **find an edge**, **build the bot around it**, and
**prove it forward on paper**. A sequenced plan is in §8.

---

## 1. What has been built (phase history)

| Era | Phases | Result |
|---|---|---|
| Foundation | P00–P05 | Bootstrap, asset registry plus Shariah gate, history download, calendar/news, silver cleaning, causal feature engine |
| Engine | P06–P09.5 | Bar backtester plus RiskManager, strategies A–E plus scenarios, ML library (unwired), decision ledger plus veto-only AI arena, safety hardening |
| Evidence | P10–P11b | Read-only dashboard, MT5/Twelve Data/cTrader/OANDA read-only feed research (none qualified for genuine use), shadow research engine, Offline Paper Lab (fixtures only) |
| Data | P11c–P11e, P11i, P11k, P11n | Rights-gated local research, sealed XAUT forward capture, pre-2025 FX/gold/crypto medallion, Treasury yields, PAXG, daily/weekly bars |
| Stage 3 | P11f, P11g, P11p | 243 registered trials: no pass (see §0.3) |
| Infra fixes | P11h, P11j, P11m, P11o | Venue veto, audit fixes, ≤10-day multi-day holding, chart-signal library |
| US stocks | P12a, P12b, P12d (draft), P12e | SEC FSDS → point-in-time AAOIFI inputs; IBKR costs, T+1 and purification maths; strategy pre-registration draft; CFTC COT gold positioning (study not registered) |

Not started: P12 (Testnet execution), P13 (learning loop), P14 (30-day forward paper), US stages S2, S4 and S5.

---

## 2. Health check (2026-12-06)

| Check | Result |
|---|---|
| Git | `main` = `origin/main` (0 ahead/0 behind). One local anomaly: `reports/backtests/P06-toy-20261021/` is unreadable (ACL left over from the move), so `git status` shows 7 tracked files as deleted. Fix the ACL; do not commit the deletions. |
| Ruff lint | Pass |
| Ruff format | Pass (710 files) |
| Strict mypy | Pass (240 source files) |
| pytest (full, clean clone, no `.env`) | 1976 passed, 24 failed, 17 errors, 11 skipped, 3 live deselected (6 min). **All 41 failures are environmental**; see §2.1 |
| `.env` (names only) | Every key is **empty** except `OLLAMA_HOST`. No Binance, IBKR, Tiingo, Telegram or AI keys. |
| Scheduled tasks | **None.** `TradingBot-P11d-Sealed-XAUT` is gone. The recorder's health file was last written 2026-11-14. |
| Hosted CI | Never activated (needs `OFFLINE_CI_APPROVED_FREE_RUNNER` and a public repo); 176 of 227 commits carry `[skip ci]`. |

### 2.1 Test suite

The first run gave 1976 passed, 24 failed, 17 errors. I traced both causes:

1. **Windows 260-character path limit.** `LongPathsEnabled = 0` on this PC. Medallion tests write
   `.<64-hex>.<ext>.<32-hex>.tmp` files deep under `AppData\Local\Temp\pytest-of-…`, which overflows
   MAX_PATH and fails with `FileNotFoundError` (treasury, vision, swing, PAXG, MT5, OANDA, broker evidence,
   RC rights). Rerunning those files with `--basetemp=C:/t/pt` made them pass.
2. **PowerShell 7 is not installed** (only Windows PowerShell 5.1). `onboarding/private.py:73`
   (`require_private`) and `tests/unit/test_medallion_script.py:39` call `pwsh`. That accounts for the 13 cTrader
   onboarding errors/failures and 2 medallion-script failures that remained.

The earlier record (1772 passed, 0 xfail on 2026-11-04) was made on a machine with PowerShell 7 and a short
repo path. **No code regression was found.** Operator fixes: install PowerShell 7
(`winget install --id Microsoft.PowerShell -e`; every `scripts/*.ps1` needs it), and either enable long
paths or run pytest with a short `--basetemp`. A builder fix would set a short `basetemp` in the pytest
config, or shorten the temp names, so the suite does not depend on the machine.

---

## 3. Environment breakage after the drive move (operator work, about half a day)

> **Done 2026-12-06** except the administrator-only items (long paths, recorder boot trigger, locked leftovers, P06 ACL), which are collected in `scripts/admin/stage0-admin.ps1`. Private data now lives in `F:	rading-data`, with a backup in `C:	rading-data-backup` ([how-to](../../docs/how-to/private-data-root.md)).

| Item | Problem | Fix |
|---|---|---|
| 12 git worktrees | Registered at `D:/…` (now an empty drive). Each `F:\trading-*\.git` points at `D:/trading bot/.git/worktrees/…`. All are "prunable". | `git worktree repair` with the F: paths, or prune the ones no longer needed (most branches are merged). |
| Git ownership | Repo is owned by an old SID, so plain `git` refuses ("dubious ownership"). | `git config --global --add safe.directory "F:/trading bot"` (owner decision), or take ownership. |
| `.venv` | Editable install points to `E:\trading bot\src`. The same applies in `F:\trading-p11d\.venv`. | `uv sync --locked` in each checkout that is still used. |
| Pre-commit hook | `.git/hooks/pre-commit:7` calls `E:\trading bot\.venv\…`. | `pre-commit install` again. |
| Hard-coded path | `src/tb/backtest/swing_stage3.py:453` uses `Path("E:/trading-p11e")`, which breaks the AGENTS.md path rule. | Resolve from the repo root or from configuration. |
| Docs/skills | 30 tracked files and both `trading-bot-rules` skills say `E:\trading bot`. | Text update. |
| Private data scattered | Genuine data lives only in worktree folders: `trading-p11e` (1.9 GB FX/gold/crypto history), `trading-p12a` (2.2 GB SEC plus CFTC, plus the SEC contact file and rights evidence), `trading-p11i` (Treasury), `trading-p11k` (PAXG), `trading-p11d` (sealed XAUT archive, must stay unread). The main checkout has only about 200 MB of legacy data. | Choose one documented private data root (outside git) and point the CLIs at it. Back it up. Deleting a worktree folder currently deletes irreplaceable rights evidence. |
| XAUT recorder | Not scheduled; the forward archive for P14 is no longer growing. | Owner/admin re-runs `scripts/install-sealed-xaut-task.ps1` from a credential-free checkout (it bakes in absolute paths, so do it after the path fixes). |
| PowerShell 7 missing | Only Windows PowerShell 5.1 is installed. Every `scripts/*.ps1` and the `.env` privacy check call `pwsh`. | `winget install --id Microsoft.PowerShell -e` |
| Long paths off | `LongPathsEnabled = 0`; 26 tests fail on deep temp paths. | Enable long paths (admin), or set a short pytest `basetemp` |
| Leftovers | `work/cleanup-e-drive.ps1` is all `E:\`; about 27 stale local branches. | Delete or update. |

---

## 4. Findings, ranked

Severity: **blocker** stops the goal; **major** gives wrong results or a broken feature; **minor** is
latent or small.

### 4.1 Research validity

| ID | Sev | Finding | Where |
|---|---|---|---|
| M-1 | major **(verified)** | The peak-drawdown latch (`peak_halted`) never resets. Training cells replay 2020-10 → fold end as one account, so after the first 5% drawdown (about 10 net losing trades at 0.5% risk) a cell is flat for the rest of training. This lowers training trade counts against the "≥ 20 trades" selector and favours cells that avoided an early drawdown. It plausibly contributed to P11p's 0/27 eligible cells and P11g's A/C ineligibility. The registered verdicts stand as registered (they cannot be rerun), but the next registration must reset the circuit per year or per fold, or count halted periods separately. | `risk/account.py:72`, `backtest/swing_portfolio.py:130-185`, `backtest/swing_stage3.py:125-136`; the bar engine uses the same breaker |
| M-2 | major | Gold evidence comes from proxies: XAUUSD bid prices labelled XAUTUSDT for development, PAXG for validation. P11g selection used the optimistic touch-fill path (`low <= limit`). | `swing_stage3.py:224,290`, `research/gold_proxy.py:117`, `gold_development.py:234` |
| M-3 | major | `metrics.compute_metrics` DSR mixes an annualised Sharpe with a per-bar sample count, so the probability is about 1. Only the smoke run uses it; the Stage-3 DSR is correct. | `backtest/metrics.py:58,138-140` |
| m-1 | minor | Kill-switch and end-of-day exits fill at the triggering bar's close (should be the next open). Target fills on touch while entry needs trade-through. A same-day stop between open and fill is booked at the stop. A missing last bar marks at the entry price. | `engine.py:354,578,585`; `swing_portfolio.py:192,241,318` |
| m-2 | minor | `assets.yaml` `exchange_rules: null` everywhere, so quantities are continuous (no lot step, minimum notional or whole shares). XAUUSD/EURUSD spread default is 0 (open finding P11e-3). | `config/assets.yaml` |
| m-3 | minor | XAUT still allows `session_orb` (rejected in P11g) and the never-validated A/B/C strategies, while the failed crypto strategies were retired. | `config/assets.yaml:18` |

### 4.2 Data, screen and pipeline correctness

| ID | Sev | Finding | Where |
|---|---|---|---|
| D-1 | major | SEC silver is not hash-verified on reuse. An edited silver parquet re-serialises to the same bytes and passes; gold is rebuilt from it and re-hashed. | `silver/sec_fsds.py:120-150` |
| D-2 | major | The legacy `build_silver` has no 2025+ refusal (every newer pipeline has one). | `silver/pipeline.py:500-532` |
| D-3 | major | Binance REST tail: the file name includes the end minute, so every run writes an overlapping file and resume never skips. It has no holdout guard and no `assert_tradable`. | `ingest/history/pipeline.py:491+` |
| D-4 | major | AAOIFI non-compliant income counts **interest income only**. Revenue from impermissible lines is not measured, so no purification ratio is produced. `debt_reported` is dropped from `Components`, so a filer with no standard debt tag passes with debt = 0 (open P12a finding). | `screening/aaoifi.py:179-192,251` |
| D-5 | major | SEC duplicate facts keep the maximum. That is conservative for debt but anti-conservative for revenue/asset denominators. | `ingest/sec_fsds.py:229-232` |
| D-6 | minor | AAOIFI: `STALE_AFTER = 456 days` allows a 15-month-old balance sheet (the rules say quarterly). Short-term debt takes the max of three tags instead of the sum. Infinite market cap passes. | `aaoifi.py:17,95-100,239` |
| D-7 | minor | ECB decision time is hard-coded to 14:30 Berlin (14:15 since 2022). GDELT's 250-result cap sorted newest-first drops early-day articles. News `known_at` is the provider's publish time. | `ingest/calendar/adapters.py:280`, news adapters, `silver/pipeline.py:318` |
| D-8 | minor | Binance `close_time` keeps mixed ms/µs units across 2025-01-01. CFTC short rows raise `IndexError`. Dukascopy float nanoseconds. | ingest/history, `cftc_cot.py:408` |

### 4.3 Safety and gating

| ID | Sev | Finding | Where |
|---|---|---|---|
| S-1 | major | The rights gate skips the "fabricated evidence" check when the **environment variable** `TB_OFFLINE_VALIDATION=1` is set. This should be an injected test seam, not a production switch. | `research/registry.py:147-151` |
| S-2 | major | The AI arena **fails open**: if every provider is disabled or errors, the result is multiplier 1.0 with no veto and no "degraded" flag. Malformed answers are ignored. | `agents/arena.py:650-651` |
| S-3 | major | Likely bug: `ArenaAnswer` has defaulted fields, but the OpenAI adapter sends `strict: true`, which requires every property to be listed as required. Probable HTTP 400, then silently no AI review. Tests check only the request shape. | `agents/schemas.py:86-87`, `agents/providers/http.py:127-133` |
| S-4 | minor | Secrets loaded from `.env` are not registered with the log redactor (only process environment variables are). The 32+ character rule also wipes SHA-256 hashes from logs. | `core/logging.py:29,163` |
| S-5 | minor | The MT5 feed view shows quotes unverified when `clock_profiles` is empty and has no rights check. The only clock profile expired 2026-11-01. | `dashboard/feed.py:78-85`, `config/source_clocks.yaml:15` |
| S-6 | open | `.env` ACL (FULL-AUDIT S-5) is still a strict xfail. | `tests/review/full_audit/test_security.py:65` |

**Verified sound (reviewers' checks):** every AGENTS.md ceiling (1% risk, 3% daily loss, 1× exposure, 3 trades a
day, 5% drawdown, one position, long-only, spot-only, no XAUT weekend entries) is compiled into
`risk/config.py`, and overrides can only tighten. AI can never enlarge a size or move a stop (multiplier
bounded to [0, 1], applied after sizing). No forbidden endpoints exist anywhere (guarded by
`tests/scenario/test_forbidden_endpoints.py`). No real secrets are committed. The feature engine is causal,
with prefix-invariance tests.

One gap: **the 10-day holding ceiling is enforced by the simulators, not by `RiskManager`**, so a future live
engine would not inherit it automatically.

### 4.4 Feature bugs (would bite once a feed is switched on)

- Twelve Data `collect.main` checks rights before the key and crashes with an uncaught `FeedUnavailable`
  instead of disabling cleanly (`twelve_data/collect.py:514`).
- cTrader `market_open` refuses whenever the broker sends any holiday list (`broker/book.py:33-34`).
- MT5 diagnostics `--collect` never qualifies (no clock profile, `mt5/diagnostics.py:326`). The tick window is
  offset by the broker's UTC shift (`mt5/adapter.py:367`). The quota check rescans the tree on every commit.
- The shadow watcher writes a new snapshot every 10 s and never deletes them, so it hits its own 64 MB quota
  (`shadow/cli.py:156`).
- The ledger opens SQLite connections that are never closed (Windows lock risk in long-running processes,
  `ledger/store.py:332,425,518,532`).
- The paper store caps a journal at 5,000 events (a 30-day M5 run needs about 26k), replays the whole journal
  on every open, and pins a hash of the source code, so any code fix orphans every existing account
  (`paper/offline/models.py:89`, `store.py:37-58,158-187`).
- The paper reconciliation check is tautological: unrealised P&L is derived from the same equity it checks.
  There is no independent cash-conservation check (`paper/offline/engine.py:255,314-317`).
- Two stale live tests (Dukascopy) would fail under `-m live` (`tests/integration/test_history_live.py`).

---

## 5. What a working bot needs that does not exist

| # | Capability | State today |
|---|---|---|
| 1 | **Strategy with a demonstrated edge** | None (243 trials). P12d US-stock families A–D are not implemented at all. |
| 2 | **Live decision engine** (one bar at a time, persistent state) | Engine is batch-only (`BacktestEngine.run`). A second, separate simulator in the paper lab risks drift. Reusable as-is: `RiskManager.evaluate_entry`, strategy `on_bar`, `FeatureEngine.update`. |
| 3 | **Live features after 2025** | `SwingFeatures`, `TreasuryContext` and `intrabar` refuse dates ≥ 2025 by design. They need a separately gated live mode. |
| 4 | **Multi-position / portfolio support** | `max_open_positions ≤ 1` is compiled; both simulators hold a single position. No rebalancing or vol-target sizing. |
| 5 | **US stocks in the policy layer** | Tradable assets are forced to the `binance_spot` venue (`risk/config.py:177-179`), so no stock can pass the RiskManager. No whole-share rounding. `us_equity_costs`, `CashAccount` and purification are unused by any simulator. |
| 6 | **US stock data (S2)** | No price source (owner decision), no shares-outstanding tag (the SEC parser keeps USD-only facts), no point-in-time CIK→ticker map including delisted names, no market cap, no NYSE holiday calendar, no corporate actions. SEC/CFTC/Treasury data stop at 2024 with no refresh job. |
| 7 | **Broker clients** | No IBKR library or adapter. No signed Binance client (account, balances, orders, user-data stream, `/api/v3/time` sync, weight accounting). |
| 8 | **Order management** | No order state machine, partial fills, idempotent client order IDs, reconciliation loop or crash recovery against the venue. |
| 9 | **Kill switch and limits in live mode** | No file/CLI/dashboard kill switch, no live-mode flag, no capital cap, no key-permission check (refuse withdrawal-enabled keys). |
| 10 | **Live market data** | Only the sealed XAUT capture (by design unreadable) and the venue-status poll. No reconnecting kline/quote stream for traded assets. |
| 11 | **Scheduler and supervision** | `jobs/` empty; no `schedule-jobs.ps1`; no heartbeat, watchdog or staleness alarms. |
| 12 | **Alerts** | Telegram fields exist in `Settings`; nothing sends. |
| 13 | **Operational dashboard** | Read-only research views only. No live positions, orders, fills, P&L, risk-latch status, heartbeat, or SEC/AAOIFI/CFTC views. |
| 14 | **Secret isolation** | Many CLIs refuse to run if `.env` exists, while broker onboarding writes `.env`. A live bot holding keys conflicts with this; it needs a design (separate process or user, or a keystore). |
| 15 | **Shariah operations** | No quarterly re-screen job, no forced sale of failing holdings, no purification ledger, no screen → `assets.yaml` output. |
| 16 | **P13/P14 artefacts** | No learning-loop jobs, drift monitors, champion/challenger, `docs/runbook.md`, `reports/demo/`, go/no-go checker or human "go" signature row. |

---

## 6. Decisions only the owner can make

1. **Research direction.** (a) US halal stocks (current plan); (b) crypto "trend exposure", which needs two
   rule changes: up to 4 concurrent positions, and holds beyond 10 days; (c) both; (d) pause.
2. **Fix the drawdown-latch methodology (M-1) before the next registration?** Recommended: yes.
3. **US price source for S2.** The draft assumes a free Tiingo key; its licence has not been read. The
   alternative is waiting for IBKR account data.
4. **IBKR.** Open the account and paper login yourself. Opt out of interest on idle cash and of stock yield.
   Confirm Pakistan eligibility and the minimum commission on IBKR's own pages. Confirm the SBP Para 13 bank
   remittance (≤ USD 25k a year). The US–Pakistan dividend withholding rate is unverified.
5. **Shariah sign-off.** The AAOIFI screen is self-computed; no scholar has checked it. The screen also misses
   impermissible non-interest revenue (D-4).
6. **Operator items.** Re-register the XAUT recorder (admin), the `.env` ACL, P14 rights/one-use release,
   git `safe.directory`, the private data root location and backups.
7. **P12e follow-up.** Use COT as an on/off gold filter, or look for a longer gold price history.
   Optional: the SEC 13F "smart-money" filter.
8. **Authorizations, in order:** paper trading → broker paper/Testnet → real money with a capital cap. None
   are granted today.

---

## 7. Stale documents

- `PROGRESS.md`, `docs/HANDOFF.md`, `docs/pending.md`, `docs/review_queue.md`, `docs/state/progress.json`:
  they stop at 2026-11-04/06. They miss MASTER-2026-12 details, the US-stocks approval, P12a/b/d/e, the
  10-day cap kept for stocks, the stopped recorder and the drive move. `progress.json` still shows P11e as
  "fix_round_queued" and MASTER-2026-11 as "queued_final_documentary_review", and its "P12" slot (Testnet)
  collides with the P12a–e naming.
- `docs/decisions/DECISIONS.md` ends at D-0058 (2026-11-04). Missing decisions: multi-day holding, the swing
  verdict, the US-stock/IBKR venue, the 10-day stock cap, XM deferral, and P12e non-registration.
- ADRs 0027, 0030 and 0031 still say "Proposed" though merged. There are no ADRs for P11p, P12a, P12b or P12e.
  There is no `reports/phases/P12b.md`.
- `CHANGELOG.md` stops at MASTER-2026-12. `trading-bot-project-record.md` §22/§24 stop at 2026-11-01/P11c.0.
- Review backlog: P00–P05, P07–P11c.0 are "review queued" and never closed. P11p, P12a, P12b and P12e were
  built and self-reviewed by Claude, which does not meet the AGENTS.md "Codex builds, Claude reviews" split.

---

## 8. Plan to complete the project

Tracks B and C can run in parallel with A. Building the bot does not depend on which strategy wins, and a
paper bot running forward produces the out-of-sample evidence that history alone cannot. Useful asset: the
locked holdout (2025-01 → today) is now about 23 months of untouched data for **one** final test of a
candidate that passes.

### Stage 0: housekeeping (about 1 day)
§3 fixes (worktrees, venv, hook, hard-coded path, ACL, private data root, recorder); update the living docs
and decision log through P12e; prune merged branches.

### Stage 1: correctness fixes before any new trial (about 3–5 days)
M-1 (per-fold circuit reset or halt accounting, as a new registered rule), M-3, D-1 to D-6, S-1 to S-4, the
§4.4 feed bugs that touch anything in use, the holding ceiling inside `RiskManager`, and independent tests
for each one (CLAUDE.md role).

### Stage A: find an edge (owner picks the direction)
- **US stocks:** S2 data (prices including delisted names, shares outstanding, point-in-time ticker map,
  market cap, NYSE calendar). Let US stocks through the policy layer (venue `ibkr_cash`, whole shares). Build
  a multi-name daily simulator using `us_equity_costs` and `CashAccount`. Implement P12d families A–D, freeze
  with a SHA, register (DSR N = 259), run once.
- **Crypto trend exposure:** owner rule change, then a portfolio engine (multi-position, vol-target,
  rebalance band), register, run.
- A pass is followed by a one-shot locked-holdout final test with a `reports/final_test_log.md` entry.

### Stage B: build the bot (paper first)
1. A live engine with a step API that reuses `FeatureEngine`, the strategies and `RiskManager`, with state in
   SQLite. Retire the duplicate simulator logic.
2. A broker interface plus an **IBKR cash-account paper adapter** (orders, fills, positions, settled cash,
   reconciliation), and optionally a Binance spot Testnet adapter (the existing P12 prompt).
3. An order state machine with idempotent IDs, partial fills, crash recovery and a reconciliation loop that
   pauses on mismatch.
4. A kill switch (file + CLI + dashboard), a live-mode flag with a capital cap, a key-permission check and a
   secret-isolation design.
5. A live market-data loop with clock sync and staleness alarms.
6. A scheduler (`jobs/` + Task Scheduler), Telegram alerts and a live operations page on the dashboard.
7. Shariah operations: quarterly re-screen, forced sale, purification ledger.

### Stage C: prove it forward (P14)
30+ days of paper trading through the broker's paper account. Automated go/no-go: expectancy and drawdown
against the backtest, slippage against the cost model, zero reconciliation incidents, AI spend against
budget. Runbook, then a human "go" row in the ledger.

### Stage D: real money
Only after a Stage-C pass and the owner's separate authorization. Start with a small capital cap.

---

## Appendix: modules with no direct tests

`ingest.{assessment, owned_transport, treasury_cli, cftc_cot_cli, feed_protocol}`,
`ingest.mt5.{cli, settings, setup, smoke}`, `ingest.broker.reporting`,
`shadow.{cli, collector_cli, demo, strategies}`, `paper.offline.reporting`, `agents.providers.mock`,
`dashboard.components`; `features.swing` and `strategies.crypto` are tested only indirectly. Unused in
`src`: the whole `ml` package, `us_equity_costs`, `lead_lag`, `stress` helpers, `cot.reading_at`, the
real AI providers (never constructed), and `JevProvider` (a stub). The keyed news providers
(Finnhub, CryptoPanic, NewsData) have config fields but no adapter.
