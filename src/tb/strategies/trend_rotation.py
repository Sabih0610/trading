"""Crypto/gold trend rotation (D-0079 research rule R1, paper only per D-0080).

Once a week, at the Friday 00:00 UTC close (Thursday's daily bar):
- every crypto (BTC, ETH, SOL) whose close is above its 200-day average is "in trend";
- if any crypto is in trend, hold the in-trend ones in equal weights;
- otherwise hold gold (XAUT) if it is above its own 200-day average;
- otherwise hold cash.

Each position gets a stop 1.5 x ATR(14) below its entry, and the RiskManager sizes it (never
above its weight). Everything is sold at the next weekly decision, well inside the 10-day cap.
The averages use completed daily bars only, so a decision never sees a bar that has not closed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from itertools import pairwise

from tb.execution.market_data import Kline

STRATEGY_NAME = "trend_rotation"
CRYPTO = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
GOLD = "XAUTUSDT"
SYMBOLS = (*CRYPTO, GOLD)
SMA_DAYS = 200
ATR_DAYS = 14
STOP_ATR = Decimal("1.5")
DECISION_WEEKDAY = 4  # the close at Friday 00:00 UTC (Thursday's bar); a weekday for XAUT


@dataclass(frozen=True)
class AssetView:
    """What the rule needs about one asset at one completed daily close."""

    close: Decimal
    sma: Decimal
    atr: Decimal

    @property
    def in_trend(self) -> bool:
        return self.close > self.sma


def is_decision_close(day_close: datetime) -> bool:
    return day_close.weekday() == DECISION_WEEKDAY and day_close.hour == 0


def asset_view(daily: Sequence[Kline], day_close: datetime) -> AssetView | None:
    """The view at ``day_close``, from the 200 completed daily bars ending there.

    None (the asset is skipped, never guessed) when the bar closing at ``day_close`` is
    missing, there are fewer than 200 bars, or the 200 bars have a gap."""
    done = [k for k in daily if k.closed_at <= day_close]
    if len(done) < SMA_DAYS or done[-1].closed_at != day_close:
        return None
    window = done[-SMA_DAYS:]
    if any(b.opened_at != a.closed_at for a, b in pairwise(window)):
        return None
    sma = sum((k.close for k in window), Decimal(0)) / SMA_DAYS
    tail = window[-(ATR_DAYS + 1) :]
    ranges = [max(b.high, a.close) - min(b.low, a.close) for a, b in pairwise(tail)]
    atr = sum(ranges, Decimal(0)) / ATR_DAYS
    return AssetView(close=window[-1].close, sma=sma, atr=atr)


def targets(views: dict[str, AssetView | None]) -> dict[str, Decimal]:
    """Target weights (summing to at most 1) for the coming week; empty means cash."""
    trend = [s for s in CRYPTO if (v := views.get(s)) is not None and v.in_trend]
    if trend:
        return {s: Decimal(1) / len(trend) for s in trend}
    gold = views.get(GOLD)
    if gold is not None and gold.in_trend:
        return {GOLD: Decimal(1)}
    return {}


def stop_price(view: AssetView) -> Decimal:
    return view.close - STOP_ATR * view.atr
