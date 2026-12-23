"""Scenarios for the scheduled paper session (D-0083): real engines, faked public market."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from tb.execution.config import Mode, load_live_config
from tb.execution.market_data import Kline
from tb.execution.models import BrokerError, SymbolRules, Ticker
from tb.execution.state import StateStore
from tb.jobs import bot
from tb.jobs.paper_session import (
    STATE_FILE,
    PaperStateError,
    export_state,
    import_state,
    paper_configs,
    run_session,
    summary_markdown,
)

D = Decimal
ROOT = Path(__file__).resolve().parents[2]
FRIDAY = datetime(2026, 12, 11, tzinfo=UTC)
FOLDERS = ["paper", "paper-breakout20", "paper-volume20", "paper-rotation"]


class FakeMarket:
    """Steadily rising daily prices, so the Friday rotation buys; minute bars as given."""

    now = FRIDAY + timedelta(minutes=7)
    down = False
    minute_low = D("100")

    def __init__(self, *_args, **_kwargs) -> None: ...

    def server_time(self):
        if FakeMarket.down:
            raise BrokerError("venue unreachable")
        return FakeMarket.now

    def rules(self, symbol):
        base = symbol.removesuffix("USDT")
        return SymbolRules(symbol, base, "USDT", D("0.01"), D("0.0001"), D("0.0001"), D("5"))

    def ticker(self, symbol):
        return Ticker(symbol, D("99.99"), D("100.01"))

    def klines(self, symbol, interval, limit=1000, start=None):
        now = FakeMarket.now
        if interval == "1m":
            first = start.replace(second=0, microsecond=0)
            count = min(limit, int((now - first).total_seconds() // 60))
            low = FakeMarket.minute_low
            return [self._bar(first + timedelta(minutes=i), 1, D("100"), low) for i in range(count)]
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        span = {"1d": 1, "1w": 7}[interval]
        latest = today if span == 1 else today - timedelta(days=today.weekday())
        opens = [latest - timedelta(days=span * n) for n in range(limit - 1, -1, -1)]
        return [
            self._bar(o, 1440 * span, D(100) / (1 + D("0.001") * max(0, (today - o).days)), None)
            for o in opens
        ]

    @staticmethod
    def _bar(opened, minutes, price, low):
        low = price * D("0.99") if low is None else low
        closed = opened + timedelta(minutes=minutes)
        return Kline(
            opened_at=opened,
            closed_at=closed,
            open=price,
            high=price * D("1.01"),
            low=low,
            close=price,
            volume=D("1000"),
        )


@pytest.fixture
def config():
    return load_live_config()


@pytest.fixture(autouse=True)
def market(monkeypatch):
    monkeypatch.setattr(bot, "PublicMarketData", FakeMarket)
    monkeypatch.setattr(FakeMarket, "now", FRIDAY + timedelta(minutes=7))
    monkeypatch.setattr(FakeMarket, "down", False)
    monkeypatch.setattr(FakeMarket, "minute_low", D("99.9"))


def session(config, root, build=None):
    clock = iter(range(0, 100_000, 15))
    return run_session(
        config,
        root,
        build or (lambda cfg: bot.build_engine(cfg, root=root)),
        pause=lambda _s: None,
        clock=lambda: float(next(clock)),
    )


_SEEDED: dict[str, bytes] = {}


def seed(config, root):
    """Four accounts created the ordinary way, one tick on Thursday; built once, then copied."""
    if not _SEEDED:
        FakeMarket.now = FRIDAY - timedelta(hours=12)
        for cfg in paper_configs(config):
            engine = bot.build_engine(cfg, root=root)
            engine.tick(FakeMarket.now)
            engine.store.close()
            path = cfg.state_path(root) / STATE_FILE
            _SEEDED[path.parent.name] = path.read_bytes()
        FakeMarket.now = FRIDAY + timedelta(minutes=7)
    for folder, data in _SEEDED.items():
        path = root / "work/live" / folder / STATE_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def store(root, folder):
    return StateStore(root / "work/live" / folder / STATE_FILE)


def test_session_covers_every_paper_account_and_stays_paper(config):
    live = config.model_copy(update={"mode": Mode.LIVE, "live_trading_enabled": True})
    configs = paper_configs(live)
    assert [c.state_path(Path("x")).name for c in configs] == FOLDERS
    assert all(c.mode is Mode.PAPER and not c.live_trading_enabled for c in configs)


def test_full_day_round_trip_keeps_days_and_repeats_change_nothing(config, tmp_path):
    laptop, cloud = tmp_path / "laptop", tmp_path / "cloud"
    seed(config, laptop)
    assert export_state(config, laptop, tmp_path / "out") == FOLDERS
    assert import_state(config, cloud, tmp_path / "out") == FOLDERS

    results = session(config, cloud)
    assert all(r.ok for r in results), results
    assert {r.days for r in results} == {2}
    assert {r.last_decision for r in results} == {"2026-12-11"}
    rotation = next(r for r in results if r.account == "paper-rotation")
    assert rotation.open_positions >= 1

    before = store(cloud, "paper-rotation").get("paper_broker")
    FakeMarket.now += timedelta(minutes=30)
    again = session(config, cloud)
    assert [r.open_positions for r in again] == [r.open_positions for r in results]
    assert store(cloud, "paper-rotation").get("paper_broker")["balances"] == before["balances"]


def test_stop_hit_while_nothing_ran_is_applied_next_morning(config, tmp_path):
    seed(config, tmp_path)
    assert next(r for r in session(config, tmp_path) if "rotation" in r.account).open_positions
    FakeMarket.now = FRIDAY + timedelta(days=1, minutes=7)
    FakeMarket.minute_low = D("50")
    after = next(r for r in session(config, tmp_path) if "rotation" in r.account)
    trades = store(tmp_path, "paper-rotation").trades()
    assert after.open_positions == 0 and trades
    assert {t["reason"] for t in trades} == {"stop"}


def test_start_after_the_entry_window_buys_nothing(config, tmp_path):
    seed(config, tmp_path)
    FakeMarket.now = FRIDAY + timedelta(hours=3)
    results = session(config, tmp_path)
    assert all(r.ok and r.open_positions == 0 for r in results)


def test_start_before_the_decision_is_due_is_a_failure_not_a_success(config, tmp_path):
    seed(config, tmp_path)
    FakeMarket.now = FRIDAY + timedelta(seconds=20)
    assert not any(r.ok for r in session(config, tmp_path))


def test_venue_down_fails_loudly_and_keeps_the_saved_state(config, tmp_path):
    seed(config, tmp_path)
    FakeMarket.down = True
    results = session(config, tmp_path)
    assert not any(r.ok for r in results)
    assert "venue unreachable" in results[0].note and results[0].days == 1
    assert "FAILED" in summary_markdown(results, FRIDAY)
    export_state(config, tmp_path, tmp_path / "out")
    FakeMarket.down = False
    assert all(r.ok for r in session(config, tmp_path))


def test_one_broken_account_does_not_stop_the_others(config, tmp_path):
    seed(config, tmp_path)

    def build(cfg):
        if cfg.account == "breakout20":
            raise RuntimeError("broken")
        return bot.build_engine(cfg, root=tmp_path)

    results = session(config, tmp_path, build)
    assert [r.ok for r in results] == [True, False, True, True]


def test_session_never_creates_a_missing_account(config, tmp_path):
    results = session(config, tmp_path)
    assert not any(r.ok for r in results)
    assert not list(tmp_path.rglob(STATE_FILE))


@pytest.mark.parametrize("damage", ["missing", "garbage", "truncated", "empty_db", "no_days"])
def test_import_refuses_bad_state_and_installs_nothing(config, tmp_path, damage):
    seed(config, tmp_path / "laptop")
    out = tmp_path / "out"
    export_state(config, tmp_path / "laptop", out)
    target = out / FOLDERS[-1] / STATE_FILE
    if damage == "missing":
        target.unlink()
    elif damage == "garbage":
        target.write_bytes(b"not a database" * 500)
    elif damage == "truncated":
        target.write_bytes(target.read_bytes()[:5000])
    elif damage == "empty_db":
        target.unlink()
        StateStore(target).close()
    else:
        db = sqlite3.connect(target)
        db.execute("DELETE FROM equity")
        db.commit()
        db.close()
    with pytest.raises(PaperStateError):
        import_state(config, tmp_path / "cloud", out)
    assert not list((tmp_path / "cloud").rglob(STATE_FILE))


def test_import_never_overwrites_and_export_needs_an_empty_folder(config, tmp_path):
    seed(config, tmp_path)
    export_state(config, tmp_path, tmp_path / "out")
    with pytest.raises(PaperStateError, match="already exists"):
        import_state(config, tmp_path, tmp_path / "out")
    with pytest.raises(PaperStateError, match="not empty"):
        export_state(config, tmp_path, tmp_path / "out")


def test_export_while_the_bot_has_the_database_open_includes_latest_rows(config, tmp_path):
    seed(config, tmp_path)
    live = store(tmp_path, "paper")
    try:
        live.record_equity(FRIDAY + timedelta(days=5), D(1), D(1), D(0))
        export_state(config, tmp_path, tmp_path / "out")
    finally:
        live.close()
    copy = StateStore(tmp_path / "out" / "paper" / STATE_FILE)
    assert copy.operating_days() == 2
    copy.close()


# ---- the GitHub job ---------------------------------------------------------------------


def test_job_is_owner_gated_read_only_pinned_and_keyless():
    import re

    text = (ROOT / ".github/workflows/paper-bot.yml").read_text(encoding="utf-8")
    flow = yaml.load(text, Loader=yaml.BaseLoader)
    assert set(flow["on"]) == {"schedule", "workflow_dispatch"}
    assert flow["permissions"] == {"contents": "read", "actions": "read"}
    assert flow["concurrency"]["cancel-in-progress"] == "false"
    job = flow["jobs"]["session"]
    assert "vars.PAPER_BOT_APPROVED == 'true'" in job["if"]
    assert "github.ref == 'refs/heads/main'" in job["if"]
    uses = [s["uses"] for s in job["steps"] if "uses" in s]
    assert all(re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", u) for u in uses) and len(uses) == 3
    assert job["steps"][0]["with"]["persist-credentials"] == "false"
    assert not any(w in text for w in ("secrets.", "continue-on-error", "BINANCE", "pull_request"))
    # Every start lies inside the 00:01-02:00 UTC decision window.
    for cron in flow["on"]["schedule"]:
        minute, hour = (int(x) for x in cron["cron"].split()[:2])
        assert 1 < hour * 60 + minute < 120


def _artifact(run_id, created, branch="main", repo=7, expired=False):
    return {
        "name": "paper-state",
        "expired": expired,
        "created_at": created,
        "workflow_run": {"id": run_id, "head_branch": branch, "head_repository_id": repo},
    }


GOOD = _artifact(11, "2026-12-24T00:20:00Z")
OLDER = _artifact(10, "2026-12-23T00:20:00Z")
FORK = _artifact(99, "2026-12-25T00:20:00Z", repo=8)
BRANCH = _artifact(98, "2026-12-25T00:20:00Z", branch="other")
GONE = _artifact(97, "2026-12-25T00:20:00Z", expired=True)


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="needs PowerShell")
@pytest.mark.parametrize(
    "start,artifacts,private,fail,expected",
    [
        ("previous", [OLDER, GOOD, FORK, BRANCH, GONE], False, "", "run download 11 "),
        ("previous", [], False, "", None),
        ("previous", [FORK, BRANCH, GONE], False, "", None),
        ("previous", [GOOD], True, "", None),
        ("previous", [GOOD], False, "artifacts", None),
        ("previous", [GOOD], False, "download", None),
        ("seed", [GOOD], False, "", None),
        ("seed", [], False, "download", None),
    ],
)
def test_restore_takes_only_our_newest_state_or_stops(
    tmp_path, start, artifacts, private, fail, expected
):
    (tmp_path / "artifacts.json").write_text(json.dumps({"artifacts": artifacts}))
    (tmp_path / "repo.json").write_text(json.dumps({"id": 7, "private": private}))
    fake = tmp_path / "wrap.ps1"
    fake.write_text(
        "function global:gh {\n"
        "  $line = $args -join ' '\n"
        "  Add-Content -LiteralPath $env:TRACE -Value $line\n"
        "  if ($env:FAIL -and $line.Contains($env:FAIL)) { $global:LASTEXITCODE = 1; return }\n"
        "  $global:LASTEXITCODE = 0\n"
        "  if ($line -match 'artifacts') { Get-Content -Raw $env:DATA/artifacts.json }\n"
        "  elseif ($line -match '^api') { Get-Content -Raw $env:DATA/repo.json }\n"
        "}\n"
        f"& '{ROOT / 'scripts/bot/cloud-restore.ps1'}' -StartFrom {start} -Repository o/r "
        "-Destination $env:DATA/in\n"
    )
    trace = tmp_path / "trace.txt"
    env = {
        **os.environ,
        "TRACE": str(trace),
        "FAIL": fail,
        "DATA": str(tmp_path),
        "RUNNER_TEMP": str(tmp_path),
    }
    run = subprocess.run(
        ["pwsh", "-NoProfile", "-File", str(fake)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if expected is None:
        assert run.returncode != 0, run.stdout
    else:
        assert run.returncode == 0, run.stderr
        assert expected in trace.read_text()
