"""Independent tests for the bot's adapter, market data, config gate and live signals."""

from __future__ import annotations

import ast
import hashlib
import hmac
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from pydantic import ValidationError

from tb.core.config import repo_root
from tb.execution.alerts import TelegramNotifier
from tb.execution.binance_spot import BinanceSpotBroker
from tb.execution.config import (
    GO_LIVE_ACKNOWLEDGEMENT,
    GoLiveRefused,
    LiveConfig,
    Mode,
    check_go_live,
    load_live_config,
)
from tb.execution.live_signals import LiveSwingFeatures, series_from_klines
from tb.execution.market_data import (
    Kline,
    PublicMarketData,
    parse_klines,
    parse_rules,
)
from tb.execution.models import BrokerError, OrderKind, OrderRejected, OrderStatus, floor_to
from tb.features.swing import SwingFeatures

INFO = {
    "symbols": [
        {
            "symbol": "BTCUSDT",
            "status": "TRADING",
            "baseAsset": "BTC",
            "quoteAsset": "USDT",
            "filters": [
                {"filterType": "PRICE_FILTER", "tickSize": "0.01"},
                {"filterType": "LOT_SIZE", "stepSize": "0.00001", "minQty": "0.00001"},
                {"filterType": "NOTIONAL", "minNotional": "5"},
            ],
        }
    ]
}
SECRET = "test-secret-not-real"


# ---------------------------------------------------------------- spot adapter
class Venue:
    """Mock Binance spot venue recording every request."""

    def __init__(self, btc_free: str = "1") -> None:
        self.requests: list[httpx.Request] = []
        self.btc_free = btc_free
        self.reject: tuple[int, dict] | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if self.reject and path == "/api/v3/order":
            return httpx.Response(self.reject[0], json=self.reject[1])
        if path == "/api/v3/time":
            return httpx.Response(200, json={"serverTime": 1_800_000_000_000})
        if path == "/api/v3/exchangeInfo":
            return httpx.Response(200, json=INFO)
        if path == "/api/v3/account":
            return httpx.Response(
                200,
                json={
                    "accountType": "SPOT",
                    "balances": [
                        {"asset": "BTC", "free": self.btc_free, "locked": "0"},
                        {"asset": "USDT", "free": "1000", "locked": "0"},
                    ],
                },
            )
        if path == "/api/v3/order" and request.method == "POST":
            q = dict(parse_qsl(request.url.query.decode()))
            return httpx.Response(
                200,
                json={
                    "symbol": q["symbol"],
                    "clientOrderId": q["newClientOrderId"],
                    "side": q["side"],
                    "type": q["type"],
                    "status": "FILLED" if q["type"] == "MARKET" else "NEW",
                    "executedQty": q["quantity"] if q["type"] == "MARKET" else "0",
                    "cummulativeQuoteQty": "100" if q["type"] == "MARKET" else "0",
                    "transactTime": 1_800_000_000_000,
                    "fills": [
                        {
                            "price": "100000",
                            "qty": q["quantity"],
                            "commission": "0.000001",
                            "commissionAsset": "BTC",
                        }
                    ]
                    if q["type"] == "MARKET"
                    else [],
                },
            )
        if path == "/api/v3/order" and request.method in ("GET", "DELETE"):
            return httpx.Response(400, json={"code": -2013, "msg": "Order does not exist."})
        return httpx.Response(404, json={"code": -1, "msg": "unexpected path"})


def _broker(venue: Venue, *, live: bool = False) -> BinanceSpotBroker:
    return BinanceSpotBroker(
        "key", SECRET, live=live, client=httpx.Client(transport=httpx.MockTransport(venue))
    )


def test_adapter_targets_testnet_by_default_and_live_only_on_request() -> None:
    venue = Venue()
    _broker(venue).server_time()
    _broker(venue, live=True).server_time()
    hosts = [r.url.host for r in venue.requests]
    assert hosts == ["testnet.binance.vision", "api.binance.com"]


def test_signed_requests_carry_a_valid_hmac_and_key_header() -> None:
    venue = Venue()
    result = _broker(venue).market_buy("BTCUSDT", Decimal("0.001"), "cid1")
    order = next(r for r in venue.requests if r.url.path == "/api/v3/order")
    assert order.method == "POST"
    assert order.headers["X-MBX-APIKEY"] == "key"
    query = order.url.query.decode()
    payload, signature = query.rsplit("&signature=", 1)
    expected = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    assert signature == expected
    params = dict(parse_qsl(payload))
    assert params["side"] == "BUY" and params["type"] == "MARKET" and params["quantity"] == "0.001"
    assert SECRET not in str(order.url)
    assert result.status is OrderStatus.FILLED
    assert result.commission_base == Decimal("0.000001")


