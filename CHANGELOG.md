# Changelog

All notable project changes are documented here. The project follows Keep a Changelog style and phase-based versioning during initial development.

## Unreleased

### Broad daily history — 2026-12-06

- New daily-bars dataset type for six providers (Binance Vision, Kraken, Tiingo, HistData, EIA, World Bank), one Silver schema with `known_at`, resumable immutable Bronze, and `python -m tb.ingest.daily_bars_cli` (D-0069).
- Rows known on or after 2025-01-01 never reach Silver; full-history sources keep only a pre-2025 extract.
- 38 new independent tests (parsers, holdout invariants, plan admission, resume, tamper and revocation).

### Trading bot — 2026-12-06

- New `src/tb/execution/` package: public market data, paper broker, Binance Spot Testnet/live adapter, SQLite state, live signals, engine, config/go-live gate, alerts.
- New `tb bot` CLI (`src/tb/jobs/bot.py`), `config/live.yaml`, `scripts/bot/run-bot.ps1`, `scripts/bot/install-bot-task.ps1`, dashboard page "Trading Bot".
- `SwingFeatures` gains an overridable holdout hook; only `LiveSwingFeatures` lifts it, for in-memory live decisions.
- Forbidden-surface test: one reviewed exception line for the spot order endpoint in the adapter, with tests that it cannot spread.
- `swing_rotation` added to the BTC/ETH/SOL/XAUT allowlists (owner, D-0066).
- `tb bot report` and a dashboard panel score closed trades (win rate, R, profit factor, drawdown, 95% range, verdict, backtest comparison); P&L reconciles with the account cash.
- Extra paper-only strategy accounts (`paper_accounts`, `--account`), `tb bot compare`, and the `breakout20` account running swing trial 0 (D-0068).
- 90 new independent tests (scenario, component, adapter, randomized invariants).
- Fixed tab characters that had replaced `\t` in two Windows paths in `docs/state/progress.json`.

### Stage 0 housekeeping — 2026-12-06

- Full project analysis: `reports/reviews/full-project-analysis-2026-12-06.md` (status, ranked findings, gaps for a live bot, owner decisions, completion plan).
- Private data consolidated into one root outside git (`F:\trading-data`, hash-verified backup on another disk); 11 obsolete worktrees removed; sealed collector checkout relinked and its task re-registered; `.venv`s, pre-commit hook and PowerShell 7 restored after the drive move.
- `tb.backtest.swing_stage3` takes `--data-root` instead of a hard-coded `E:` path; the PAXG set is read from the same root. New tests cover the required argument, rerun refusal and the absence of drive letters.
- Living docs, decision log (D-0059–D-0065), ADR statuses and how-to paths updated. New `docs/how-to/private-data-root.md` and `scripts/admin/stage0-admin.ps1`.

### US halal stocks and gold positioning — 2026-11-08 to 2026-11-09

- Owner approved AAOIFI-screened US common shares on an IBKR cash account as a second asset class (research and later paper only).
- P12a: SEC Financial Statement Data Sets pipeline and point-in-time AAOIFI screen inputs (market cap pending S2 prices).
- P12b: IBKR cost model with minimum commission, T+1/T+2 cash-account settlement and dividend purification.
- P12d: draft US stock pre-registration (16 trials, not registered).
- P12e: CFTC gold Commitments of Traders pipeline and COT Index; the side study was not registered (too few independent signals).

### MASTER-2026-12 — 2026-11-06

- Multi-day holding (≤ 10-day ceiling), causal daily/weekly bars, one-sided chart signals, and the P11p swing rotation test (insufficient evidence).

### MASTER completion — 2026-11-04 18:55 UTC

- All required tracks, reliability and final living-docs integration independently approved/merged. Published the final complete verdict/status report and empty MASTER ready marker for documentary review; stop autonomous continuation.
- Immutable crypto result:0pass/7fail/2insufficient across162trials. Gold:1reject/0promising/2insufficient across54. PAXG acquisition complete; validation skipped because no gold candidate is promising. No strategy promotion or Stage4/5 authorization.
- Final source gate:1772passed,2environmentalskips,3live,0xfails; static/smoke/14owned studies pass. Final reporting is source-identical documentation only.

### Remaining MASTER implementation — merged 2026-11-04 UTC

