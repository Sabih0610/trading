"""One short daily paper session for every paper account, plus moving their saved state (D-0083).

Used by the scheduled GitHub job so the laptop does not have to stay on. Paper only: nothing here
can build a testnet or live broker. A session ticks the ordinary engines until today's decision is
recorded; stops hit while nothing was running are replayed from public minute bars by the paper
broker, exactly as after a laptop restart. State is moved as plain SQLite copies, and importing
refuses missing, damaged or already present state so recorded days are never silently reset.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from tb.core.leases import writer_lease
from tb.execution.config import LiveConfig, Mode
from tb.execution.engine import TradingEngine
from tb.execution.rotation_engine import RotationEngine
from tb.execution.state import StateStore

logger = logging.getLogger("tb.jobs.paper_session")

Engine = TradingEngine | RotationEngine
STATE_FILE = "state.sqlite"
MIN_TICKS = 3
TICK_PAUSE_SECONDS = 3.0  # between good ticks
RETRY_PAUSE_SECONDS = 15.0  # after a failure, or while the decision is not yet due
ACCOUNT_LIMIT_SECONDS = 240.0


class PaperStateError(RuntimeError):
    """The saved paper state is missing, damaged or would be overwritten."""


@dataclass(frozen=True)
class AccountResult:
    account: str
    ok: bool
    note: str
    days: int = 0
    equity: str = "-"
    open_positions: int = 0
    closed_trades: int = 0
    last_decision: str = "-"


def paper_configs(config: LiveConfig) -> list[LiveConfig]:
    """The main paper account and every extra one, always in paper mode."""
    paper = config.model_copy(update={"mode": Mode.PAPER, "live_trading_enabled": False})
    return [paper, *(paper.for_account(a.name) for a in config.paper_accounts)]


def _inspect(path: Path) -> None:
    """Raise unless ``path`` is an undamaged bot database holding an engine and a paper account."""
    if not path.is_file():
        raise PaperStateError(f"missing saved state: {path.parent.name}/{path.name}")
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        intact = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        keys = {row[0] for row in db.execute("SELECT key FROM kv")}
        days = db.execute("SELECT COUNT(*) FROM equity").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        raise PaperStateError(f"damaged saved state: {path.parent.name} ({exc})") from exc
    finally:
        db.close()
    if not intact or not {"engine", "paper_broker"} <= keys or not days:
        raise PaperStateError(f"incomplete saved state: {path.parent.name}")


def export_state(config: LiveConfig, root: Path, dest: Path) -> list[str]:
    """Copy every paper account's database to ``dest``; safe while the bots are running."""
    if dest.exists() and any(dest.iterdir()):
        raise PaperStateError(f"export folder is not empty: {dest}")
    names = []
    for cfg in paper_configs(config):
        source = cfg.state_path(root) / STATE_FILE
        _inspect(source)
        target = dest / source.parent.name / STATE_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        out = sqlite3.connect(target)
        try:
            src.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")
        finally:
            out.close()
            src.close()
        _inspect(target)
        names.append(source.parent.name)
    return names


def import_state(config: LiveConfig, root: Path, source: Path) -> list[str]:
    """Install exported databases; all accounts or none, and never over existing state."""
    pairs = [
        (source / c.state_path(root).name / STATE_FILE, c.state_path(root) / STATE_FILE)
        for c in paper_configs(config)
    ]
    for saved, target in pairs:
        _inspect(saved)
        if target.exists():
            raise PaperStateError(f"state already exists here: {target.parent.name}")
    for saved, target in pairs:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(saved, target)
    return [target.parent.name for _, target in pairs]


def _settled(engine: Engine, now: datetime) -> bool:
    """Today's decision is recorded and no order outcome is unknown."""
    state = engine.state
    if state is None or state.pending is not None:
        return False
    close = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now < close + timedelta(seconds=engine.config.decision_delay_seconds):
        return False
    return state.last_decision_close is not None and state.last_decision_close >= close


def run_account(
    engine: Engine,
    name: str,
    *,
    pause: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> AccountResult:
    """Tick one engine until today's work is done or the time limit is reached."""
    if engine.config.mode is not Mode.PAPER:
        raise ValueError("a paper session runs paper accounts only")
    started = clock()
    good, note = 0, ""
    while True:
        try:
            now = engine.broker.server_time()
            engine.tick(now)
            good += 1
            note = "" if _settled(engine, now) else "today's decision is not recorded yet"
        except Exception as exc:
            good = 0
            note = f"{type(exc).__name__}: {exc}"
            logger.warning("paper session tick failed (%s): %s", name, note)
        done = good >= MIN_TICKS and not note
        if done or clock() - started >= ACCOUNT_LIMIT_SECONDS:
            return _result(engine.store, name, done, note)
        pause(RETRY_PAUSE_SECONDS if note else TICK_PAUSE_SECONDS)


def _result(store: StateStore, name: str, ok: bool, note: str) -> AccountResult:
    state: dict[str, Any] = store.get("engine") or {}
    curve = store.equity_curve()
    held = state.get("positions") or ({"one": 1} if state.get("position") else {})
    if ok and state.get("halted"):
        note = f"halted: {state['halted']}"
    return AccountResult(
        account=name,
        ok=ok,
        note=note or "ok",
        days=store.operating_days(),
        equity=f"{curve[-1][1]:.2f}" if curve else "-",
        open_positions=len(held),
        closed_trades=len(store.trades()),
        last_decision=str(state.get("last_decision_close") or "-")[:10],
    )


def run_session(
    config: LiveConfig,
    root: Path,
    build: Callable[[LiveConfig], Engine],
    *,
    pause: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> list[AccountResult]:
    """Run every paper account in turn; one failing account does not stop the others."""
    results = []
    for cfg in paper_configs(config):
        name = cfg.state_path(root).name
        try:
            _inspect(cfg.state_path(root) / STATE_FILE)
            engine = build(cfg)
            try:
                with writer_lease(engine.state_dir / "bot.lock"):
                    results.append(run_account(engine, name, pause=pause, clock=clock))
            finally:
                engine.store.close()
        except Exception as exc:
            logger.exception("paper session failed (%s)", name)
            results.append(AccountResult(name, False, f"{type(exc).__name__}: {exc}"))
    return results


def summary_markdown(results: list[AccountResult], at: datetime) -> str:
    lines = [
        f"## Paper accounts, {at.astimezone(UTC):%Y-%m-%d %H:%M} UTC (simulated money)",
        "",
        "| Account | Result | Days | Equity (USDT) | Open | Closed trades | Last decision |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        note = r.note.replace("|", "/").replace("\n", " ")[:200]
        lines.append(
            f"| {r.account} | {'' if r.ok else 'FAILED: '}{note} | {r.days} | {r.equity} "
            f"| {r.open_positions} | {r.closed_trades} | {r.last_decision} |"
        )
    return "\n".join(lines) + "\n"
