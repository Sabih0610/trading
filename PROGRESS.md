# Trading bot built — 2026-12-06

Owner direction: "complete it, not just keep testing it" (D-0066, D-0067). Branch `claude/live-trading-bot`.

- **Execution layer** (`src/tb/execution/`): paper broker at real Binance public prices (no keys), Binance Spot Testnet adapter (the only order code), live real-money path locked behind a go-live gate (config switch + signed file + live keys + 30 recorded paper/Testnet days).
- **Engine**: the frozen swing rotation trial 9 rules from the backtest, RiskManager sizing, resting venue stop plus backup stop, 3-ATR trailing, trend exit, 10-day cap, circuit breaker every minute, write-ahead orders (no double buys after a crash or timeout), reconciliation, kill switch, one bot per mode.
- **Ops**: `tb bot run/status/trades/kill/resume/go-live-template`, scheduled-task scripts, read-only dashboard page, optional Telegram alerts. How-to: [trading bot](docs/how-to/trading-bot.md).
- First real paper tick on 2026-12-06: all four assets in a weekly downtrend, no entry.

Still true: no strategy has passed; the bot collects forward evidence. Real money is not enabled.

# Stage 0 housekeeping complete — 2026-12-06

A full project analysis ([report](reports/reviews/full-project-analysis-2026-12-06.md)) and Stage 0 housekeeping after the drive move (E:/D: → F:) are done on branch `claude/full-analysis-2026-12`.

**Since the last update (2026-11-04):** MASTER-2026-12 (P11m multi-day holding ≤ 10 days, P11n daily/weekly bars, P11o chart signals, P11p swing Stage 3b: **insufficient evidence**; 243 trials counted). The owner approved AAOIFI-screened US stocks on an IBKR cash account (2026-11-08). P12a built the SEC filings pipeline and point-in-time AAOIFI screen inputs, P12b the US cost/T+1/purification model, P12d a draft stock pre-registration (not registered), and P12e the CFTC gold positioning data (study not registered).

**Stage 0 (2026-12-06):**
- One private data root `F:\trading-data`, backup `C:\trading-data-backup` (12,365 files, hash-verified). See [private data root](docs/how-to/private-data-root.md).
- 11 obsolete worktrees removed; `F:\trading-p11d` (sealed collector) relinked; `.venv`s and the pre-commit hook re-synced; git `safe.directory` set; PowerShell 7 installed.
- The P11p runner no longer hard-codes `E:`; it takes `--data-root`.
- Sealed XAUT recorder restarted 2026-12-06 15:34 UTC (gap 2026-11-13 → 2026-12-06, never back-filled). The boot trigger needs an administrator: run `scripts/admin/stage0-admin.ps1` once.

No strategy has passed. No execution code exists. Paper, Testnet, orders and P14 remain unauthorized.
Next: Stage 1 correctness fixes and the owner's research decision ([analysis §6–§8](reports/reviews/full-project-analysis-2026-12-06.md)).

## Historical progress snapshots (before 2026-12-06)

# MASTER 2026-11 — authorized engineering complete

Completed 2026-11-04 18:55 UTC after Claude approved/merged every implementation track and final living integration on main `6848cc3`. The final [MASTER status](reports/phases/MASTER-2026-11-status.md) and empty ready marker are published for final documentary review. Autonomous continuation ends after this publication.

F: **0 pass,7 fail,2 insufficient** (162 trials). G: **1 reject,0 promising,2 insufficient** (54 trials). K acquisition complete; validation **skipped: no promising gold candidate**. No strategy promoted or gold validated. No Stage4/5, paper, Testnet, orders or P14 authorized.

## Historical progress snapshots

# MASTER 2026-11 — all implementation tracks merged

Updated 2026-11-04 18:10 UTC from approved main `7777bb5`. All implementation tracks and the reliability follow-up are **approved and merged by Claude**. This separate living-docs integration awaits review; MASTER's final report/ready marker and heartbeat shutdown follow its actual merge.

