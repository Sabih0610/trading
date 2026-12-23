"""Public, key-free Binance spot market data for live decisions and paper fills.

Only public read endpoints are used (time, exchangeInfo, klines, bookTicker). Nothing here can
place an order. Responses are validated before use; a malformed payload raises BrokerError.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from typing import Any

import httpx

from tb.execution.models import BrokerError, SymbolRules, Ticker

MAINNET_DATA_URL = "https://data-api.binance.vision"
TESTNET_URL = "https://testnet.binance.vision"
LIVE_URL = "https://api.binance.com"
ALLOWED_BASE_URLS = frozenset({MAINNET_DATA_URL, TESTNET_URL, LIVE_URL})
_INTERVALS = {"1m": timedelta(minutes=1), "1d": timedelta(days=1), "1w": timedelta(weeks=1)}


@dataclass(frozen=True)
class Kline:
    """One venue kline; ``closed_at`` is the exclusive end (open + interval)."""

    opened_at: datetime
    closed_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Decimal(0)  # base-asset volume; 0 when the row has none


def _dec(value: Any, name: str) -> Decimal:
    try:
        out = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise BrokerError(f"malformed {name}: {value!r}") from exc
    if not out.is_finite():
        raise BrokerError(f"non-finite {name}")
    return out


def ms_to_utc(ms: Any) -> datetime:
    if not isinstance(ms, int) or isinstance(ms, bool):
        raise BrokerError("malformed millisecond timestamp")
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def utc_to_ms(when: datetime) -> int:
    if when.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return int(when.timestamp() * 1000)


def parse_rules(info: Any, symbol: str) -> SymbolRules:
    """Extract PRICE_FILTER, LOT_SIZE and (MIN_)NOTIONAL from one exchangeInfo payload."""
    if not isinstance(info, dict) or not isinstance(info.get("symbols"), list):
        raise BrokerError("malformed exchangeInfo")
    for entry in info["symbols"]:
        if not isinstance(entry, dict) or entry.get("symbol") != symbol:
            continue
        if entry.get("status") != "TRADING":
            raise BrokerError(f"{symbol} is not trading on this venue")
        filters = {f.get("filterType"): f for f in entry.get("filters", []) if isinstance(f, dict)}
        try:
            price, lot = filters["PRICE_FILTER"], filters["LOT_SIZE"]
        except KeyError as exc:
            raise BrokerError(f"{symbol} filters missing") from exc
        notional = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
        return SymbolRules(
            symbol=symbol,
            base_asset=str(entry["baseAsset"]),
            quote_asset=str(entry["quoteAsset"]),
            tick_size=_dec(price["tickSize"], "tickSize"),
            step_size=_dec(lot["stepSize"], "stepSize"),
            min_qty=_dec(lot["minQty"], "minQty"),
            min_notional=_dec(notional.get("minNotional", "0"), "minNotional"),
        )
    raise BrokerError(f"{symbol} not listed on this venue")


def parse_klines(payload: Any, interval: str) -> list[Kline]:
    if interval not in _INTERVALS:
        raise ValueError("unsupported interval")
    if not isinstance(payload, list):
        raise BrokerError("malformed klines")
    out: list[Kline] = []
    for row in payload:
        if not isinstance(row, list) or len(row) < 5:
            raise BrokerError("malformed kline row")
        opened = ms_to_utc(row[0])
        o, h, low, c = (_dec(row[i], "price") for i in (1, 2, 3, 4))
        if min(o, h, low, c) <= 0 or h < max(o, low, c) or low > min(o, h, c):
            raise BrokerError("incoherent kline prices")
        volume = _dec(row[5], "volume") if len(row) > 5 else Decimal(0)
        if volume < 0:
            raise BrokerError("negative kline volume")
        out.append(Kline(opened, opened + _INTERVALS[interval], o, h, low, c, volume))
    for before, after in pairwise(out):
        if after.opened_at <= before.opened_at:
            raise BrokerError("klines out of order")
    return out


class PublicMarketData:
    """Key-free public reads from one allowed Binance spot base URL."""

    def __init__(
        self,
        base_url: str = MAINNET_DATA_URL,
        *,
        client: httpx.Client | None = None,
        timeout: float = 10.0,
    ) -> None:
        if base_url not in ALLOWED_BASE_URLS:
            raise ValueError("market data base URL is not an allowed Binance spot host")
        self.base_url = base_url
        self._client = client or httpx.Client(timeout=timeout)
        self._rules: dict[str, SymbolRules] = {}

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = self._client.get(self.base_url + path, params=params)
        except httpx.HTTPError as exc:
            raise BrokerError(f"public request failed: {type(exc).__name__}") from exc
        if response.status_code != 200:
            raise BrokerError(f"public request HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise BrokerError("public response is not JSON") from exc

    def server_time(self) -> datetime:
        payload = self._get("/api/v3/time")
        if not isinstance(payload, dict):
            raise BrokerError("malformed time")
        return ms_to_utc(payload.get("serverTime"))

    def rules(self, symbol: str) -> SymbolRules:
        if symbol not in self._rules:
            self._rules[symbol] = parse_rules(
                self._get("/api/v3/exchangeInfo", {"symbol": symbol}), symbol
            )
        return self._rules[symbol]

    def klines(
        self,
        symbol: str,
        interval: str,
        *,
        limit: int = 1000,
        start: datetime | None = None,
    ) -> list[Kline]:
        params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": limit}
        if start is not None:
            params["startTime"] = utc_to_ms(start)
        return parse_klines(self._get("/api/v3/klines", params), interval)

    def ticker(self, symbol: str) -> Ticker:
        payload = self._get("/api/v3/ticker/bookTicker", {"symbol": symbol})
        if not isinstance(payload, dict) or payload.get("symbol") != symbol:
            raise BrokerError("malformed bookTicker")
        bid, ask = _dec(payload["bidPrice"], "bid"), _dec(payload["askPrice"], "ask")
        if bid <= 0 or ask <= 0 or ask < bid:
            raise BrokerError("unusable book (empty or crossed)")
        return Ticker(symbol, bid, ask)
