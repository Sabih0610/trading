# Current handoff — trading bot built (2026-12-06)

Read [how to run the trading bot](how-to/trading-bot.md) and [ADR 0033](adr/0033-trading-bot-execution.md). Decisions D-0066 (paper + Testnet authorized, live locked) and D-0067 (trial 9 default, live in-memory signals).

**Next exact actions:**
1. Owner starts the paper bot: `pwsh -NoProfile -File '.\scripts\bot\install-bot-task.ps1' -Mode paper`.
2. Optional: Testnet keys in `.env`, then the same script with `-Mode testnet`.
3. After 30+ recorded days, the owner decides on real money (go-live gate in the how-to).
4. Independent review of `src/tb/execution/` against AGENTS.md (findings so far: [BOT review](../reports/reviews/BOT-2026-12-review.md)).

# Current handoff — Stage 0 complete (2026-12-06)

Start here: [full project analysis](../reports/reviews/full-project-analysis-2026-12-06.md) (status, ranked findings, gaps, owner decisions, plan) and the [decision log](decisions/DECISIONS.md) up to D-0065.

**Layout now:**
- Code: `F:\trading bot` (owner checkout; has the private `.env`, so never run data CLIs from it).
- Private data: `F:\trading-data`, backup `C:\trading-data-backup` ([how-to](how-to/private-data-root.md)). Run data CLIs from a credential-free worktree with `--root 'F:\trading-data'`.
- Sealed collector: `F:\trading-p11d`, task `TradingBot-P11d-Sealed-XAUT` (logon/crash). Inspect only `reports/data_quality/xaut-collector-health.json`; never touch `data/bronze/forward_sealed/`.
- The only git worktree besides the root is `F:\trading-p11d`.

**Main facts:** 243 registered trials, no pass. The analysis found the peak-drawdown latch never resets inside multi-year training replays (M-1), which biased Stage 3 toward "insufficient evidence"; fix it before any new registration. `src/tb/execution/` and `src/tb/jobs/` are empty. US stocks: S1/S3 built; S2 prices, S4 registration and S5 IBKR paper are not.

**Next exact actions:**
1. Owner runs `scripts/admin/stage0-admin.ps1` as administrator (long paths, recorder boot trigger, locked leftovers, P06 report ACL).
2. Stage 1 correctness fixes with independent tests (analysis §4, §8).
3. Owner decides the research direction and the US price source (analysis §6).

Rules unchanged: never read 2025+ holdout or sealed files; never rerun F/G/P11p batches; no paper/Testnet/orders/P14 or risk-limit changes without the owner.

## Historical handoffs (before 2026-12-06) — superseded

# Current handoff — MASTER-2026-12 complete (2026-11-06)

M/N/O merged; P11p swing Stage 3b merged with the registered verdict **insufficient evidence** (0/27 cells reached 20 training trades; informational 2024: 21 trades, +0.13R, PF 1.93). See [status](../reports/phases/MASTER-2026-12-status.md). The next research direction is the owner's decision; do not start new trials. 243 trials are now counted for any future DSR.

# Current handoff — MASTER complete; final report ready

2026-11-04 18:55 UTC. All MASTER completion conditions hold on main `6848cc3`: F/G final verdicts,H/I/J1/J2,reliability,K acquisition and final living PR #15 are independently approved/merged. [Final MASTER report](../reports/phases/MASTER-2026-11-status.md) lists every verdict, exact approval/gate identities, limitations and next owner decisions. Empty `MASTER-2026-11.ready` submits the report for Claude's final documentary review.

No implementation, registered batch, download, build or full gate remains to run. F162trials=0pass/7fail/2insufficient; G54=1reject/0promising/2insufficient. Never invoke their CLIs, rerun, retune or relabel results. K validation skipped: no promising gold candidate; no K pre-registration or strategy run. All genuine data and original rights/retention remain private and unchanged. PAXG stays data-only. Dukascopy remains withdrawn.

The builder stops this continuation after publishing the final report and deletes `continue-trading-master-review-loop`. Do not auto-resume research from old heartbeat/handoff instructions. Final report review is Claude's documentary queue; future research/operating scope is the owner's decision. No current owner action blocks this completed MASTER scope.