- J2 fixes production limit queue realism (`low < limit`) and adverse-open stop LOSS labels. Registered historical G touch sensitivity stays inside its closed adapter; frozen F/G verdicts are unchanged.
- Reviewer-requested process readiness and cold-start warm-ups preserve every assertion and generated input. No risk limit or default changed; all strict audit xfails are now fixed.
- K's exact data-only PAXG acquisition is complete and approved: thirteen monthly archives, two yearly medallion generations/twelve outputs, private storage, original finite rights/retention and metadata-only health. No PAXG analysis or strategy run; validation is skipped because G has no promising candidate.
- Combined source e2e05bb passed1772 tests,2environmentalskips,3live deselected,0xfails; static, safety and14owned studies pass. This separate docs-only integration awaits Claude; final MASTER reporting/shutdown follows its merge.

### Gold development and supporting tracks — merged 2026-11-04 UTC

- Claude approved and merged G: 54 registered trials, one rejected strategy, two insufficient-evidence strategies and no promising candidate. Both orderings reject session ORB; no strategy is validated on gold or XAUT.
- Complete source/config freeze was published before genuine access; the single batch completed in about 37 minutes. Public outputs contain only permitted aggregates, quality/circuit/sensitivity diagnostics and price-free parameters.
- H, I, J1 and the initial living-docs/crypto-retirement PR are approved and merged. Existing restrictive permissions and risk defaults remain.
- The owner withdrew Dukascopy and approved exact data-only PAXG acquisition. K's 2024 validation run is skipped because G has no promising candidate; acquisition still requires a green full gate and verified original rights.
- J2 is unblocked after both F/G merges. Reliability follow-ups and the remaining data-only build are in progress; this entry does not claim MASTER completion.

### P11f registered crypto verdicts — merged 2026-11-03 UTC

- Completed the fixed 162-trial test once: 0 pass, 7 fail, 2 insufficient evidence.
- Applied the reviewed minimum of 20 completed training trades per eligible cell
  before genuine reads, with the amended registration SHA-256 journalled first.
- Published permitted aggregates, both ambiguity paths, 1.5x/2x cost sensitivity,
  per-fold 5% circuit trips/halted days and the short 2021-training limitation.
- Clean gate passed with 1,455 tests plus Ruff, format, strict typing, safety smoke
  and 14 owned studies. Claude independently approved Part B and merged PR #5.