| Track | Merged result | Evidence |
|---|---|---|
| F | 162 fixed trials: **0 pass, 7 fail, 2 insufficient evidence**; no promotion | [Report](reports/phases/P11f.md) |
| G | 54 fixed trials: **1 reject, 0 promising, 2 insufficient evidence**; no gold validation | [Report](reports/phases/P11g.md) |
| H / I / J1 | Venue veto, default-off causal yields and reviewed audit fixes merged | [H](reports/reviews/P11h-review.md), [I](reports/reviews/P11i-review.md), [J1](reports/reviews/P11j-review.md) |
| J2 | Strict trade-through limits and adverse-open LOSS labels merged | [Review](reports/reviews/P11j-wave2-review.md) |
| Reliability | Readiness/warm-up fixes merged; original assertions and generated ranges preserved | [Review](reports/reviews/P11j-reliability-review.md) |
| K acquisition | 13 approved monthly PAXG archives, 2 yearly generations/12 outputs complete privately | [Review](reports/reviews/P11k-acquisition-review.md) |
| K validation | **Skipped: no promising gold candidate**; no K registration or strategy run | [Master](prompts/MASTER-2026-11.md) |

Final combined source gate: **1772 passed, 2 environmental skips, 3 live deselected, 0 xfailed**; Ruff/format619, strict mypy214, safety smoke and 14 owned studies passed on `e2e05bb`. This docs-only integration does not claim a new full-suite run.

F/G stay immutable. BTC/ETH/SOL allowlists remain empty; PAXG stays data-only. No gold candidate is validated. Stage 4, paper, Testnet, orders and P14 remain outside scope.

## Historical progress snapshots

# MASTER 2026-11 — implementation continues

Updated 2026-11-04 12:05 UTC from main `69034f6`. F, G, H, I, J1 and the first living-docs integration are **approved and merged by Claude**. MASTER remains incomplete: J2, K acquisition and the reliability follow-ups still require completion/review.

- **F crypto:** immutable 162-trial batch: **0 pass, 7 fail, 2 insufficient evidence**. No rerun, retuning or relabelling. BTC/ETH/SOL strategy allowlists remain empty.
- **G gold development:** immutable 54-trial batch: **1 reject, 0 promising, 2 insufficient evidence**. Session ORB is rejected in both orderings. A/C have no eligible training cell; their zero OOS trades are insufficient-evidence placeholders. No gold strategy is validated. The amended registration, code/config freeze and full clean gate preceded genuine access; the batch completed 2026-11-04 09:19 UTC.
- **H venue monitor:** merged, optional and veto-only; live polling was not started.
- **I Treasury yields:** merged with original documentary rights/retention and default-off causal feature context.
- **J1:** reviewed audit fixes merged. Separate reviewer-requested reliability follow-ups preserve every assertion and generated input; their full gate/review remains pending.
- **J2:** now unblocked by the F/G merges. D-3 strict trade-through default and D-4 gap-aware loss labels are being implemented on `codex/p11j-audit-minors-w2`; original Stage 3 results remain frozen.
- **K:** Dukascopy is withdrawn. Approved PAXG data-only acquisition covers December 2023 through December 2024. Its solo clean gate is running after a reviewed warm-up-only fix for cold registry setup. The original 200 ms bound and all risk assertions remain unchanged. **The K validation run is skipped: no promising gold candidate.** No K pre-registration or strategy run is needed.

[Crypto report](reports/phases/P11f.md) · [gold report](reports/phases/P11g.md) · [gold review](reports/reviews/P11g-review.md) · [master](prompts/MASTER-2026-11.md).

Stage 4, paper trading, Testnet, orders and P14 remain outside scope. Future research direction is an owner decision after MASTER: longer holding periods require a rule change; new hypotheses require fresh registration/trial accounting; pausing strategy research is also an option.

## Historical checkpoints

# P11e PR #4 fix round complete

Corrected HistData to one EU-week offset and verified provider duplicate removal;
conflicting repeats quarantine the whole day. Six private FX generations are rebuilt
from unchanged Bronze. Old/new duplicate counts and weekly-open offsets remain private.
Clean offline gate: 1337 passed, 1 skipped, 3 deselected, 5 xfailed, 23 warnings in 828.39s (0:13:48). Ruff, format, strict mypy (188 sources), smoke and 14 owned
studies pass on 56964f6b3c4d5789462c6690b2e25a3aad8c470a. Later edits are documentation only.
Dukascopy consent remains absent; no requests/cross-check. Stage 3 spreads still need
owner review. No strategy evaluation, holdout access, sealed changes or main merge.

