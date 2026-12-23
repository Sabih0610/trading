"""Paper broker: simulated spot fills at real public Binance prices, zero keys.

Market orders fill at the live book (ask for a buy, bid for a sale) plus the registry's
adverse slippage, and pay the registry fee in quote currency. A resting stop is checked
minute by minute against public 1m klines since it was last checked: the first minute
whose low reaches the stop fills at the stop, or at that minute's open if it gapped below.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from tb.execution.market_data import PublicMarketData
from tb.execution.models import (
    Balance,
    BrokerError,
    OrderKind,
    OrderRejected,
    OrderResult,
    OrderStatus,
    Side,
    SymbolRules,
    Ticker,
)
from tb.execution.state import StateStore

_BPS = Decimal("10000")
_KEY = "paper_broker"


def result_to_dict(result: OrderResult) -> dict[str, Any]:
    data = asdict(result)
    for key, value in data.items():
        if isinstance(value, Decimal):
            data[key] = str(value)
        elif isinstance(value, datetime):
            data[key] = value.isoformat()
    return data


def result_from_dict(data: dict[str, Any]) -> OrderResult:
    def dec(key: str) -> Decimal:
        return Decimal(data[key])

    return OrderResult(
        client_id=data["client_id"],
        symbol=data["symbol"],
        side=Side(data["side"]),
        kind=OrderKind(data["kind"]),
        status=OrderStatus(data["status"]),
        executed_qty=dec("executed_qty"),
        quote_qty=dec("quote_qty"),
        commission_base=dec("commission_base"),
        commission_quote=dec("commission_quote"),
        stop_price=None if data.get("stop_price") is None else dec("stop_price"),
        updated_at=None
        if data.get("updated_at") is None
        else datetime.fromisoformat(data["updated_at"]),
    )


class PaperBroker:
    """Local simulated account; its balances persist in the bot's state database."""

    name = "paper"

    def __init__(
        self,
        market: PublicMarketData,
        store: StateStore,
        *,
        fee_bps: dict[str, Decimal],
        slippage_bps: dict[str, Decimal],
        starting_quote: Decimal,
        quote_asset: str = "USDT",
    ) -> None:
        self.market = market
        self.store = store
        self.fee_bps = fee_bps
        self.slippage_bps = slippage_bps
        self.quote_asset = quote_asset
        state = store.get(_KEY)
        if state is None:
            state = {
                "balances": {quote_asset: {"free": str(starting_quote), "locked": "0"}},
                "orders": {},
            }
            store.put(_KEY, state)
        self._state: dict[str, Any] = state

    # ---- helpers ----------------------------------------------------------------------
    def _save(self) -> None:
        self.store.put(_KEY, self._state)

    def _bal(self, asset: str) -> tuple[Decimal, Decimal]:
        entry = self._state["balances"].get(asset, {"free": "0", "locked": "0"})
        return Decimal(entry["free"]), Decimal(entry["locked"])

    def _set(self, asset: str, free: Decimal, locked: Decimal) -> None:
        if free < 0 or locked < 0:
            raise BrokerError("paper balance would go negative")
        self._state["balances"][asset] = {"free": str(free), "locked": str(locked)}

    def _store_order(self, result: OrderResult, extra: dict[str, Any] | None = None) -> None:
        record = result_to_dict(result)
        if extra:
            record.update(extra)
        self._state["orders"][result.client_id] = record

    def _slip(self, symbol: str) -> Decimal:
        return self.slippage_bps.get(symbol, Decimal("10")) / _BPS

    def _fee(self, symbol: str) -> Decimal:
        return self.fee_bps.get(symbol, Decimal("10")) / _BPS

    # ---- Broker protocol --------------------------------------------------------------
    def server_time(self) -> datetime:
        return self.market.server_time()

    def rules(self, symbol: str) -> SymbolRules:
        return self.market.rules(symbol)

    def ticker(self, symbol: str) -> Ticker:
        return self.market.ticker(symbol)

    def balances(self) -> dict[str, Balance]:
        return {
            asset: Balance(asset, Decimal(v["free"]), Decimal(v["locked"]))
            for asset, v in self._state["balances"].items()
        }

    def _check_new(self, client_id: str) -> None:
        if client_id in self._state["orders"]:
            raise OrderRejected("duplicate client order id", code=-2010)

    def market_buy(self, symbol: str, quantity: Decimal, client_id: str) -> OrderResult:
        self._check_new(client_id)
        rules = self.rules(symbol)
        if quantity <= 0 or rules.floor_qty(quantity) != quantity or quantity < rules.min_qty:
            raise OrderRejected("quantity violates LOT_SIZE", code=-1013)
        price = self.ticker(symbol).ask * (1 + self._slip(symbol))
        quote = quantity * price
        if quote < rules.min_notional:
            raise OrderRejected("notional below minimum", code=-1013)
        fee = quote * self._fee(symbol)
        q_free, q_locked = self._bal(rules.quote_asset)
        if q_free < quote + fee:
            raise OrderRejected("insufficient balance", code=-2010)
        b_free, b_locked = self._bal(rules.base_asset)
        self._set(rules.quote_asset, q_free - quote - fee, q_locked)
        self._set(rules.base_asset, b_free + quantity, b_locked)
        result = OrderResult(
            client_id,
            symbol,
            Side.BUY,
            OrderKind.MARKET,
            OrderStatus.FILLED,
            quantity,
            quote,
            Decimal(0),
            fee,
            updated_at=datetime.now(UTC),
        )
        self._store_order(result)
        self._save()
        return result

    def _sell_proceeds(
        self, symbol: str, rules: SymbolRules, quantity: Decimal, raw_price: Decimal
    ) -> tuple[Decimal, Decimal]:
        price = raw_price * (1 - self._slip(symbol))
        quote = quantity * price
        return quote, quote * self._fee(symbol)

    def market_sell(self, symbol: str, quantity: Decimal, client_id: str) -> OrderResult:
        self._check_new(client_id)
        rules = self.rules(symbol)
        if quantity <= 0 or rules.floor_qty(quantity) != quantity:
            raise OrderRejected("quantity violates LOT_SIZE", code=-1013)
        b_free, b_locked = self._bal(rules.base_asset)
        if b_free < quantity:
            raise OrderRejected("insufficient balance (long-only: sell owned only)", code=-2010)
        quote, fee = self._sell_proceeds(symbol, rules, quantity, self.ticker(symbol).bid)
        q_free, q_locked = self._bal(rules.quote_asset)
        self._set(rules.base_asset, b_free - quantity, b_locked)
        self._set(rules.quote_asset, q_free + quote - fee, q_locked)
        result = OrderResult(
            client_id,
            symbol,
            Side.SELL,
            OrderKind.MARKET,
            OrderStatus.FILLED,
            quantity,
            quote,
            Decimal(0),
            fee,
            updated_at=datetime.now(UTC),
        )
        self._store_order(result)
        self._save()
        return result

    def place_stop(
        self,
        symbol: str,
        quantity: Decimal,
        stop_price: Decimal,
        limit_price: Decimal,
        client_id: str,
    ) -> OrderResult:
        self._check_new(client_id)
        rules = self.rules(symbol)
        if quantity <= 0 or rules.floor_qty(quantity) != quantity:
            raise OrderRejected("quantity violates LOT_SIZE", code=-1013)
        if not 0 < limit_price <= stop_price:
            raise OrderRejected("sale limit must be at or below the stop", code=-1013)
        if stop_price >= self.ticker(symbol).bid:
            raise OrderRejected("Stop price would trigger immediately.", code=-2010)
        b_free, b_locked = self._bal(rules.base_asset)
        if b_free < quantity:
            raise OrderRejected("insufficient balance (long-only: sell owned only)", code=-2010)
        self._set(rules.base_asset, b_free - quantity, b_locked + quantity)
        now = self.server_time()
        result = OrderResult(
            client_id,
            symbol,
            Side.SELL,
            OrderKind.STOP_LOSS_LIMIT,
            OrderStatus.NEW,
            Decimal(0),
            Decimal(0),
            Decimal(0),
            Decimal(0),
            stop_price=stop_price,
            updated_at=now,
        )
        self._store_order(
            result, {"orig_qty": str(quantity), "checked_until": _minute_floor(now).isoformat()}
        )
        self._save()
        return result

    def cancel(self, symbol: str, client_id: str) -> OrderResult | None:
        record = self._state["orders"].get(client_id)
        if record is None:
            return None
        result = result_from_dict(record)
        if not result.status.is_open:
            return result
        rules = self.rules(symbol)
        qty = Decimal(record["orig_qty"])
        b_free, b_locked = self._bal(rules.base_asset)
        self._set(rules.base_asset, b_free + qty, b_locked - qty)
        record["status"] = OrderStatus.CANCELED.value
        self._save()
        return result_from_dict(record)

    def get_order(self, symbol: str, client_id: str) -> OrderResult | None:
        record = self._state["orders"].get(client_id)
        return None if record is None else result_from_dict(record)

    def sync(self, now: datetime) -> None:
        """Fill any resting stop that public 1m prices reached since it was last checked."""
        changed = False
        for record in self._state["orders"].values():
            if record["kind"] != OrderKind.STOP_LOSS_LIMIT.value:
                continue
            if not OrderStatus(record["status"]).is_open:
                continue
            changed |= self._check_stop(record, now)
        if changed:
            self._save()

    def _check_stop(self, record: dict[str, Any], now: datetime) -> bool:
        symbol = record["symbol"]
        stop = Decimal(record["stop_price"])
        cursor = datetime.fromisoformat(record["checked_until"])
        moved = False
        while cursor + timedelta(minutes=1) <= now:
            bars = self.market.klines(symbol, "1m", limit=1000, start=cursor)
            closed = [b for b in bars if b.closed_at <= now and b.opened_at >= cursor]
            if not closed:
                break
            for bar in closed:
                if bar.low <= stop:
                    self._fill_stop(record, min(stop, bar.open), bar.closed_at)
                    return True
                cursor = bar.closed_at
                moved = True
            record["checked_until"] = cursor.isoformat()
            if len(bars) < 1000:
                break
        return moved

    def _fill_stop(self, record: dict[str, Any], raw_price: Decimal, at: datetime) -> None:
        symbol = record["symbol"]
        rules = self.rules(symbol)
        qty = Decimal(record["orig_qty"])
        quote, fee = self._sell_proceeds(symbol, rules, qty, raw_price)
        b_free, b_locked = self._bal(rules.base_asset)
        q_free, q_locked = self._bal(rules.quote_asset)
        self._set(rules.base_asset, b_free, b_locked - qty)
        self._set(rules.quote_asset, q_free + quote - fee, q_locked)
        record.update(
            status=OrderStatus.FILLED.value,
            executed_qty=str(qty),
            quote_qty=str(quote),
            commission_quote=str(fee),
            updated_at=at.isoformat(),
            checked_until=at.isoformat(),
        )


def _minute_floor(when: datetime) -> datetime:
    return when.replace(second=0, microsecond=0)
