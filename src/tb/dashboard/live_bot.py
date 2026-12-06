"""Read-only dashboard view of the trading bot's state database.

It opens the bot's SQLite file in read-only mode and never imports the execution package, so the
dashboard keeps no order, network or write capability.
"""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import Any

import streamlit as st
import yaml

from tb.paper.bot_performance import benchmark_comparison, score

_MODES = ("paper", "testnet", "live")
_KILL_FILE = "KILL"  # mirrors tb.execution.engine.KILL_FILE


def _state_dir(root: Path) -> str:
    try:
        raw = yaml.safe_load((root / "config" / "live.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        raw = {}
    value = raw.get("state_dir", "work/live") if isinstance(raw, dict) else "work/live"
    path = Path(str(value))
    if path.is_absolute() or ".." in path.parts:
        return "work/live"
    return str(value)


def read_bot_state(db: Path) -> dict[str, Any]:
    """Return engine state, equity curve, trades and recent events from a read-only connection."""
    uri = db.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        row = conn.execute("SELECT value FROM kv WHERE key = 'engine'").fetchone()
        curve = conn.execute("SELECT at, equity FROM equity ORDER BY at").fetchall()
        cursor = conn.execute("SELECT * FROM trades ORDER BY id")
        names = [c[0] for c in cursor.description]
        trades = [dict(zip(names, r, strict=True)) for r in cursor.fetchall()]
        events = conn.execute(
            "SELECT at, kind, detail FROM events ORDER BY id DESC LIMIT 30"
        ).fetchall()
        days = conn.execute("SELECT COUNT(DISTINCT substr(at, 1, 10)) FROM equity").fetchone()[0]
    return {
        "engine": {} if row is None else json.loads(row[0]),
        "curve": [(a, Decimal(e)) for a, e in curve],
        "trades": trades,
        "events": [{"at": a, "kind": k, "detail": d} for a, k, d in events],
        "days": int(days),
    }


def live_bot_view(root: Path) -> None:
    st.header("Trading bot")
    base = root / _state_dir(root)
    accounts = sorted(
        p.name
        for p in (base.glob("*") if base.is_dir() else [])
        if (p / "state.sqlite").is_file() and p.name.split("-", 1)[0] in _MODES
    )
    if not accounts:
        st.info("No bot state yet. Start it with: uv run tb bot run")
        return
    name = st.selectbox("Account", accounts, index=0)
    folder = base / name
    db = folder / "state.sqlite"
    data = read_bot_state(db)
    state, curve, trades = data["engine"], data["curve"], data["trades"]
    cash = Decimal(str(state.get("cash", "0")))
    equity = curve[-1][1] if curve else cash
    cols = st.columns(4)
    cols[0].metric("Equity (USDT)", f"{equity:,.2f}")
    cols[1].metric("Closed trades", len(trades))
    cols[2].metric("Net P&L", f"{sum((Decimal(t['pnl']) for t in trades), Decimal(0)):,.2f}")
    cols[3].metric("Operating days", data["days"])
    kill = (folder / _KILL_FILE).exists()
    halted = state.get("halted")
    safety = state.get("safety", {})
    if kill or halted or safety.get("peak_halted"):
        st.warning(
            f"Kill switch: {'ON' if kill else 'off'} | halt: {halted or 'none'} | "
            f"peak-drawdown latch: {safety.get('peak_halted', False)}"
        )
    perf = score(trades, [e for _, e in curve])
    st.subheader("How well is it doing?")
    st.info(perf.verdict)
    p = st.columns(5)
    p[0].metric("Win rate", "n/a" if perf.win_rate is None else f"{perf.win_rate:.0%}")
    p[1].metric("Mean R / trade", "n/a" if perf.mean_r is None else f"{perf.mean_r:+.2f}")
    p[2].metric(
        "Profit factor", "n/a" if perf.profit_factor is None else f"{perf.profit_factor:.2f}"
    )
    p[3].metric("Max drawdown", f"{perf.max_drawdown_pct:.2f}%")
    p[4].metric("Return", "n/a" if perf.return_pct is None else f"{perf.return_pct:+.2f}%")
    st.table(benchmark_comparison(perf, data["days"]))
    st.subheader("Open position")
    if state.get("position"):
        st.json(state["position"])
    else:
        st.write("Flat.")
    if curve:
        st.subheader("Equity")
        st.line_chart({"equity": [float(e) for _, e in curve]})
    st.subheader("Closed trades")
    st.dataframe(trades, use_container_width=True)
    st.subheader("Recent events")
    st.dataframe(
        [{"at": e["at"][:19], "kind": e["kind"], "detail": e["detail"]} for e in data["events"]],
        use_container_width=True,
    )
    st.caption(
        "Read-only. Stop the bot with `uv run tb bot kill` (add `--flatten` to sell the position)."
    )
