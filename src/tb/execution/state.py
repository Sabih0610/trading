"""Crash-safe SQLite state for the trading bot (one database per mode).

Every mutation is one transaction. Decimals are stored as strings so nothing is rounded by
a float round trip. The database lives in the git-ignored bot state folder, never in the
research data root.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    entered_at TEXT NOT NULL,
    exited_at TEXT NOT NULL,
    quantity TEXT NOT NULL,
    entry_price TEXT NOT NULL,
    exit_price TEXT NOT NULL,
    pnl TEXT NOT NULL,
    r_multiple TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS equity (
    at TEXT PRIMARY KEY,
    equity TEXT NOT NULL,
    cash TEXT NOT NULL,
    position_value TEXT NOT NULL
);
"""


def _default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    raise TypeError(f"not serializable: {type(value).__name__}")


def dumps(value: Any) -> str:
    return json.dumps(value, default=_default, sort_keys=True)


class StateStore:
    """Small typed facade over one SQLite file."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._db = sqlite3.connect(path, isolation_level=None, timeout=30)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield self._db
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    # ---- key/value -------------------------------------------------------------------
    def get(self, key: str) -> Any:
        row = self._db.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return None if row is None else json.loads(row[0])

    def put(self, key: str, value: Any, *, conn: sqlite3.Connection | None = None) -> None:
        (conn or self._db).execute(
            "INSERT INTO kv(key, value, updated_at) VALUES(?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (key, dumps(value), datetime.now(UTC).isoformat()),
        )

    # ---- journal ---------------------------------------------------------------------
    def event(
        self,
        at: datetime,
        kind: str,
        detail: dict[str, Any],
        *,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        (conn or self._db).execute(
            "INSERT INTO events(at, kind, detail) VALUES(?, ?, ?)",
            (at.astimezone(UTC).isoformat(), kind, dumps(detail)),
        )

    def events(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT at, kind, detail FROM events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [{"at": a, "kind": k, "detail": json.loads(d)} for a, k, d in rows]

    def record_trade(
        self, trade: dict[str, Any], *, conn: sqlite3.Connection | None = None
    ) -> None:
        (conn or self._db).execute(
            "INSERT INTO trades(symbol, entered_at, exited_at, quantity, entry_price, "
            "exit_price, pnl, r_multiple, reason) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            tuple(
                _default(trade[k]) if isinstance(trade[k], Decimal | datetime) else trade[k]
                for k in (
                    "symbol",
                    "entered_at",
                    "exited_at",
                    "quantity",
                    "entry_price",
                    "exit_price",
                    "pnl",
                    "r_multiple",
                    "reason",
                )
            ),
        )

    def trades(self) -> list[dict[str, Any]]:
        cursor = self._db.execute("SELECT * FROM trades ORDER BY id")
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def record_equity(
        self, at: datetime, equity: Decimal, cash: Decimal, position_value: Decimal
    ) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO equity(at, equity, cash, position_value) VALUES(?, ?, ?, ?)",
            (at.astimezone(UTC).isoformat(), str(equity), str(cash), str(position_value)),
        )

    def equity_curve(self) -> list[tuple[str, Decimal]]:
        rows = self._db.execute("SELECT at, equity FROM equity ORDER BY at").fetchall()
        return [(a, Decimal(e)) for a, e in rows]

    def operating_days(self) -> int:
        """Distinct UTC days with at least one equity snapshot (go-live evidence)."""
        row = self._db.execute("SELECT COUNT(DISTINCT substr(at, 1, 10)) FROM equity").fetchone()
        return int(row[0])
