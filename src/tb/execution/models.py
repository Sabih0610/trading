"""Broker-neutral order, balance and exchange-rule records for the trading bot."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum
from typing import Protocol


class BrokerError(RuntimeError):
    """A venue call failed; the engine retries or halts, it never guesses an outcome."""


class OrderRejected(BrokerError):
    """The venue refused the order (filters, balance, would-trigger-immediately, ...)."""

    def __init__(self, message: str, *, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderKind(StrEnum):
    MARKET = "MARKET"
    STOP_LOSS_LIMIT = "STOP_LOSS_LIMIT"


class OrderStatus(StrEnum):
    NEW = "NEW"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELED = "CANCELED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"

    @property
    def is_open(self) -> bool:
        return self in (OrderStatus.NEW, OrderStatus.PARTIALLY_FILLED)


@dataclass(frozen=True)
class SymbolRules:
    """Public spot filters needed to round orders; never sizing authority."""

    symbol: str
    base_asset: str
    quote_asset: str
    tick_size: Decimal
    step_size: Decimal
    min_qty: Decimal
    min_notional: Decimal

    def floor_qty(self, quantity: Decimal) -> Decimal:
        return floor_to(quantity, self.step_size)

    def floor_price(self, price: Decimal) -> Decimal:
        return floor_to(price, self.tick_size)


def floor_to(value: Decimal, step: Decimal) -> Decimal:
    """Round down to a whole multiple of ``step`` (never up, so never more than owned)."""
    if step <= 0:
        raise ValueError("step must be positive")
    if value <= 0:
        return Decimal(0)
    units = (value / step).to_integral_value(rounding=ROUND_DOWN)
    return (units * step).normalize()


@dataclass(frozen=True)
class Balance:
    asset: str
    free: Decimal
    locked: Decimal

    @property
    def total(self) -> Decimal:
        return self.free + self.locked


@dataclass(frozen=True)
class OrderResult:
    """What the venue reports about one order. Quantities are gross base units."""

    client_id: str
    symbol: str
    side: Side
    kind: OrderKind
    status: OrderStatus
    executed_qty: Decimal
    quote_qty: Decimal
    commission_base: Decimal
    commission_quote: Decimal
    stop_price: Decimal | None = None
    updated_at: datetime | None = None

    @property
    def avg_price(self) -> Decimal | None:
        if self.executed_qty <= 0:
            return None
        return self.quote_qty / self.executed_qty


@dataclass(frozen=True)
class Ticker:
    symbol: str
    bid: Decimal
    ask: Decimal

    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / 2


class Broker(Protocol):
    """Long-only spot venue. Implementations: PaperBroker, BinanceSpotBroker."""

    name: str

    def server_time(self) -> datetime: ...

    def rules(self, symbol: str) -> SymbolRules: ...

    def balances(self) -> dict[str, Balance]: ...

    def ticker(self, symbol: str) -> Ticker: ...

    def market_buy(self, symbol: str, quantity: Decimal, client_id: str) -> OrderResult: ...

    def market_sell(self, symbol: str, quantity: Decimal, client_id: str) -> OrderResult: ...

    def place_stop(
        self,
        symbol: str,
        quantity: Decimal,
        stop_price: Decimal,
        limit_price: Decimal,
        client_id: str,
    ) -> OrderResult: ...

    def cancel(self, symbol: str, client_id: str) -> OrderResult | None: ...

    def get_order(self, symbol: str, client_id: str) -> OrderResult | None: ...

    def sync(self, now: datetime) -> None: ...