def test_adapter_never_sells_more_than_owned_and_sends_nothing() -> None:
    venue = Venue(btc_free="0.0005")
    broker = _broker(venue)
    with pytest.raises(OrderRejected, match="long-only"):
        broker.market_sell("BTCUSDT", Decimal("0.001"), "s1")
    with pytest.raises(OrderRejected, match="long-only"):
        broker.place_stop("BTCUSDT", Decimal("0.001"), Decimal("90"), Decimal("89"), "s2")
    assert not [r for r in venue.requests if r.url.path == "/api/v3/order"]


def test_stop_order_is_a_gtc_stop_loss_limit_sale() -> None:
    venue = Venue()
    result = _broker(venue).place_stop(
        "BTCUSDT", Decimal("0.5"), Decimal("95000"), Decimal("94500"), "s1"
    )
    order = next(r for r in venue.requests if r.url.path == "/api/v3/order")
    params = dict(parse_qsl(order.url.query.decode()))
    assert params["side"] == "SELL" and params["type"] == "STOP_LOSS_LIMIT"
    assert params["timeInForce"] == "GTC" and params["stopPrice"] == "95000"
    assert params["price"] == "94500"
    assert result.kind is OrderKind.STOP_LOSS_LIMIT and result.status is OrderStatus.NEW
    with pytest.raises(OrderRejected):
        _broker(venue).place_stop("BTCUSDT", Decimal("0.5"), Decimal("95"), Decimal("96"), "s3")


def test_unknown_order_is_none_and_rejections_carry_the_code() -> None:
    venue = Venue()
    broker = _broker(venue)
    assert broker.get_order("BTCUSDT", "nope") is None
    venue.reject = (400, {"code": -2010, "msg": "Account has insufficient balance."})
    with pytest.raises(OrderRejected) as info:
        broker.market_buy("BTCUSDT", Decimal("1"), "b1")
    assert info.value.code == -2010


@pytest.mark.parametrize("status", [429, 418, 500, 503])
def test_throttling_and_outages_are_broker_errors_not_rejections(status: int) -> None:
    venue = Venue()
    venue.reject = (status, {"code": -1003, "msg": "slow down"})
    with pytest.raises(BrokerError) as info:
        _broker(venue).market_buy("BTCUSDT", Decimal("1"), "b1")
    assert not isinstance(info.value, OrderRejected)


def test_adapter_paths_are_only_the_reviewed_spot_set() -> None:
    source = (repo_root() / "src/tb/execution/binance_spot.py").read_text(encoding="utf-8")
    paths = {
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.startswith("/")
    }
    assert paths == {
        "/api/v3/order",
        "/api/v3/time",
        "/api/v3/exchangeInfo",
        "/api/v3/ticker/bookTicker",
        "/api/v3/account",
        "/api/v3/myTrades",
    }


def test_clock_offset_is_measured_from_the_venue() -> None:
    venue = Venue()
    offset = _broker(venue).sync_clock()
    assert isinstance(offset, int)


# ---------------------------------------------------------------- market data
def test_public_market_data_refuses_unknown_hosts() -> None:
    with pytest.raises(ValueError):
        PublicMarketData("https://evil.example.com")


def test_rules_parse_and_floor_never_rounds_up() -> None:
    rules = parse_rules(INFO, "BTCUSDT")
    assert rules.step_size == Decimal("0.00001") and rules.min_notional == Decimal("5")
    assert rules.floor_qty(Decimal("0.123456789")) == Decimal("0.12345")
    assert rules.floor_price(Decimal("95123.4567")) == Decimal("95123.45")
    assert floor_to(Decimal("-1"), Decimal("0.1")) == 0
    with pytest.raises(BrokerError):
        parse_rules(INFO, "ETHUSDT")
    halted = json.loads(json.dumps(INFO))
    halted["symbols"][0]["status"] = "BREAK"
    with pytest.raises(BrokerError):
        parse_rules(halted, "BTCUSDT")


def test_klines_reject_incoherent_and_unordered_rows() -> None:
    t0 = 1_798_761_600_000
    good = [[t0, "10", "11", "9", "10.5"], [t0 + 86_400_000, "10.5", "12", "10", "11"]]
    assert len(parse_klines(good, "1d")) == 2
    with pytest.raises(BrokerError):
        parse_klines([[t0, "10", "9", "11", "10"]], "1d")  # high below low
    with pytest.raises(BrokerError):
        parse_klines(list(reversed(good)), "1d")
    with pytest.raises(BrokerError):
        parse_klines([[t0, "NaN", "11", "9", "10"]], "1d")