[PR #4](https://github.com/Sabih0610/trading/pull/4) awaits re-review.

## Original acquisition checkpoint

# Build progress

P11e acquisition is complete with documented gold/FX boundary gaps. Approved
private history is built through yearly Silver/Gold; Data Health covers all five
instruments. The consent file was absent, so HistData was used without Dukascopy
contact. 1302 tests pass in a clean credential-free offline gate; Ruff, format,
strict mypy, smoke and 14 owned studies pass. All genuine artifacts and quality
values remain private. No evaluation, sealed-file access or main merge.
[PR #4](https://github.com/Sabih0610/trading/pull/4) · [Phase report](reports/phases/P11e.md) · [Validation](reports/validation/P11e/summary.json).

P11d PR #3 review fixes **P11d-1/2/3 addressed**: clean offline gate passed
(1267 tests; lint/format/mypy, smoke and 14 paper studies). Restarted collector
passed a one-hour health-only check: four Parquet parts plus four manifests,
maximum four parts per UTC-hour bucket, sequence gaps unchanged at zero; one
reconnect recovered. Legacy files remain untouched. Main unmerged.
See [review](reports/reviews/P11d-review.md) and [evidence](reports/validation/P11d/summary.json).

Initial P11d publication (2026-11-01): Part A audit fixes committed individually; historical
medallion and sealed-forward implementation pass lint/format/strict typing and five
consecutive full suites (1253 passes in each clean run; 1247 with the empty .env
fixture and expected checkout skips). Offline smoke and 14 paper studies pass. Real BTC/ETH/
SOL history is **BLOCKED — DATASET NOT AUTHORIZED**. Owner-authorized XAUT capture
is running with sealed files; the current-user logon/crash task is registered.
Windows denied unattended boot registration; operator privileges remain pending.
[PR #3](https://github.com/Sabih0610/trading/pull/3) · [Phase report](reports/phases/P11d.md) · [Sealed collector](docs/how-to/sealed-xaut-collector.md).

Current P11c.0: broker-independent registry/import/evaluation/replay/dashboard and
dry-run retention inventory implemented on local branch `codex/p11c-0-research-mvp`
from repaired `978aad2`. Final **1,084 tests pass / 3 live deselected**, all quality
gates, smoke and 14 unchanged paper states pass; 92 new research cases and all 55
remediation regressions pass. See the [phase report](reports/phases/P11c.0.md).
[Windows guide](docs/how-to/local-market-research.md). Genuine historical evaluation
is BLOCKED — DATASET NOT AUTHORIZED. Owner follow-up authorizes publishing this
task branch and a short README install/run guide. Independent review remains pending;
main merge, CI, providers, OAuth and orders remain unauthorized. The following checkpoints are historical.

Current: F-01–F-06 remediation implemented in a separate credential-free checkout;
complete offline gates pass: 992 tests/3 live deselected and 14 owned studies. No integration, push or hosted CI authorization.
[Report](reports/phases/P11b-RC-remediation.md) · [Research operations](docs/how-to/broker-independent-research.md) · [Codex plan](docs/specifications/P11b-broker-independent-research-plan.md).

Historical checkpoints follow; their earlier publication authorization does not apply to this task.

P11b.1a-RC offline review complete; owner authorized committing/publishing on 2026-10-27.
Shared development branch: `codex/shared-research`; original candidate **b669d43** and local tags
remain preserved. RC review docs are included in publication; application source is unchanged.
937 tests passed/3 live deselected at the RC review; full fake OAuth, all gates, smoke,
14 matching paper scenarios and dashboard reconciliation pass. Original credentials/work preserved.
[RC report](reports/phases/P11b.1a-RC.md) · [Owner checklist](docs/how-to/release-candidate-owner-checklist.md).
Exact portal callback acceptance remains unverified; genuine P11b.1a/P11b.2b NO-GO. Hosted CI inactive.

Previous preparation checkpoint:

P11b.1a-Prep is complete offline on `codex/p11b-1a-prep`, tag `phase-P11b.1a-prep-done`.
937 tests pass / 3 live deselected; locked gates, paper smoke, 14 owned paper cases and fake local
OAuth rehearsal pass. Root credentials/worktrees preserved; no genuine auth, token exchange or quote.
[Prep report](reports/phases/P11b.1a-prep.md) · [Owner guide](docs/how-to/ctrader-oauth-after-approval.md).
P11b.1a genuine is unfinished/pending owner approval and consent; P11b.2b NO-GO/unstarted.
Hosted CI remains inactive. Stop for independent review.

Previous validation milestone:

P11b.2a.1 is complete offline on `codex/p11b-2a-1-validation`, tag `phase-P11b.2a.1-done`.
853 tests pass, 3 optional live tests deselected; all locked quality/safety gates and 14 owned
studies pass. Four defects fixed; independent Decimal/recovery tests added. Original evidence and
OAuth checkout preserved. A1 Windows CI implemented locally, hosted activation gated/unverified.
[Validation report](reports/phases/P11b.2a.1.md) · [Windows guide](docs/how-to/windows-offline-validation.md).
Independent review queued; P11b.2b remains NO-GO/unstarted.

Previous completed baseline:

P11b.2a is complete offline on `codex/p11b-2a-offline-paper`, from cc5a4ea / phase-P11b.1-done.
826 tests pass; Ruff, 394-file formatting, strict MyPy (158 sources) and existing safety smoke pass.
Fourteen owned studies replay 3,811 inputs with identical snapshot bytes; no $100 entries, no external orders.
The $10,000 engineering accounts demonstrate gains/losses, gaps, expiration and persistent shutdowns.
P11b.1a and its credentials/uncommitted work remain in the original preserved checkout; owner reports app approval pending.
Genuine cTrader/MT5/OANDA qualification and Twelve Data sustained rights remain unresolved. **P11b.2b is unstarted/NO-GO.**
[Report](reports/phases/P11b.2a.md) · [Operator guide](docs/how-to/offline-paper-lab.md).
A1 is now implemented locally in P11b.2a.1 with hosted activation gated; A2 remains proposed. Independent phase review is queued.

| Phase | Title | Status | Started (UTC) | Completed (UTC) | Commit | Report | Review |
|---|---|---|---|---|---|---|---|
| P00 | Bootstrap | done | 2026-10-20 22:29 | 2026-10-20 22:45 | `phase-P00-done` | [report](reports/phases/P00.md) | queued |
| P01 | Asset registry, Shariah gate, risk config | done | 2026-10-20 22:45 | 2026-10-20 22:52 | `phase-P01-done` | [report](reports/phases/P01.md) | queued |
| P02 | Historical market data | done | 2026-10-20 22:54 | 2026-10-21 01:02 | `phase-P02-done` | [report](reports/phases/P02.md) | queued |
| P03 | Calendar and news | done | 2026-10-21 01:03 | 2026-10-21 01:20 | `phase-P03-done` | [report](reports/phases/P03.md) | queued |
| P04 | Silver cleaning | done | 2026-10-21 01:22 | 2026-10-21 01:38 | `phase-P04-done` | [report](reports/phases/P04.md) | queued |
| P05 | Feature engine | done | 2026-10-21 01:39 | 2026-10-21 01:55 | `phase-P05-done` | [report](reports/phases/P05.md) | queued |
| P06 | Backtester and risk manager | done | 2026-10-21 01:56 | 2026-10-21 12:30 | `phase-P06-done` | [report](reports/phases/P06.md) | deferred by owner; audit has no blocker |
| P07 | Strategies and scenarios | done | 2026-10-21 20:46 | 2026-10-21 21:00 | `phase-P07-done` | [report](reports/phases/P07.md) | queued; empirical data blocked |
| P08 | ML models | done | 2026-10-21 21:02 | 2026-10-21 21:38 | `phase-P08-done` | [report](reports/phases/P08.md) | queued; empirical data blocked |
| P09 | Decision ledger and AI arena | done | 2026-10-21 21:39 | 2026-10-21 23:19 | `phase-P09-done` | [report](reports/phases/P09.md) | deferred by owner; audit has no blocker |
| P09.5 | Architecture alignment and safety hardening | done | 2026-10-22 17:36 | 2026-10-22 18:01 | `phase-P09.5-done` | [report](reports/phases/P09.5.md) | queued; empirical value unproven |
| P10 | Read-only evidence dashboard | done | 2026-10-22 18:36 | 2026-10-22 19:10 | `phase-P10-done` | [report](reports/phases/P10.md) | queued |
| P11a | Read-only MT5 feed and forward evidence | done | 2026-10-23 00:55 | 2026-10-23 01:36 | `phase-P11a-done` | [report](reports/phases/P11a.md) | queued; genuine quotes refused |
| P11a.1 | MT5 recovery and qualification | done; NOT data-qualified | 2026-10-23 11:39 | 2026-10-23 12:10 | `phase-P11a.1-done` | [report](reports/phases/P11a.1.md) | queued; P11b NO-GO |
| P11a.2 | Source-clock profiles and alternative feed qualification | done; NOT data-qualified | 2026-10-23 16:36 | 2026-10-23 17:06 | `phase-P11a.2-done` | [report](reports/phases/P11a.2.md) | queued; per-instrument NO-GO |
| P11a.3 | Twelve Data Basic reference feed | done; bounded M1 qualified for EUR/USD and XAU/USD | 2026-10-23 18:00 | 2026-10-23 18:29 | `phase-P11a.3-done` | [report](reports/phases/P11a.3.md) | queued; no executable quotes or P11b |
| P11b.0 | Reference shadow research engine | done offline; genuine rights blocked | 2026-10-23 18:56 | 2026-10-23 19:43 | `phase-P11b.0-done` | [report](reports/phases/P11b.0.md) | queued; no fills or orders |
| P11b.0.1 | Gold and forex price-only shadow strategies | done offline; genuine rights blocked | 2026-10-24 01:37 | 2026-10-24 02:07 | `phase-P11b.0.1-done` | [report](reports/phases/P11b.0.1.md) | queued; no orders/fills |
| P11b.1 | Read-only broker quote and contract readiness | done offline; genuine unverified | 2026-10-25 00:28 | 2026-10-25 01:11 | `phase-P11b.1-done` | [report](reports/phases/P11b.1.md) | queued; P11b.2 NO-GO |
| P11b.2a | Offline paper trading, risk validation and recovery | done; owned software tests only | 2026-10-27 | 2026-10-27 01:35 | `phase-P11b.2a-done` | [report](reports/phases/P11b.2a.md) | queued; genuine P11b.2b NO-GO |
| P11b.2a.1 | Independent paper-engine validation and gated Windows CI | done; offline only | 2026-10-27 | 2026-10-27 06:42 UTC | `phase-P11b.2a.1-done` | [report](reports/phases/P11b.2a.1.md) | queued; hosted inactive, P11b.2b NO-GO |
| P11b.1a-Prep | Secure owner-assisted OAuth readiness | done; offline only | 2026-10-27 | 2026-10-27 10:11 UTC | `phase-P11b.1a-prep-done` | [report](reports/phases/P11b.1a-prep.md) | queued; genuine authorization pending |
| P11b.1a-RC | Integrated offline release review | review complete; documentation publication authorized | 2026-10-27 | 2026-10-27 10:59 UTC | `b669d43` local source candidate; cleaned publication history | [report](reports/phases/P11b.1a-RC.md) | queued; genuine NO-GO |
| P11e | Approved pre-2025 historical medallion | done; precise boundary gaps recorded | 2026-11-01 | 2026-11-01 12:00 UTC | `58efb4c` source | [report](reports/phases/P11e.md) | queued; no strategy evaluation |
| P11f | Registered crypto deciding test | done; 0 pass / 7 fail / 2 insufficient | 2026-11-02 | 2026-11-02 13:23 UTC batch | `83c67f8` report; merged `ed40682` | [report](reports/phases/P11f.md) | APPROVED on main `6a64b22`; B1 full gate passed; formal review pending |
| P11g | Gold proxy development test | Part A queued; stopped for pre-registration review | 2026-11-03 | Part A gate passed | `d92e120` published; gate `aa2ce8e` | [PR #9](https://github.com/Sabih0610/trading/pull/9) | no genuine reads before APPROVED prereg review on main; no merge |
| P11h | Venue status entry veto | review queued | 2026-11-03 | — | `67e4978` | [PR #7](https://github.com/Sabih0610/trading/pull/7) | 1500 tests pass; ready marker published |
| P11i | Treasury yield context | review queued | 2026-11-03 | — | `0d18a7a` | [PR #6](https://github.com/Sabih0610/trading/pull/6) | 1481 tests pass; ready marker published; no merge claimed |
| P11j Wave 1 | Audit minors and test reliability | queued for review; not merged | 2026-11-03 | full gate passed | `bc6bd58` published; source `6b132f6` | [PR #8](https://github.com/Sabih0610/trading/pull/8) | 1480 pass; P11j.ready; independent review pending |
| P11j Wave 2 | Fill/label audit findings D-3/D-4 | not started | — | — | — | [master](prompts/MASTER-2026-11.md) | waits for F and G Part B merges |
| P11k | Frozen gold 2024 validation | blocked on owner | — | — | — | [master](prompts/MASTER-2026-11.md) | Dukascopy consent file absent |
| P12 | Separately reviewed demo-only gateways; optional stock paper | not started | — | — | — | — | human gate; external orders disabled |
| P13 | Controlled offline learning and AI value evaluation | not started | — | — | — | — | — |
| P14 | 30+ day forward paper/demo evaluation | not started | — | — | — | — | — |