The latest combined source gate has1772pass/2envskip/3live/0xfail, static and safety/14owned studies passed. Final documents have no source/config/test/script/dependency change and claim no new full suite. The environmental owner.env ACL case, collector boot privileges and P14 documentary rights/release remain separate owner/operator matters, not incomplete MASTER implementation.

Preserve all worktrees, private rights/retention and unfinished files. Never run the owner checkout or load its .env. Keep2025+holdout/sealed archives unread and P14 sealed. No Stage4/paper/Testnet/orders/risk-limit change. See the final report before any separately authorized next task.

## Historical handoffs — operational continuation instructions below are superseded

# Current handoff — final MASTER living-docs review

Updated 2026-11-04 18:10 UTC from approved main `7777bb5`. All implementation tracks and the reliability follow-up are **approved and merged by Claude**. This separate living-docs integration awaits review; MASTER's final report/ready marker and heartbeat shutdown follow its actual merge.

F, G, H, I, J1, J2, reliability and K acquisition are approved/merged. F's immutable 162 trials produced 0 pass/7 fail/2 insufficient; G's immutable 54 produced 1 reject/0 promising/2 insufficient. **Never rerun, retune or relabel either batch or invoke their CLIs.** [F report](../reports/phases/P11f.md), [G report](../reports/phases/P11g.md).

J2's strict `low < limit` production fill and gap-aware LOSS labels are merged; every strict audit xfail is resolved. The registered G touch path remains private to its closed historical adapter. Reliability warm-ups/readiness preserve assertions and generated inputs; the risk property keeps its original 200 ms bound. [J2 review](../reports/reviews/P11j-wave2-review.md), [reliability review](../reports/reviews/P11j-reliability-review.md).

K acquisition PR #14 is approved/merged (`89bc63e`, review `7777bb5`): exactly Dec2023–Dec2024 PAXGUSDT1m, thirteen vendor-checksummed monthly archives, two yearly generations/twelve outputs, JSON-only Data Health verification. Actual acquisition source `dcf81c5`; original private rights/retention unchanged, expiry 2028-10-31T23:59:59.344655Z. No PAXG price analysis, chart or strategy run occurred. **K validation skipped: no promising gold candidate**. No K pre-registration is needed. Dukascopy is withdrawn; never download it. [K report](../reports/phases/P11k-acquisition.md), [review](../reports/reviews/P11k-acquisition-review.md).

The final rebased clean source candidate `e2e05bbc0526690878e6eb89a89f6f3fa9d12d4a` passed the original gate once: 1772 tests, 2 environmental skips (absent private .env / optional ZIP), 3 live deselected, 0 xfailed, 23 warnings, 804.13s; Ruff/format619, strict mypy214, safety smoke and all14 owned studies, external orders0. Source/config/tests/scripts/dependencies in this branch are unchanged. No further gate, batch, download or build is needed. Keep failed/interrupted historical traces as non-passes.

Next: Claude reviews/merges this separate `codex/living-docs-2026-11-04-final` branch and its `MASTER-2026-11-final-living.ready` marker. Poll main ~15minutes; apply only actual requested fixes on this branch, never force-push/merge/self-approve. After this actual merge, publish `reports/phases/MASTER-2026-11-status.md` and empty `MASTER-2026-11.ready` under the master, then delete `continue-trading-master-review-loop`. Until then master_complete stays false and both final artifacts stay absent. Agents are usage-limited; root can finish directly.

Use credential-free sibling worktrees; never run the owner checkout or read its .env. Preserve private rights/data and all unfinished work. Never read 2025+ holdout/sealed archives or unseal P14. No Stage4/paper/Testnet/orders/risk changes. Future research direction is for the owner after MASTER: longer holds require a rule change; new hypotheses need fresh registration/trial accounting; pausing research is also an option. This does not block the remaining documentary completion.

## Historical handoffs

# Current handoff — post-G MASTER work

Updated 2026-11-04 12:05 UTC from main `69034f6`. F, G, H, I, J1 and the first living-docs integration are **approved and merged by Claude**. MASTER remains incomplete: J2, K acquisition and the reliability follow-ups still require completion/review.