# ---------------------------------------------------------------- config / go-live
def test_shipped_config_is_paper_with_live_disabled() -> None:
    config = load_live_config()
    assert config.mode is Mode.PAPER and config.live_trading_enabled is False
    assert config.strategy.trial().index == 9
    assert (
        config.strategy.trial().trigger == "pullback" and config.strategy.trial().param == "sma20"
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"min_paper_days_before_live": 29},
        {"state_dir": "data/live"},
        {"state_dir": "C:/elsewhere"},
        {"state_dir": "../outside"},
        {"symbols": ["DOGEUSDT"]},
        {"symbols": ["BTCUSDT", "BTCUSDT"]},
        {"capital_cap_usdt": "0"},
        {"strategy": {"name": "swing_rotation", "trial_index": 99}},
        {"unknown_key": 1},
    ],
)
def test_config_rejects_unsafe_values(bad: dict) -> None:
    with pytest.raises(ValidationError):
        LiveConfig(**bad)


def _signed(root: Path, **overrides: object) -> None:
    payload = {
        "owner": "Owner",
        "signed_on": "2027-01-10",
        "capital_cap_usdt": "500",
        "acknowledgement": GO_LIVE_ACKNOWLEDGEMENT,
        **overrides,
    }
    (root / "live").mkdir(parents=True, exist_ok=True)
    (root / "live" / "GO-LIVE.json").write_text(json.dumps(payload), encoding="utf-8")


def test_go_live_gate_requires_every_condition(tmp_path: Path) -> None:
    live = LiveConfig(mode=Mode.LIVE, live_trading_enabled=True, capital_cap_usdt=Decimal("500"))
    ok = {"state_root": tmp_path, "evidence_days": 30, "has_live_keys": True}
    with pytest.raises(GoLiveRefused, match="go-live file"):
        check_go_live(live, **ok)
    _signed(tmp_path)
    check_go_live(live, **ok)  # every condition met
    with pytest.raises(GoLiveRefused, match="live_trading_enabled"):
        check_go_live(live.model_copy(update={"live_trading_enabled": False}), **ok)
    with pytest.raises(GoLiveRefused, match="BINANCE_API_KEY"):
        check_go_live(live, **{**ok, "has_live_keys": False})
    with pytest.raises(GoLiveRefused, match="29 paper"):
        check_go_live(live, **{**ok, "evidence_days": 29})
    with pytest.raises(GoLiveRefused, match="exceeds"):
        check_go_live(live.model_copy(update={"capital_cap_usdt": Decimal("501")}), **ok)
    _signed(tmp_path, acknowledgement="yes")
    with pytest.raises(GoLiveRefused, match="acknowledgement"):
        check_go_live(live, **ok)
    _signed(tmp_path, owner=" ")
    with pytest.raises(GoLiveRefused, match="owner"):
        check_go_live(live, **ok)
    # paper and testnet never consult the gate
    check_go_live(LiveConfig(mode=Mode.TESTNET), **{**ok, "has_live_keys": False})


# ---------------------------------------------------------------- live signals
def _daily(start: datetime, n: int, base: float = 100.0) -> list[Kline]:
    out = []
    for i in range(n):
        price = Decimal(str(round(base + 10 * __import__("math").sin(i / 7) + i * 0.1, 4)))
        opened = start + timedelta(days=i)
        out.append(
            Kline(
                opened,
                opened + timedelta(days=1),
                price,
                price * Decimal("1.02"),
                price * Decimal("0.98"),
                price * Decimal("1.005"),
            )
        )
    return out


def test_live_features_match_research_arithmetic_exactly_before_2025() -> None:
    bars = _daily(datetime(2023, 1, 2, tzinfo=UTC), 120)
    research, live = SwingFeatures(timedelta(days=1)), LiveSwingFeatures(timedelta(days=1))
    for k in bars:
        bar = {
            "timestamp_utc": k.opened_at,
            "bar_end_utc": k.closed_at,
            "complete": True,
            "open": k.open,
            "high": k.high,
            "low": k.low,
            "close": k.close,
        }
        assert research.update(dict(bar)) == live.update(dict(bar))


def test_research_features_still_refuse_the_2025_holdout() -> None:
    k = _daily(datetime(2025, 1, 1, tzinfo=UTC), 1)[0]
    bar = {
        "timestamp_utc": k.opened_at,
        "bar_end_utc": k.closed_at,
        "complete": True,
        "open": k.open,
        "high": k.high,
        "low": k.low,
        "close": k.close,
    }
    with pytest.raises(ValueError, match="pre-holdout"):
        SwingFeatures(timedelta(days=1)).update(dict(bar))
    assert LiveSwingFeatures(timedelta(days=1)).update(dict(bar))["timestamp_utc"] == k.opened_at