- No crypto candidate is promoted. P11f-B1 empties BTC/ETH/SOL strategy allowlists
  and allows that deny-all schema state; unchanged strategy guards reject all
  current combinations. Explicit historical-policy fixtures retain all prior
  mechanics assertions. Focused tests: 173 passed; clean integration gate on
  `83b8673`: 1473 passed, 1 skip, 3 deselected, 5 inherited xfails, 23 warnings
  in 1000.45s; Ruff/format 538, strict mypy 197, smoke and 14 owned studies pass.
  No evaluator/strategy/RiskManager logic, XAUT permission or risk ceiling changed.
  [Integration PR #10](https://github.com/Sabih0610/trading/pull/10) is queued for Claude; no main merge.
- H/I and J1 are queued for independent review, not merged. J1 [PR #8](https://github.com/Sabih0610/trading/pull/8)
  final head `bc6bd58` has an empty P11j.ready; clean source `6b132f6` passed
  1,480 tests, 2 environmental skips, 3 live deselected and 2 D-3/D-4 xfails,
  plus Ruff/format (540 files), strict mypy (197 sources), smoke and 14 studies.
  G pre-registration [PR #9](https://github.com/Sabih0610/trading/pull/9), head
  `d92e120`, is queued with P11g-prereg.ready after its full gate passed
  (1516 tests, 1 skip, 3 deselected, 5 inherited xfails; Ruff/format 545, strict
  mypy 200, smoke and 14 studies). G is stopped until APPROVED on main; no genuine input read.
  K remains blocked by absent consent. These entries do not claim those tracks merged.

### P11e PR #4 clock/retry review fixes — 2026-11-01 UTC

- Corrected HistData to one London-scheduled +4/+5 h offset per trading week.
- Remove only verified byte-identical autumn duplicate hours; quarantine conflicting
  days and flag weekly-open offsets without shifting observations.
- Rebuilt private 2021–2023 FX Silver/Gold from original CSV; all Bronze, approval
  digests and retention unchanged. Old/new duplicate and weekly-open evidence is private.
- Use an explicit injected mock client for legacy Dukascopy fixtures; fail closed.
- Honour capped Retry-After, or stop on first 429 with an unusable header.
- Full clean offline gate passed. Consent absent; Stage 3 spread defaults unchanged.

### P11e approved historical acquisition — 2026-11-01 UTC

- Added registered FX archive plans, opaque written-consent verification, bounded
  retries/fallback and rights rechecks around transport/partial writes.
- Added bid-only HistData (clock corrected in the fix round) yearly archives, original ZIP/CSV retention,
  source-separated yearly Silver/Gold and BID/ASK retention at every timeframe.
- Expanded metadata-only Data Health to five instruments and explicit missing years.
- Preserved complete private quality details behind bounded hashed summaries;
  generic reader limits, scores, counters and bar bytes are unchanged.
- Acquired/build approved private history, recorded unsafe boundary-file gaps and
  exposed Stage 3 spread-floor/calendar review needs. No strategy evaluation.

### P11d PR #3 review fixes — 2026-11-01 UTC

- Replaced small-row/time flushes with a configurable 15-minute interval and fixed
  200000-row safety cap; retained immediate UTC-hour/gap/shutdown sealing.
- Added session-local operational hourly write counters without archive access.
- Made registry type refusal explicit under Python optimization; preserved the
  independent review and documented the dedicated collector checkout/update steps.
- Left all legacy sealed files untouched; accepted one interval of hard-crash loss.

### P11d audit fixes and sealed medallion — 2026-11-01 UTC

- Removed optimistic same-bar limit targets and fill-volume lookahead; enforced
  XAUT weekends and per-asset circuit limits. Independent audit assertions preserved.
- Hardened endpoint scanning, telemetry/socket isolation, provider proxy settings,
  newly created private-file ACLs, traceback redaction and CLI logging.
- Corrected calendar availability, checkout-sensitive tests and process deadlines;
  clarified policy defaults versus ceilings and installation from main.
- Added rights-gated pre-2025 archive plans, immutable ZIP/checksum provenance,
  bounded yearly Silver/Gold compaction, quality JSON and metadata-only Data Health.
- Implemented the owner's sealed-forward exception with write-time read denial,
  shared reader refusal, raw XAUT capture/resync and operational health only.
  Historical dataset admission remains blocked; boot-task privileges remain pending.

### P11c.0 local market research — 2026-10-27 UTC

- Integrated repaired 978aad2 in a dedicated local branch, preserving owner work.
- Added exact-source, deny-by-default local dataset registry and owned fixtures;
  bounded CSV/Parquet Bronze/Silver import with immutable rights/retention.
- Reused shared features/EMA/channel/ledger for frozen causal research, matched
  directional baselines, restart/replay, reports and read-only dashboard.
- Added pre-write artifact accountability and metadata-only disposal inventory;
  no automatic deletion, provider connection or trading authority.
- Genuine historical evaluation remains blocked pending actual dataset approval.
  Current task authorizes a local commit only; no publication or CI activation.

### RC security/accounting remediation — 2026-10-27 UTC

- Fixed durable missed-stop activation, quote account access, current shadow display rights,
  acquisition-based retention, explicit owned transport provenance and immutable shadow schema recovery.
- Added adversarial regressions, no-sync offline validation and broker-independent research plan/runbook.
- Genuine integration, pushes and hosted CI require explicit owner authorization for this task.

### Shared repository publication — 2026-10-27 UTC

- Owner authorized ongoing commits/pushes with understandable messages for collaboration.
- Added a team workflow and prepared phase-by-phase public history with raw MT5 observations
  omitted throughout; original local branches/tags preserved. No application source change.
- Included RC evidence and retained its actual 937-test result; hosted CI remains inactive.

### P11b.1a-RC — offline review, 2026-10-27 UTC

- Revalidated unchanged b669d43 candidate composition and all 937 tests; no implementation, dependency, risk, CI or permission changes.
- Rehearsed complete owned prepare/auth/callback/proof/private state/expiry/revocation/status chain with all genuine edges trapped. All 14 paper states match baseline and dashboard evidence reconciles.
- Added RC report, owner checklist and redirect contingency review. Exact portal loopback acceptance remains unverified.
- Original credentials/worktrees/refs preserved; review itself made no artificial commit/tag,
  merge, push, hosted activation or genuine provider use. Subsequent documentation publication
  follows the owner's separate 2026-10-27 instruction.

## P11b.1a-Prep — 2026-10-27 UTC

- Added optional owner-started cTrader onboarding: exact one-use loopback callback, code binding, view/account enum separation and one-demo verification/confirmation.
- Added private root .env ACL checks, complete-pair atomic persistence, session/writer leases, safe failures and explicit manual renewal only.
- Corrected callback binding and stdlib malformed-HTTP response reflection during owned testing; no existing quote facade, risk, paper or CI permission change.
- 84 new cases; 937 total pass, 3 live deselected. Fake loopback rehearsal and all 14 owned paper regressions pass.
- Owner guide, security boundary and worktree integration plan added; genuine app approval/authentication/qualification and P11b.2b remain uncompleted/NO-GO.

## P11b.2a.1 — 2026-10-27 UTC

- Fixed symbol-scoped pending SELL cancellation, UTC initial account day, evidence metadata reconciliation and silent journal-schema repair.
- Added independent Decimal lifecycle/gold oracles, real process-death commit-boundary recovery, terminal-state and unavailable-mark restart checks.
- Added reviewed/pinned, owner-gated Windows offline CI, fail-fast local gate, negative checks and opt-in network accident guard; no hosted run.
- 853 tests pass; original snapshot byte replay and all 14 study states/fills/chains match. OAuth and credentials preserved.
- Genuine-input contract and capital/readiness limitations documented; P11b.2b remains unstarted/NO-GO.

## P11b.2a — 2026-10-27 UTC

- Added a deterministic owned-only persistent Paper Lab around shared funded sizing, cash flows,
  contracts, circuit breaker, reference strategies and DecisionLedger; no new trading dependency.
- Added causal intention/protection states, reservations, explicit costs, missed fills/expiry,
  gap-aware exits, persistent loss latches and atomic replay/recovery reconciliation.
- Added the read-only Offline Paper Lab, 14 finite studies, three inspected screenshots and
  independent accounting/property/adversarial checks. All $100 accounts correctly stay flat.
- 826 tests pass; locked lint/format/strict typing, full suite and legacy safety smoke pass.
- Isolated worktree preserves original P11b.1a/OAuth/private files. Genuine sources, external
  orders, holdout access and automatic P11b.2b progression remain disabled.

## P11b.1 — 2026-10-25 UTC

- Added an optional cTrader demo/view-only quote facade using fixed allowlisted JSON messages,
  returned single-account SCOPE_VIEW verification, exact symbols and expiring documentary gates.
- Added independently timed bid/ask/raw provenance, unknown-preserving contracts/costs, funded
  $100 readiness arithmetic and causal observation-only reference links; no execution model.
- Reused FeedStore/DecisionLedger/OS lease with atomic checkpoint/evidence, source pins and
  corruption/crash/restart tests. Owned demo has10 raw updates/8 quotes/8 links, all synthetic.
- Extended the read-only Market Feed/Shadow Research UI and supplied 3 screenshots/how-to.
- 758 tests pass (73 added), with all locked quality gates and existing paper safety smoke.
  Genuine credentials/access/scope/data/costs/rights remain unverified; P11b.2 NO-GO/unstarted.
  No external orders, accounts, framework migration, paid service, risk or holdout relaxation.

## Third-party adoption audit — 2026-10-24 UTC

- Inspected five requested upstreams and five research candidates at exact commits; recorded source,
  license, maintenance, CI/test and issue evidence in the adoption report and checksum manifest.
- Proposed Windows offline CI and a bounded local source map, with independent acceptance criteria.
  No recommendation, third-party platform, dependency, provider integration or trading route installed.
- Preserved current P11b.0.1 and explicitly compared requested P11b.0. All local quality gates pass:
  685 pytest passed, 3 live deselected, 23 existing warnings in123.74s; paper safety smoke passes.

## P11b.0.1 — 2026-10-24 UTC

- Added shared configurable EMA12/26/prior20-channel features and two separately typed reference
  hypotheses, with52-bar continuity, volatility filters and transition suppression. Old execution
  mappings/strategies/risk/holdout/MCP guards remain unchanged.
- Added six-decision atomic research commits/recovery, exact config hashes, preregistered1/3/6-M5
  future labels, non-overlap flags, matched baselines and missing/pending outcome counts.
- Added ten owned scenarios:2556 events,15336 decisions (18 BUY/16 SELL/15302 WAIT),94 labels.
  Recovered1536 decisions/6 labels unchanged and suppressed256 duplicate inputs in a second run.
- Added offline documented rights proposal/check/apply workflow with reviewer, scope, expiry,
  artifact hash and retention, plus finite-run retention refusal. No actual approval was installed.
- Extended the price-free dashboard, rights guide, conditional trial plan and P11b.1 specification.
  A fresh two-hour genuine trial cannot meet260-minute warm-up; no duration gate was widened.
- 685 tests pass (44 added); all quality gates and paper smoke passed. Existing genuine/legacy
  evidence preserved, optional SDK restored. No orders, fills, P&L, paid AI, training or P11b.1.


## P11b.0 — 2026-10-23 UTC

- Added explicit versioned usage-rights approvals, expiry and source/account/instrument scope;
  unresolved genuine cache/history/derived/persistent rights now block new market retention.
- Extended the existing Twelve Data pipeline to delayed completed M5 slots with persistent
  reservations, 600/day application cap and actual-weight validation before genuine admission.
- Added an independent bounded reference shadow consumer, shared price-only causal features,
  strategy compatibility, append-only atomic input/decision/checkpoint recovery and future labels.
- Owned replay produced 128 events and 512 WAIT decisions; recovery suppressed 128 duplicate
  inputs. Existing directional definitions remain blocked; no orders, fills, positions or P&L.
- Added a read-only Shadow Research view, price-free exports and owned/genuine permission separation.
- 641 tests pass (59 added); Ruff/format/strict MyPy and paper smoke clean. Prior genuine M1
  evidence, risk, holdout, native MCP and MT5/OANDA profiles preserved; optional SDK restored.
- Documented rights remediation, a conditional two-hour trial procedure and P11b.1 design only.
  No genuine request, trial, unattended task, paid upgrade, training or P11b.1 work was started.


## P11a.3 — 2026-10-23 UTC

- Added optional GET-only Twelve Data Basic reference adapter, persistent minute/day credits,
  usage/cadence cache, masked failures and bounded per-instrument collection.
- Reused Bronze/Silver/checkpoints/manifests/dedup/atomic recovery; reference midpoints cannot
  become executable bid/ask, volume, contract/cost facts or paper fills.
- Actual Basic access passed for EUR/USD and XAU/USD; four genuine prospective completed M1
  candles each. Point-rate timestamps stayed rejected; broker execution remains unqualified.
- Added read-only provider/status/UTC/counts/qualification UI. Basic price display and permanent
  archive rights unconfirmed; numeric market data stays local and Git-ignored.
- 582 tests pass (59 added), Ruff/format/MyPy and paper safety smoke clean. MT5/OANDA, original
  UNVERIFIED profiles, risk and holdout preserved. Collector stopped; P11b unstarted.

## P11a.2 — 2026-10-23 UTC

- Added exact-source versioned clock profiles with authoritative evidence, reviewer, repeated UTC validation, effective periods/DST, expiry and immutable raw/normalized lineage. Unverified or unchecked-copy profiles cannot qualify data.
- Reused existing finite acquisition/storage/checkpoint/manifest pipeline for an optional GET-only OANDA Practice adapter; fixture evidence stays synthetic and genuine access requires region/API/no-funding/rights confirmation.
- Added independent instrument admission, provider namespaces, raw-source dedup across profile versions and read-only source-clock/readiness diagnostics.
- Actual EURUSD: five future-epoch rejects; XAUUSD: five missing quotes, currently selected but hidden. MetaQuotes profile UNVERIFIED; alternatives unconnected. No guessed offsets, orders or P11b.
- Final gates:523 tests passed, 3 live deselected, 23 existing warnings; Ruff/format/strict MyPy clean, safety smoke passed. P11b NO-GO per instrument.


## P11a.1 — 2026-10-23 UTC

- Added immutable coordinated SDK/MCP/Windows/independent UTC diagnostics and instrument readiness reports.
- Added fresh demo-bound security/time admission, hidden-symbol refusal, exact epochs, clock-step detection and guarded bounded collection.
- Fixed monitoring to consume actual unique normalized commits; added quote counts and focused no-data/safety/connection UI.
- Owner manually closed native trading/shell and restored exact XAUUSD visibility; measured source UTC+3 still blocks data qualification. No time shifts or orders.
- 483 tests passed, 3 live deselected, 23 existing warnings; Ruff/format/MyPy and safety/offline smoke passed. P11b NO-GO, not started.

## P10 — 2026-10-22 UTC

- Added a local read-only Streamlit dashboard with five views, explicit evidence/account/currency
  modes, unavailable-data states, actual configuration display and masked journal projections.
- Added WAL-aware mode=ro SQLite reads, bound/keyset filters, streaming outcome totals, bounded
  manifested Parquet charts and full-export drawdown; reserved rows cannot enter real charts.
- Added a separate reproducible fixture exporter reusing P09.5 tools, seven isolated synthetic
  accounts, typed archived risk observations, no-key AppTest coverage and actual desktop/mobile screenshots.
- Pinned Streamlit 1.66.1; added the Windows startup guide/script, updated obsolete P10 prompt,
  documented a conditional future Python/EA choice with one sender, and preserved P11 as unstarted.
- Validation: 378 passed, 3 optional live deselected, 23 existing warnings; Ruff/format/MyPy clean.
  P09.5 smoke passed. No external orders, paid API calls, credentials or ledger writes from the UI.

## P09.5 — 2026-10-22

- Verified the supplied archive audit against the clone; retained its original text and documented
  environment-specific corrections and the verified Binance XAUT inception date.
- Added separate reference/research/local-simulation permissions with external demo/live disabled,
  explicit contract/currency metadata, funded gold/FX accounting and next-quote journalled replay.
- Tightened research/paper defaults to 0.5% all-in planned risk, 2% daily net-equity halt, 5% latched
  peak drawdown and one position; recheck actual fills, reserve costs and mark liquidation equity.
- Added inception-aware insufficient-history assessment without moving the existing holdout;
  corrected P07/P08 reports' impossible acquisition remedy.
- Reused the feature engine, Spot simulator, advisory AI schema and append-only ledger; added
  synthetic smoke examples, future interface contracts, revised roadmap and read-only P10 prompt.
- Final verification: 352 passed, 3 optional live deselected; Ruff/format and strict MyPy clean.
  Existing dependency warnings remain. No market profitability, external orders or live eligibility.

## P09 — 2026-10-22

### Added

- Append-only SQLite WAL tables for decisions, model calls, outcomes, hypotheses, and interventions,
  with version/hash evidence, immutability triggers, and checksummed Gold Parquet exports.
- Feature-only masked snapshots; frozen arena-answer/hypothesis schemas; Mock, Ollama,
  OpenAI-compatible, Anthropic, and Jev-stub provider boundaries.
- Independent and anonymized cross-review rounds, fixed-schema hypothesis queue, local TTL cache,
  strict spend caps, Brier/log-loss calibration, Hedge weights, and herding/error-correlation tools.
- A zero-key offline arena runner, machine-readable acceptance report, and operator guide.

### Validated

- Full gate: 315 passed and 3 optional live tests deselected.
- Malformed/increase-size answers, timeout/down, cache hit/miss/expiry, cap exhaustion, herding,
  snapshot masking, local-model limits, append-only rows, spaced paths, and Gold export all pass.

### Pending

- Paid providers remain policy-disabled until a human supplies current nonzero prices and caps.
- AI skill/value metrics are NOT EVALUABLE while eligible XAUT setup/outcome evidence is absent.
- Independent P09 Claude review is deferred by explicit owner direction; Codex audit is not approval.

## P08 — 2026-10-22

### Added

- Adverse triple-barrier candidate labels plus future-known feature rejection, purged/embargoed,
  expanding, and combinatorial validation folds.
- Logistic/ridge baselines; deterministic CPU LightGBM, sigmoid/isotonic calibration and SHAP;
  bounded rolling GPR; recursive ridge and dynamic fair-value filters; Gaussian HMM; and
  persistence, HAR-RV, and GARCH volatility forecasts.
- Calibration and regime-shift diagnostics, a deterministic `[0, 1]` sizing multiplier, local
  SQLite MLflow logging, and named-human champion/challenger aliases with auto-deployment disabled.
- A reproducible metadata-only ML evidence report and operator guide.

### Validated

- Full gate: 294 passed and 3 optional live tests deselected.
- Leakage canary, imbalance, calibration drift, regime shift, tiny sample, Windows spaced-path
  tracking, deterministic model, and locked-data cases pass.

### Blocked

- P07 provides zero eligible candidate setups, so model-vs-baseline metrics and filtered-vs-plain
  validation results are NOT EVALUABLE. No market model was fitted and the final period stayed
  locked.

## P07 — 2026-10-22

### Added

- Three allowlisted, completed-bar, long-only strategy plug-ins for London sweep, XAUT catch-up,
  and trend/VWAP hypotheses, with strategy exits and time stops in the simulator.
- Aligned and asynchronous lead-lag diagnostics, a locked-safe scenario catalog, adverse cost/tick
  and entry-delay stresses, ±20% parameter surfaces, seeded drawdown reshuffling, and best-trade
  removal.
- A single-command metadata-only evidence gate and complete strategy/baseline/scenario report.

### Validated

- Full gate: 255 passed and 3 optional live tests deselected; focused modules reached 94% branch
  coverage.
- Synthetic trigger, non-trigger, London DST, causality, malformed input, and locked-range cases
  pass.

### Blocked

- Empirical 2020-2024 strategy and baseline comparisons are not evaluable because no eligible XAUT
  history exists locally. Only locked 2026 partitions were discovered, and their contents were not
  opened. All strategies remain REWORK with zero empirical trials.

## P06 — 2026-10-21

### Added

- Pessimistic next-event Spot simulator with market/limit entries, adverse OCO/gap behavior,
  volume-limited partial fills, end-of-day flattening, and kill-switch handling.
- Deterministic risk manager for stop-distance sizing, hard portfolio/day/session limits, structured
  rejection reasons, and post-partial-fill exchange-rule enforcement.
- Registry-derived friction with ×1.5/×2/×3 stress, chronological walk-forward folds, configurable
  purge, and an append-logged lock on all 2025+ evaluation.
- Inactivity, passive diagnostic, prior-day trend, and seeded-random baselines plus auditable
  performance metrics and immutable seven-file run bundles.
- Offline smoke runner, committed example report, operator guide, and hand-calculated scenarios.

### Validated

- Full gate: 212 passed and 3 optional live tests deselected.
- Risk manager: 100% statement and branch coverage (142 statements, 40 branches).

### Pending

- Mandatory Claude review of P06 before strategy work begins in P07.

## P05 — 2026-10-21

### Added

- One versioned causal state machine shared by Polars batch and bar-by-bar streaming callers.
- Volatility, trend, confirmed structure, sweep, three-bar gap/fill, order-block proxy, session,
  VWAP, completed higher-timeframe, event, basis, macro-availability, and book feature contracts.
- Approved-asset Gold builder with cross-partition state, chained lineage, atomic writes, manifests,
  PowerShell runner, operator guide, and full data dictionary.
- Exact batch/stream, random future-poisoning, three-month, partition-boundary, warmup, gap, and
  completed-HTF timing tests.

### Validated

- Seven-day sample: 168 Gold partitions, 51,940 rows, about 8.1 MB.
- Immediate repeat replayed causal state and skipped all 168 unchanged file writes.

### Pending

- DXY/yield and historical order-book features remain explicitly unavailable under existing source
  gates; no values are fabricated.

## P04 — 2026-10-21

### Added

- Strict UTC Silver market schema with deterministic deduplication, gap accounting, past-only
  robust spike flags, DST-aware sessions, weekend tags, and trading-day IDs.
- Completed-window `5m`, `15m`, `1h`, `4h`, and `1d` bars derived from 1m only, with source-minute
  completeness and no-lookahead tests.
- Checksum-lineage incremental builder, atomic Parquet/manifests, per-partition quality reports, and
  a PowerShell runner.
- Exact-minute XAUT/XAU basis with null closed-market values and explicit USDT/USD parity assumption.
- Point-in-time calendar/news tables and common timeline that do not backdate release values.
- Silver operator guide, expanded data dictionary, and 18 focused unit/property/integration tests.

### Validated

- Seven-day sample: 514 Silver files, 167,056 rows, and 6.9 MB.
- Market 1m: 84 partitions, 120,960 rows, 13 flagged observations, no duplicates or gaps.
- Immediate resume skipped all 84 market, 3 context, and 7 alignment build units.

### Blocked

- Exact DXY/USDX replication remains gated by licensing decision D-0016; no substitute is mislabeled.

## P03 — 2026-10-21

### Added

- Official-precedence calendar reconciliation for BLS/ECB plus recent global Finance Calendar breadth, with UTC/DST-safe schedules and conflict evidence.
- Headline-only RSS/Atom and GDELT metadata ingestion with deterministic normalized-text deduplication and transparent topic tags.
- Immutable raw content storage, manifested normalized snapshots, conditional caching, isolated source failures, and monthly gap/source-mix coverage reports.
- PowerShell calendar/news downloaders and disabled-by-default keyed news capability reporting.
- Research, operator guide, data dictionary additions, offline fixtures, integration fallbacks, and 19 new tests since the P02 gate.

### Validated

- Calendar: 522 reconciled events covering every month from 2020-10 through 2026-10.
- News: 56 unique live headlines from four independent RSS sources for the sample day.
- Unified Bronze: 125 Parquet files and 12,673,099 rows with zero validation issues.

### Pending

- Six-year GDELT headline history is waiting for public DOC API cooldown after HTTP 429; the daily-window resume command is documented.

## P02 — 2026-10-21

### Added

- Resumable keyless Binance spot archive/REST and Dukascopy M1/recent-XAU-tick ingestion into immutable partitioned Bronze Parquet.
- Published Binance SHA-256 verification, atomic writes, bounded retries/backoff, source-wide Dukascopy rate limiting, disk preflight, manifests, and a JSONL outcome log.
- Fixture-backed FRED CSV parsing with a fail-closed live-use terms gate.
- Reusable Bronze validator for manifest integrity, checksums, row counts, ordering, and exact duplicates.
- PowerShell sample/full orchestration with external data-volume support, offline scenarios, opt-in live tests, an ADR, operator guide, and data dictionary.

### Validated

- Seven-day public sample: 112 Parquet files, 12,671,061 rows, 193,559,795 bytes, zero validation issues.
- Full offline gate: 87 tests passed and 3 live tests were excluded by default.

### Blocked

- Full six-year transfer needs about 778.56 GB; the current volume has about 117.97 GB free.
- Live FRED use remains pending owner/legal decision D-0011.

## P01 — 2026-10-20

### Added

- Versioned registry for four approved Binance spot assets and nine strictly data-only market references.
- Frozen Pydantic policy schemas with code-owned ceilings and equal-or-stricter global/per-asset overrides.
- Pure deterministic guards for asset approval, owned-inventory sales, spot market, exposure, loss, trade count, trade risk, and session rules.
- Nullable typed Binance spot filter fields for later public metadata synchronization.
- Unit, property, and hostile source-scan coverage; 48 offline tests now pass.
- Policy research, deterministic-authority ADR, operator guide, journal, and phase report.

## P00 — 2026-10-20

### Added

- Reproducible uv-managed Python 3.12 application with exact direct pins and lockfile.
- Typed optional environment settings, safe validated YAML loader, and feature availability report.
- JSON/console logging with credential-name, token-pattern, and known-secret redaction.
- UTC nanosecond conversion plus DST-aware London and New York session helpers.
- Offline `tb doctor`, Windows setup, local pre-commit gate, architecture/test skeleton, and 19 tests.
- Audited project skills with incompatible P2P-write and short-selling packages quarantined.
- Research, decisions, journal, phase report, and operator how-to documentation.

## P11a — 2026-10-23 UTC

- Add optional official MT5 read-only adapter, explicit running-demo identity/path pinning,
  bounded deterministic data polling, raw/Silver manifests and dedup/restart/health checkpoints.
- Discover 107 native MCP schemas and install a four-read proxy/config with private .env token,
  default-deny operations, fixed loopback transport and sanitized identity/market projections.
- Add separate read-only Market Feed dashboard, prospective coverage/checksum boundaries,
  offline fixtures, setup/collection scripts, actual diagnostics and rendered screenshots.
- Verify genuine demo identity/native MCP but reject EURUSD future epochs and unavailable hidden
  XAUUSD quotes. Zero qualified forward data; no guessed timezone correction or order capability.
- Add 67 tests: final 445 pass, 3 live deselected, 23 existing warnings. Ruff/format/MyPy clean.
  Core passed without SDK; optional Windows dependency restored after verification.
- Preserve risk/eligibility/historical locks; document P11b proposal without implementing it.