- **F crypto:** immutable 162-trial batch: **0 pass, 7 fail, 2 insufficient evidence**. No rerun, retuning or relabelling. BTC/ETH/SOL strategy allowlists remain empty.
- **G gold development:** immutable 54-trial batch: **1 reject, 0 promising, 2 insufficient evidence**. Session ORB is rejected in both orderings. A/C have no eligible training cell; their zero OOS trades are insufficient-evidence placeholders. No gold strategy is validated. The amended registration, code/config freeze and full clean gate preceded genuine access; the batch completed 2026-11-04 09:19 UTC.
- **H venue monitor:** merged, optional and veto-only; live polling was not started.
- **I Treasury yields:** merged with original documentary rights/retention and default-off causal feature context.
- **J1:** reviewed audit fixes merged. Separate reviewer-requested reliability follow-ups preserve every assertion and generated input; their full gate/review remains pending.
- **J2:** now unblocked by the F/G merges. D-3 strict trade-through default and D-4 gap-aware loss labels are being implemented on `codex/p11j-audit-minors-w2`; original Stage 3 results remain frozen.
- **K:** Dukascopy is withdrawn. Approved PAXG data-only acquisition covers December 2023 through December 2024. Its solo clean gate is running after a reviewed warm-up-only fix for cold registry setup. The original 200 ms bound and all risk assertions remain unchanged. **The K validation run is skipped: no promising gold candidate.** No K pre-registration or strategy run is needed.

[Crypto report](../reports/phases/P11f.md) · [gold report](../reports/phases/P11g.md) · [gold review](../reports/reviews/P11g-review.md) · [master](../prompts/MASTER-2026-11.md).

Stage 4, paper trading, Testnet, orders and P14 remain outside scope. Future research direction is an owner decision after MASTER: longer holding periods require a rule change; new hypotheses require fresh registration/trial accounting; pausing strategy research is also an option.

Use credential-free sibling task worktrees. Never run the owner checkout or load its private .env. Preserve all existing private rights/retention evidence, worktrees and sealed files. `continue-trading-master-review-loop` remains active with the owner's explicit permission; poll main about every 15 minutes, stay quiet for unchanged states, and disable it only after all completion conditions are met.

G is finished and approved at `94b0b1c`; **never launch its registered batch again**. Its source candidate was `6ce397d`, freeze publication `1a35463`, registration SHA `806c2db7bf100f9d5c59d867b652d0a1b33d8b41fb527621d6a24e4cd7e6ab98`, implementation `db07f2f31746a29f4e65f223151f45a28a420ad81f6981bd6fa022cfdb1e38a4`. Only the permitted aggregate report and price-free frozen parameters are public.

Current worktrees: K `trading-p11k` plus its clean gates; reliability `trading-p11j-reliability` plus gates; J2 `trading-p11j-w2`; this separate consolidation `trading-master-living`. Rebase unpublished branches before review; never force-push or merge main. One full suite at a time, with memory checks before overlapping builds. Partial/failed gates remain non-passes. Use `[skip ci]` and `--no-follow-tags`.

Complete K's genuine acquisition/build only after its full gate passes; inspect metadata summaries, never PAXG prices for analysis. The post-G K validation run is skipped, so no K strategy evaluation or validation registration is authorized or needed. Finish J2 and reliability reviews, consolidate their actual merges here, then publish the final MASTER status/report and ready marker only when the master conditions are true.

## Historical handoffs

# Previous handoff — P11e PR #4 fix round complete

Corrected HistData to one EU-week offset and verified provider duplicate removal;
conflicting repeats quarantine the whole day. Six private FX generations are rebuilt
from unchanged Bronze. Old/new duplicate counts and weekly-open offsets remain private.
Clean offline gate: 1337 passed, 1 skipped, 3 deselected, 5 xfailed, 23 warnings in 828.39s (0:13:48). Ruff, format, strict mypy (188 sources), smoke and 14 owned
studies pass on 56964f6b3c4d5789462c6690b2e25a3aad8c470a. Later edits are documentation only.
Dukascopy consent remains absent; no requests/cross-check. Stage 3 spreads still need
owner review. No strategy evaluation, holdout access, sealed changes or main merge.

Keep the credential-free P11e worktree, private data and finite-retention evidence.
The original published PR tip remains an ancestor, permitting a non-force push after
the requested rebase. Corrected owner prompt/review copies include main ec75191.
Next: independent fix-round re-review; consent, safe boundary history and spread-floor
approval remain separate. [Report](../reports/phases/P11e.md) and [validation](../reports/validation/P11e/summary.json).

