"""Live swing-rotation signals from public daily/weekly klines, in memory only.

The research loader refuses 2025+ rows to protect the final holdout. Live trading has to
decide on today's prices, so this module (owner direction D-0067) feeds completed live
klines through the same SwingFeatures arithmetic and the same frozen signal table as the
backtest. Nothing here reads or writes the research data root, and the live rows are never
used to tune or evaluate research.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import ClassVar

from tb.execution.market_data import Kline
from tb.features.swing import SwingFeatures
from tb.research.swing_data import SwingSeries
from tb.strategies.signals import CompletedBar, ConfirmedSwingLow
from tb.strategies.swing_rotation import DAILY_TAIL, DaySignals, build_signal_table

_SIGNAL_BARS = DAILY_TAIL + 40  # bars kept for the signal table; ATR uses the full history
VOLUME_MULTIPLE = Decimal("1.5")  # V20 (D-0074): breakout day volume > 1.5 x prior 20-day mean
VOLUME_DAYS = 20
_VOLUME_GATED = ("breakout", "20")


class LiveSwingFeatures(SwingFeatures):
    """Identical arithmetic; no holdout refusal, because these rows exist only in memory."""

    _holdout: ClassVar[datetime | None] = None


def _bar(label: str, timeframe: str, k: Kline) -> CompletedBar:
    return CompletedBar(
        symbol=label,
        timeframe=timeframe,  # type: ignore[arg-type]
        opened_at=k.opened_at,
        closed_at=k.closed_at,
        open=k.open,
        high=k.high,
        low=k.low,
        close=k.close,
        complete=True,
    )


def series_from_klines(
    label: str, daily: Sequence[Kline], weekly: Sequence[Kline], *, now: datetime
) -> SwingSeries:
    """Use only klines whose window has fully closed by ``now`` (venue clock)."""
    done_daily = [k for k in daily if k.closed_at <= now]
    done_weekly = [k for k in weekly if k.closed_at <= now]
    features = LiveSwingFeatures(timedelta(days=1))
    atr: dict[datetime, Decimal] = {}
    lows: list[ConfirmedSwingLow] = []
    for k in done_daily:
        out = features.update(
            {
                "timestamp_utc": k.opened_at,
                "bar_end_utc": k.closed_at,
                "complete": True,
                "open": k.open,
                "high": k.high,
                "low": k.low,
                "close": k.close,
            }
        )
        if out["atr14"] is not None and out["atr14"] > 0:
            atr[k.opened_at] = Decimal(str(out["atr14"]))
        if out["confirmed_swing_low"] is not None:
            lows.append(
                ConfirmedSwingLow(
                    label,
                    Decimal(str(out["confirmed_swing_low"])),
                    out["confirmed_swing_low_bar_utc"],
                    out["swing_low_confirmed_at"],
                )
            )
    return SwingSeries(
        label=label,
        daily=tuple(_bar(label, "1d", k) for k in done_daily[-_SIGNAL_BARS:]),
        weekly=tuple(_bar(label, "1w", k) for k in done_weekly),
        atr14=atr,
        swing_lows=tuple(lows),
    )


def signals_at(series: SwingSeries, day_close: datetime) -> DaySignals | None:
    """The frozen backtest signal table, evaluated at one completed daily close."""
    return build_signal_table(series).get(day_close)


def volume_confirmed(daily: Sequence[Kline], day_close: datetime) -> bool:
    """True when the day closing at ``day_close`` traded more than 1.5x the mean volume of the
    20 days before it. Same rule as the research (patterns-volume-2026-12); a missing day, a
    gap in the 20 prior days or a zero volume means not confirmed, never a guess."""
    idx = next((i for i, k in enumerate(daily) if k.closed_at == day_close), None)
    if idx is None or idx < VOLUME_DAYS:
        return False
    window = daily[idx - VOLUME_DAYS : idx + 1]
    if any(b.opened_at != a.closed_at for a, b in pairwise(window)):
        return False
    today, prior = window[-1].volume, [k.volume for k in window[:-1]]
    if today <= 0:
        return False
    return today > VOLUME_MULTIPLE * (sum(prior, Decimal(0)) / VOLUME_DAYS)


def with_volume_gate(sig: DaySignals, confirmed: bool) -> DaySignals:
    """Drop the 20-day breakout trigger unless its day's volume was confirmed."""
    if confirmed or _VOLUME_GATED not in sig.fires:
        return sig
    return replace(sig, fires=sig.fires - {_VOLUME_GATED})