def test_live_series_never_uses_the_unfinished_bar() -> None:
    bars = _daily(datetime(2026, 6, 1, tzinfo=UTC), 60)
    now = bars[-1].opened_at + timedelta(hours=5)  # last daily bar still in progress
    series = series_from_klines("BTCUSDT", bars, [], now=now)
    assert series.daily[-1].closed_at <= now
    assert series.daily[-1].opened_at == bars[-2].opened_at
    assert all(low.confirmed_at <= now for low in series.swing_lows)
    assert bars[-1].opened_at not in series.atr14


def test_only_the_live_signal_module_lifts_the_holdout() -> None:
    offenders = []
    for path in (repo_root() / "src").rglob("*.py"):
        rel = path.relative_to(repo_root()).as_posix()
        if rel in {"src/tb/features/swing.py", "src/tb/execution/live_signals.py"}:
            continue
        text = path.read_text(encoding="utf-8")
        if "LiveSwingFeatures" in text or re.search(r"_holdout\b.*=\s*None", text):
            offenders.append(rel)
    assert offenders == []


def test_execution_package_never_touches_research_data_loaders() -> None:
    banned = {"tb.research.registry", "tb.silver.swing_source", "tb.core.holdout"}
    for path in (repo_root() / "src/tb/execution").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in banned:
                pytest.fail(f"{path.name} imports {node.module}")
            if isinstance(node, ast.ImportFrom) and node.module == "tb.research.swing_data":
                assert [a.name for a in node.names] == ["SwingSeries"], path.name


# ---------------------------------------------------------------- alerts
def test_telegram_failure_never_raises_or_logs_the_token(caplog) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    notifier = TelegramNotifier(
        "123:SECRET-TOKEN", "42", client=httpx.Client(transport=httpx.MockTransport(boom))
    )
    with caplog.at_level(logging.INFO):
        notifier.send("entry filled")
    assert "SECRET-TOKEN" not in caplog.text
    assert urlsplit("https://api.telegram.org").hostname == "api.telegram.org"


# ---------------------------------------------------------------- dashboard reader
def test_dashboard_reads_bot_state_read_only(tmp_path: Path) -> None:
    import sqlite3

    from tb.dashboard.live_bot import read_bot_state
    from tb.execution.state import StateStore

    store = StateStore(tmp_path / "state.sqlite")
    store.put("engine", {"cash": "990.5", "position": None})
    store.record_equity(
        datetime(2026, 12, 7, tzinfo=UTC), Decimal("990.5"), Decimal("990.5"), Decimal(0)
    )
    store.event(datetime(2026, 12, 7, tzinfo=UTC), "daily_decision", {"chosen": None})
    store.close()
    data = read_bot_state(tmp_path / "state.sqlite")
    assert data["engine"]["cash"] == "990.5" and data["days"] == 1
    assert data["events"][0]["kind"] == "daily_decision"
    uri = (tmp_path / "state.sqlite").resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn, pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM kv")


# ---------------------------------------------------------------- extra paper accounts
def test_shipped_breakout_account_is_paper_only_with_its_own_state() -> None:
    config = load_live_config()
    acct = config.for_account("breakout20")
    assert acct.strategy.trial().trigger == "breakout" and acct.strategy.trial().param == "20"
    assert acct.state_path(Path("R")) == Path("R") / "work/live" / "paper-breakout20"
    assert config.state_path(Path("R")) == Path("R") / "work/live" / "paper"
    assert config.for_account(None) is config
    with pytest.raises(ValueError, match="unknown paper account"):
        config.for_account("nope")
    with pytest.raises(ValueError, match="paper-only"):
        config.model_copy(update={"mode": Mode.TESTNET}).for_account("breakout20")


@pytest.mark.parametrize(
    "accounts",
    [
        [{"name": "a", "trial_index": 0}, {"name": "a", "trial_index": 1}],
        [{"name": "Bad Name", "trial_index": 0}],
        [{"name": "x", "trial_index": 99}],
    ],
)
def test_paper_accounts_reject_bad_entries(accounts: list) -> None:
    with pytest.raises(ValidationError):
        LiveConfig(paper_accounts=accounts)


def test_live_or_testnet_config_cannot_claim_an_extra_account() -> None:
    with pytest.raises(ValidationError):
        LiveConfig(mode=Mode.LIVE, account="breakout20")