## Previous completion

# Current handoff — P11e complete with documented coverage gaps

Task branch `codex/p11e-acquire-history`; clean-tested source 58efb4c.
Approved historical acquisition, yearly Silver/Gold and all-five metadata health
verify privately in the credential-free P11e checkout. The populated quality table
is `reports/data_quality/P11e-symbol-year-quality.md` plus JSON. Genuine artifacts
and quality values remain ignored; finite retention ends at the reviewed deadline.

Dukascopy consent file not found at the specified owner path, so no Dukascopy
requests were made. HistData safe annual files are acquired; 2020/2024 whole-file
UTC boundary gaps have exact private reasons. Legacy Dukascopy samples remain not
for evaluation. Review spread floors and instrument calendars before Stage 3.

Clean offline gate: 1302 passed, 1 skipped, 3 deselected, 5 xfailed, 23 warnings in 611.22s (0:10:11); Ruff/format/strict mypy, smoke and 14 owned paper studies
pass. Bounded summaries retain complete hashed private quality details; scores,
counters, generations, bar bytes and generic reader bounds are unchanged. Runtime
provenance is recorded privately. No genuine strategy evaluation or external orders.

Published with skip-ci/no tags: [PR #4](https://github.com/Sabih0610/trading/pull/4) is open and unmerged.
Next: independent implementation review and documented coverage/cost/calendar
review before Stage 3. Do not merge main or run a subsequent phase. Sealed XAUT checkout, task,
process and all archive files remained untouched. See [report](../reports/phases/P11e.md),
[validation](../reports/validation/P11e/summary.json), [runbook](how-to/forex-history.md).

## Previous handoff — P11d review fixes

# Current handoff — P11d review fixes complete

Owner approved PR #3 with fixes before merge. Original review is copied unchanged
to [P11d review](../reports/reviews/P11d-review.md). Cadence now uses a configurable
900-second first-row interval, UTC-hour/gap/shutdown triggers and 200000-row cap;
seal/write/checksum primitives are unchanged. Registry type refusal is explicit,
including a python -O regression. Dedicated-checkout/post-merge steps and the
permanent legacy small-file shape are documented. 56 focused tests pass.
Full clean-checkout gate passed on 87f7bf9: 1267 tests pass, five known xfails,
one environmental skip, three live deselected; Ruff/format/mypy, smoke and 14 paper
studies pass. Restarted the collector at 2026-11-01 08:14 UTC on that source.
One-hour health-only observation passed from 2026-11-01T08:14:39.373068+00:00
to 2026-11-01T09:14:39.374879+00:00: four Parquet parts plus four manifests,
maximum four parts per UTC-hour bucket, sequence gaps unchanged at zero. One
reconnect recovered; collector remained connected at completion. The counters
are session-local; no archive files were listed or read.
Fixes are pushed to [PR #3](https://github.com/Sabih0610/trading/pull/3); final
evidence updates are documentation only. Keep the dedicated collector checkout
available; follow its [runbook](how-to/sealed-xaut-collector.md) only after merge.
Next: owner merge/review decision, historical admission and optional privileged
boot setup. Keep all existing sealed files untouched and do not merge main.

## Previous handoff — initial P11d publication

P11d branch `codex/p11d-audit-fixes-real-data` is rebased onto main `66be38c`,
including the owner's sealed-forward exception. Part A fixes and Part B engineering
are committed; lint, format, strict mypy (183 files) and 58 focused cases pass.
Five consecutive serial full suites passed on source d1e4e18: three clean suites,
the full clean offline gate, then an empty-fixture-.env owner-presence checkout.
Each clean run has 1253 passes / 5 known minor xfails / 1 skip / 3 live deselected;
the presence fixture has 1247 passes / 6 expected skips / 6 xfails. Offline smoke
and all 14 owned paper studies pass. The source tree remains
291373a1fe17d2228b118f4c352a6cc55efe459d; subsequent commits update docs only.
See [sanitized validation](../reports/validation/P11d/summary.json).
Ignored raw logs remain local; earlier concurrent/timing diagnostics do not count.

The sealed XAUT collector is running from this worktree under scheduled task
`TradingBot-P11d-Sealed-XAUT`. Inspect **only**
`reports/data_quality/xaut-collector-health.json` or Data Health. Never open/hash/
scan/copy files under `data/bronze/forward_sealed/`; they are read-denied until a
separately authorized one-use P14 release. Keep this worktree/environment available.
Current-user logon/crash recovery is installed; Windows denied unattended boot
registration, so operator privileges remain pending. A brief manual-helper transfer
occurred before the scheduled writer's fresh session; no back-fill was attempted.

Historical BTC/ETH/SOL admission remains BLOCKED — DATASET NOT AUTHORIZED.
No genuine historical acquisition, evaluation, credentials, orders or hosted CI.
The owner's original `.env` and other worktrees remain untouched.
Published task branch with `--no-follow-tags` and `[skip ci]`; [PR #3](https://github.com/Sabih0610/trading/pull/3)
is open and unmerged. Next: independent review, genuine historical dataset approval
and operator boot-task setup.
Do not merge main or start P11e/P14. See [report](../reports/phases/P11d.md) and
[journal](journal/P11d-journal.md).

## Previous handoff — P11c.0 local market research

Dedicated local branch `codex/p11c-0-research-mvp` directly integrates repaired
`978aad2`. Original credential-owning checkout and existing worktrees remain
preserved. Owned CSV/Parquet registry→import→existing strategies→labels→report→replay
and read-only dashboard are implemented; full completion results are in
[P11c.0](../reports/phases/P11c.0.md).
All quality gates pass: 1,084 tests, 3 optional live deselected, 23 existing warnings;
all 55 remediation regressions, smoke and 14 identical paper states pass. Both owned
CSV/Parquet runs replay identically. No actual licensed dataset has been admitted.

Start review with [ADR0018](adr/0018-permission-gated-local-market-research.md),
[dataset/protocol contract](specifications/local-market-research.md),
[runbook](how-to/local-market-research.md) and
[source candidates](research/P11c.0-research.md). With an existing pinned Python 3.12
environment, `scripts/research.ps1 -Python <python.exe> -ResearchArguments @('demo')`
demonstrates owned software only. No dependency installation is needed.

Next exact action: independent review of this local phase and six repairs; select
one actual licensed local EURUSD dataset with distinct owner/reviewer approvals,
then separately authorize P11c.1 qualification. XAUUSD needs its own evidence.
Genuine evaluation is BLOCKED — DATASET NOT AUTHORIZED. Do not change the frozen
protocol, extend old retention, access 2025+ data or promote midpoint outcomes into
broker execution performance. cTrader OAuth remains unfinished and untouched.
Owner follow-up authorizes task-branch publication and the README quick start.
Main merge, hosted CI, provider requests, real authorization and external orders
remain unauthorized. P11c.1 is unstarted. Earlier general Git instructions and
historical status below do not override this phase's explicit restrictions.

## Previous remediation checkpoint

F-01–F-06 fixes are implemented in a separate credential-free checkout from sanitized
85f87ce, implementation-equivalent to candidate b669d43. The original review and all
protected worktrees remain preserved. Full offline validation passes: 992 tests/3 live deselected, all quality gates,
safety smoke and 14 deterministic studies.

Current owner scope supersedes the historical general push preference: no genuine
integration/provider use/OAuth, credentials, external orders, push or CI activation.
Use existing dependencies and `scripts/check-rc-remediation.ps1`; no sync is needed.
Do not reuse prior journals under new code or repair missing schema/lifetime pins.

[Report](../reports/phases/P11b-RC-remediation.md) ·
[Original review](../reports/reviews/P11b1a-independent-security-review.md) ·
[Research runbook](how-to/broker-independent-research.md) ·
[Codex-ready plan](specifications/P11b-broker-independent-research-plan.md) ·
[ADR](adr/0017-rc-permission-retention-and-recovery-boundaries.md).

Next: obtain independent human review of the patch/plan. Continue broker-independent
research using the plan and documented owned/licensed dataset admission rules.
Actual results and hashes are in the completion evidence. Independent human review remains pending.
No licensed market dataset has been admitted; research currently uses generated fixtures.
Genuine P11b.1a and P11b.2b remain NO-GO. Hosted CI stays inactive.
