"""Reviewed Binance SPOT order adapter (owner direction D-0066, AGENTS.md section 1).

This is the only module allowed to send exchange orders. It talks to exactly two hosts:
Spot Testnet (default) and, only when the engine's go-live gate passed, the live spot API.
It can buy at market, sell owned inventory at market or with a resting stop-loss-limit,
cancel, and query. It has no code path for any other product, transfer or account change.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx

from tb.execution.market_data import LIVE_URL, TESTNET_URL, ms_to_utc, parse_rules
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

ORDER_PATH = "/api/v3/order"
_UNKNOWN_ORDER = -2013
_RECV_WINDOW_MS = 5000


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def _fmt(value: Decimal) -> str:
    return format(value.normalize(), "f")


class BinanceSpotBroker:
    """Signed spot REST client. ``live=True`` is set only by the engine's go-live gate."""

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        *,
        live: bool = False,
        client: httpx.Client | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not api_key or not api_secret:
            raise ValueError("API key and secret are required")
        self.base_url = LIVE_URL if live else TESTNET_URL
        self.name = "binance-live" if live else "binance-testnet"
        self._key = api_key
        self._secret = api_secret.encode()
        self._client = client or httpx.Client(timeout=timeout)
        self._offset_ms = 0
        self._rules: dict[str, SymbolRules] = {}

    # ---- transport --------------------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        signed: bool = False,
    ) -> Any:
        query = dict(params or {})
        headers = {}
        if signed:
            query["timestamp"] = int(time.time() * 1000) + self._offset_ms
            query["recvWindow"] = _RECV_WINDOW_MS
            encoded = urlencode(query)
            signature = hmac.new(self._secret, encoded.encode(), hashlib.sha256).hexdigest()
            encoded += "&signature=" + signature
            headers["X-MBX-APIKEY"] = self._key
        else:
            encoded = urlencode(query)
        url = self.base_url + path + ("?" + encoded if encoded else "")
        try:
            response = self._client.request(method, url, headers=headers)
        except httpx.HTTPError as exc:
            # Outcome unknown for an order: the engine re-queries by client id.
            raise BrokerError(f"{method} {path} failed: {type(exc).__name__}") from exc
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if response.status_code in (418, 429):
            raise BrokerError(f"rate limited (HTTP {response.status_code}); backing off")
        if response.status_code >= 500 or payload is None:
            raise BrokerError(f"{method} {path} HTTP {response.status_code}")
        if response.status_code >= 400:
            code = payload.get("code") if isinstance(payload, dict) else None
            message = payload.get("msg", "rejected") if isinstance(payload, dict) else "rejected"
            raise OrderRejected(str(message), code=code if isinstance(code, int) else None)
        return payload

    def sync_clock(self) -> int:
        """Measure the venue clock offset used for signed timestamps; returns it in ms."""
        before = int(time.time() * 1000)
        payload = self._request("GET", "/api/v3/time")
        after = int(time.time() * 1000)
        if not isinstance(payload, dict) or not isinstance(payload.get("serverTime"), int):
            raise BrokerError("malformed time")
        self._offset_ms = payload["serverTime"] - (before + after) // 2
        return self._offset_ms

    # ---- read ---------------------------------------------------------------------------
    def server_time(self) -> datetime:
        payload = self._request("GET", "/api/v3/time")
        if not isinstance(payload, dict):
            raise BrokerError("malformed time")
        return ms_to_utc(payload.get("serverTime"))

    def rules(self, symbol: str) -> SymbolRules:
        if symbol not in self._rules:
            info = self._request("GET", "/api/v3/exchangeInfo", {"symbol": symbol})
            self._rules[symbol] = parse_rules(info, symbol)
        return self._rules[symbol]

    def ticker(self, symbol: str) -> Ticker:
        payload = self._request("GET", "/api/v3/ticker/bookTicker", {"symbol": symbol})
        if not isinstance(payload, dict) or payload.get("symbol") != symbol:
            raise BrokerError("malformed bookTicker")
        bid, ask = _dec(payload["bidPrice"]), _dec(payload["askPrice"])
        if bid <= 0 or ask <= 0 or ask < bid:
            raise BrokerError("unusable book (empty or crossed)")
        return Ticker(symbol, bid, ask)

    def balances(self) -> dict[str, Balance]:
        payload = self._request("GET", "/api/v3/account", signed=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("balances"), list):
            raise BrokerError("malformed account")
        if payload.get("accountType") not in (None, "SPOT"):
            raise BrokerError("account is not a plain spot account")
        return {
            str(b["asset"]): Balance(str(b["asset"]), _dec(b["free"]), _dec(b["locked"]))
            for b in payload["balances"]
            if isinstance(b, dict)
        }

    # ---- orders -------------------------------------------------------------------------
    def _parse_order(self, payload: Any, *, fills_commission: bool = True) -> OrderResult:
        if not isinstance(payload, dict) or "clientOrderId" not in payload:
            raise BrokerError("malformed order response")
        symbol = str(payload["symbol"])
        base = self.rules(symbol).base_asset
        quote = self.rules(symbol).quote_asset
        commission_base = commission_quote = Decimal(0)
        if fills_commission:
            for fill in payload.get("fills", []) or []:
                amount = _dec(fill.get("commission", "0"))
                asset = fill.get("commissionAsset")
                if asset == base:
                    commission_base += amount
                elif asset == quote:
                    commission_quote += amount
                # A fee paid in a third asset (BNB) leaves base and quote amounts untouched.
        stop = payload.get("stopPrice")
        updated = payload.get("updateTime") or payload.get("transactTime")
        return OrderResult(
            client_id=str(payload["clientOrderId"]),
            symbol=symbol,
            side=Side(payload["side"]),
            kind=OrderKind(payload["type"]),
            status=OrderStatus(payload["status"]),
            executed_qty=_dec(payload.get("executedQty", "0")),
            quote_qty=_dec(payload.get("cummulativeQuoteQty", "0")),
            commission_base=commission_base,
            commission_quote=commission_quote,
            stop_price=_dec(stop) if stop not in (None, "0", "0.00000000") else None,
            updated_at=ms_to_utc(updated) if isinstance(updated, int) else datetime.now(UTC),
        )

    def _new_order(self, params: dict[str, Any]) -> OrderResult:
        return self._parse_order(self._request("POST", ORDER_PATH, params, signed=True))

    def market_buy(self, symbol: str, quantity: Decimal, client_id: str) -> OrderResult:
        return self._new_order(
            {
                "symbol": symbol,
                "side": Side.BUY.value,
                "type": OrderKind.MARKET.value,
                "quantity": _fmt(quantity),
                "newClientOrderId": client_id,
            }
        )

    def _require_owned(self, symbol: str, quantity: Decimal) -> None:
        base = self.rules(symbol).base_asset
        held = self.balances().get(base)
        if held is None or held.free < quantity:
            raise OrderRejected("long-only: cannot sell more than owned free inventory")

    def market_sell(self, symbol: str, quantity: Decimal, client_id: str) -> OrderResult:
        self._require_owned(symbol, quantity)
        return self._new_order(
            {
                "symbol": symbol,
                "side": Side.SELL.value,
                "type": OrderKind.MARKET.value,
                "quantity": _fmt(quantity),
                "newClientOrderId": client_id,
            }
        )

    def place_stop(
        self,
        symbol: str,
        quantity: Decimal,
        stop_price: Decimal,
        limit_price: Decimal,
        client_id: str,
    ) -> OrderResult:
        if not 0 < limit_price <= stop_price:
            raise OrderRejected("sale limit must be at or below the stop")
        self._require_owned(symbol, quantity)
        return self._new_order(
            {
                "symbol": symbol,
                "side": Side.SELL.value,
                "type": OrderKind.STOP_LOSS_LIMIT.value,
                "timeInForce": "GTC",
                "quantity": _fmt(quantity),
                "price": _fmt(limit_price),
                "stopPrice": _fmt(stop_price),
                "newClientOrderId": client_id,
            }
        )

    def cancel(self, symbol: str, client_id: str) -> OrderResult | None:
        try:
            payload = self._request(
                "DELETE",
                ORDER_PATH,
                {"symbol": symbol, "origClientOrderId": client_id},
                signed=True,
            )
        except OrderRejected as exc:
            if exc.code == _UNKNOWN_ORDER:
                return self.get_order(symbol, client_id)
            raise
        return self._parse_order(payload, fills_commission=False)

    def get_order(self, symbol: str, client_id: str) -> OrderResult | None:
        try:
            payload = self._request(
                "GET",
                ORDER_PATH,
                {"symbol": symbol, "origClientOrderId": client_id},
                signed=True,
            )
        except OrderRejected as exc:
            if exc.code == _UNKNOWN_ORDER:
                return None
            raise
        result = self._parse_order(payload, fills_commission=False)
        if result.executed_qty > 0:
            result = self._with_trade_commission(result, payload.get("orderId"))
        return result

    def _with_trade_commission(self, result: OrderResult, order_id: Any) -> OrderResult:
        if not isinstance(order_id, int):
            return result
        trades = self._request(
            "GET", "/api/v3/myTrades", {"symbol": result.symbol, "orderId": order_id}, signed=True
        )
        if not isinstance(trades, list):
            return result
        payload = {
            "clientOrderId": result.client_id,
            "symbol": result.symbol,
            "side": result.side.value,
            "type": result.kind.value,
            "status": result.status.value,
            "executedQty": str(result.executed_qty),
            "cummulativeQuoteQty": str(result.quote_qty),
            "stopPrice": None if result.stop_price is None else str(result.stop_price),
            "fills": trades,
        }
        return replace(self._parse_order(payload), updated_at=result.updated_at)

    def sync(self, now: datetime) -> None:
        """The venue matches resting stops itself; nothing to simulate."""
        return None
