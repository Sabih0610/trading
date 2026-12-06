"""How well is the bot doing? Pure scoring of closed trades and the equity curve (no I/O).

Used by `tb bot report` and the dashboard. The benchmark is the frozen 2024 informational result
of swing rotation trial 9 (P11p, D-0060). It is a reference point, not a promise.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from statistics import fmean, median, stdev
from typing import Any

# P11p informational 2024 result for the chosen cell (MASTER-2026-12 status; D-0060).
BACKTEST_MEAN_R = 0.13
BACKTEST_PROFIT_FACTOR = 1.93
BACKTEST_TRADES_PER_YEAR = 21
MIN_TRADES_TO_JUDGE = 20  # the registered threshold for a cell to be judged at all


@dataclass(frozen=True)
class Performance:
    trades: int
    wins: int
    losses: int
    win_rate: float | None
    net_pnl: Decimal
    return_pct: float | None
    mean_r: float | None
    median_r: float | None
    total_r: float
    avg_win_r: float | None
    avg_loss_r: float | None
    profit_factor: float | None
    mean_r_ci95: tuple[float, float] | None
    max_drawdown_pct: float
    avg_holding_days: float | None
    exit_reasons: dict[str, int] = field(default_factory=dict)
    per_symbol: dict[str, dict[str, Any]] = field(default_factory=dict)
    verdict: str = ""


def _days(trade: Mapping[str, Any]) -> float:
    entered = datetime.fromisoformat(str(trade["entered_at"]))
    exited = datetime.fromisoformat(str(trade["exited_at"]))
    return (exited - entered).total_seconds() / 86400


def max_drawdown_pct(equity: Iterable[Decimal]) -> float:
    """Largest fall from a running peak, in percent of that peak."""
    peak: Decimal | None = None
    worst = 0.0
    for value in equity:
        peak = value if peak is None or value > peak else peak
        if peak > 0:
            worst = max(worst, float((peak - value) / peak) * 100)
    return worst


def mean_ci95(values: Sequence[float]) -> tuple[float, float] | None:
    """Normal-approximation 95% interval for the mean; None below two observations."""
    if len(values) < 2:
        return None
    centre = fmean(values)
    half = 1.96 * stdev(values) / math.sqrt(len(values))
    return (centre - half, centre + half)


def _verdict(n: int, mean_r: float | None, ci: tuple[float, float] | None) -> str:
    if n == 0:
        return "No closed trades yet. The strategy trades about 1-2 times a month."
    if n < MIN_TRADES_TO_JUDGE or ci is None or mean_r is None:
        return (
            f"Too few trades to judge ({n} of at least {MIN_TRADES_TO_JUDGE}). "
            "Any result so far can be luck."
        )
    if ci[0] > 0:
        return f"Positive edge so far: mean {mean_r:+.2f} R, 95% range above zero."
    if ci[1] < 0:
        return (
            f"Losing so far: mean {mean_r:+.2f} R, 95% range below zero. Review before going live."
        )
    return f"No proven edge yet: mean {mean_r:+.2f} R, but the 95% range includes zero."


def score(
    trades: Sequence[Mapping[str, Any]],
    equity: Sequence[Decimal],
    *,
    starting_capital: Decimal | None = None,
) -> Performance:
    """Score closed trades (rows of the bot's ``trades`` table) and its equity snapshots."""
    r = [float(Decimal(str(t["r_multiple"]))) for t in trades]
    pnl = [Decimal(str(t["pnl"])) for t in trades]
    wins = [x for x in r if x > 0]
    losses = [x for x in r if x <= 0]
    gross_win = sum((p for p in pnl if p > 0), Decimal(0))
    gross_loss = -sum((p for p in pnl if p < 0), Decimal(0))
    net = sum(pnl, Decimal(0))
    ci = mean_ci95(r)
    mean_r = fmean(r) if r else None
    by_symbol: dict[str, list[float]] = defaultdict(list)
    pnl_symbol: dict[str, Decimal] = defaultdict(Decimal)
    for t, x, p in zip(trades, r, pnl, strict=True):
        by_symbol[str(t["symbol"])].append(x)
        pnl_symbol[str(t["symbol"])] += p
    start = starting_capital if starting_capital is not None else (equity[0] if equity else None)
    return Performance(
        trades=len(r),
        wins=len(wins),
        losses=len(losses),
        win_rate=len(wins) / len(r) if r else None,
        net_pnl=net,
        return_pct=float(net / start * 100) if start else None,
        mean_r=mean_r,
        median_r=median(r) if r else None,
        total_r=sum(r),
        avg_win_r=fmean(wins) if wins else None,
        avg_loss_r=fmean(losses) if losses else None,
        profit_factor=float(gross_win / gross_loss) if gross_loss > 0 else None,
        mean_r_ci95=ci,
        max_drawdown_pct=max_drawdown_pct(equity),
        avg_holding_days=fmean(_days(t) for t in trades) if trades else None,
        exit_reasons=dict(Counter(str(t["reason"]) for t in trades)),
        per_symbol={
            s: {"trades": len(xs), "mean_r": fmean(xs), "net_pnl": pnl_symbol[s]}
            for s, xs in sorted(by_symbol.items())
        },
        verdict=_verdict(len(r), mean_r, ci),
    )


def benchmark_comparison(perf: Performance, operating_days: int) -> dict[str, str]:
    """Live/paper versus the frozen 2024 backtest reference, in plain words."""
    expected_trades = BACKTEST_TRADES_PER_YEAR * operating_days / 365
    out = {
        "trade frequency": (
            f"{perf.trades} trades in {operating_days} days "
            f"(backtest pace: about {expected_trades:.1f})"
        ),
        "mean R": (
            "n/a"
            if perf.mean_r is None
            else f"{perf.mean_r:+.2f} R (backtest 2024: {BACKTEST_MEAN_R:+.2f} R)"
        ),
        "profit factor": (
            "n/a"
            if perf.profit_factor is None
            else f"{perf.profit_factor:.2f} (backtest 2024: {BACKTEST_PROFIT_FACTOR:.2f})"
        ),
    }
    return out
