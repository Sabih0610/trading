"""Independent scenario tests for the trading bot engine (paper broker + injected signals).

Signals are injected so each test controls exactly when the frozen strategy fires; the
engine, PaperBroker, RiskManager, circuit breaker and state store are the real code.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

import tb.execution.engine as engine_mod
from tb.execution.config import LiveConfig
from tb.execution.engine import KILL_FILE, TradingEngine
from tb.execution.market_data import Kline
from tb.execution.models import BrokerError, OrderStatus, Side, SymbolRules, Ticker
from tb.execution.paper import PaperBroker
from tb.execution.state import StateStore
from tb.research.swing_data import SwingSeries
from tb.risk.config import load_policy_bundle
from tb.strategies.swing_rotation import DaySignals

MONDAY = datetime(2026, 12, 7, tzinfo=UTC)
FIRE = frozenset({("pullback", "sma20")})


class FakeMarket:
    """Deterministic stand-in for PublicMarketData (no network)."""

    def __init__(self, now: datetime) -> None:
        self.now = now
        self.prices: dict[str, Decimal] = {
            "BTCUSDT": Decimal("100"),
            "ETHUSDT": Decimal("50"),
            "SOLUSDT": Decimal("20"),
            "XAUTUSDT": Decimal("3000"),
        }
        self.minutes: dict[str, list[Kline]] = defaultdict(list)
        self.daily: dict[str, list[Kline]] = defaultdict(list)

    def server_time(self) -> datetime:
        return self.now

    def rules(self, symbol: str) -> SymbolRules:
        return SymbolRules(
            symbol,
            symbol.removesuffix("USDT"),
            "USDT",
            Decimal("0.01"),
            Decimal("0.00001"),
            Decimal("0.00001"),
            Decimal("5"),
        )

    def ticker(self, symbol: str) -> Ticker:
        p = self.prices[symbol]
        return Ticker(symbol, p * Decimal("0.9999"), p * Decimal("1.0001"))

    def klines(self, symbol, interval, limit=1000, start=None):
        if interval == "1d":
            return self.daily[symbol][-limit:]
        if interval == "1m":
            rows = [k for k in self.minutes[symbol] if start is None or k.opened_at >= start]
            return rows[:limit]
        return []

    def minute(self, symbol: str, at: datetime, o: str, h: str, low: str, c: str) -> None:
        self.minutes[symbol].append(
            Kline(at, at + timedelta(minutes=1), Decimal(o), Decimal(h), Decimal(low), Decimal(c))
        )


class Harness:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch, **config: object) -> None:
        self.tmp = tmp
        self.market = FakeMarket(MONDAY + timedelta(minutes=2))
        self.signals: dict[tuple[str, datetime], DaySignals] = {}
        self.config = LiveConfig(**config)  # type: ignore[arg-type]
        self.bundle = load_policy_bundle()
        monkeypatch.setattr(
            engine_mod,
            "series_from_klines",
            lambda label, daily, weekly, now: SwingSeries(label, (), (), {}, ()),
        )
        monkeypatch.setattr(
            engine_mod, "signals_at", lambda series, close: self.signals.get((series.label, close))
        )
        self.store = StateStore(tmp / "state.sqlite")
        self.broker = self._broker()
        self.engine = self._engine()

    def _broker(self) -> PaperBroker:
        fees = {s: Decimal("10") for s in self.market.prices}
        slips = {s: Decimal("3") for s in self.market.prices}
        return PaperBroker(
            self.market,  # type: ignore[arg-type]
            self.store,
            fee_bps=fees,
            slippage_bps=slips,
            starting_quote=Decimal("1000"),
        )

    def _engine(self, broker: object | None = None) -> TradingEngine:
        return TradingEngine(
            self.config,
            broker or self.broker,  # type: ignore[arg-type]
            self.market,  # type: ignore[arg-type]
            self.store,
            self.bundle,
            state_dir=self.tmp,
        )

    def restart(self) -> None:
        """Simulate a process restart: new objects over the same database."""
        self.broker = self._broker()
        self.engine = self._engine()

    def fire(self, symbol: str, close: datetime, *, price: str | None = None, trend: bool = True):
        px = Decimal(price) if price else self.market.prices[symbol]
        self.signals[(symbol, close)] = DaySignals(
            trend=trend,
            momentum=Decimal("0.2"),
            fires=FIRE,
            close=px,
            atr14=px * Decimal("0.03"),
        )

    def hold(self, symbol: str, close: datetime, *, trend: bool = True) -> None:
        px = self.market.prices[symbol]
        self.signals[(symbol, close)] = DaySignals(
            trend, Decimal("0.1"), frozenset(), px, px * Decimal("0.03")
        )

    def tick(self, at: datetime) -> None:
        self.market.now = at
        self.engine.tick(at)

    def kinds(self) -> list[str]:
        return [e["kind"] for e in reversed(self.store.events(500))]

    def orders(self) -> list[dict]:
        return list(self.store.get("paper_broker")["orders"].values())


@pytest.fixture
def h(tmp_path, monkeypatch) -> Harness:
    return Harness(tmp_path, monkeypatch)


def test_entry_is_risk_sized_and_protected_by_a_resting_stop(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    pos = h.engine.state.position
    assert pos is not None and pos.symbol == "BTCUSDT"
    # planned stop = close - 1.5 ATR = 100 - 4.5
    assert pos.stop == Decimal("95.5")
    # all-in planned loss to the stop never exceeds 0.5% of the 1000 USDT bot equity
    assert pos.risk_amount <= Decimal("5.0000001")
    assert pos.risk_amount > Decimal("4")
    stops = [o for o in h.orders() if o["kind"] == "STOP_LOSS_LIMIT"]
    assert len(stops) == 1 and stops[0]["status"] == "NEW"
    assert Decimal(stops[0]["orig_qty"]) == pos.quantity
    assert h.engine.state.cash == Decimal("1000") - pos.cash_out


def test_tick_is_idempotent_and_survives_restart_without_double_buying(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    h.tick(MONDAY + timedelta(minutes=3))
    h.restart()
    h.tick(MONDAY + timedelta(minutes=4))
    buys = [o for o in h.orders() if o["side"] == Side.BUY.value]
    assert len(buys) == 1


def test_timeout_after_the_venue_filled_is_recovered_exactly_once(h: Harness) -> None:
    class TimeoutAfterFill:
        def __init__(self, inner: PaperBroker) -> None:
            self.inner = inner
            self.name = "flaky"

        def __getattr__(self, item):
            return getattr(self.inner, item)

        def market_buy(self, symbol, quantity, client_id):
            self.inner.market_buy(symbol, quantity, client_id)
            raise BrokerError("read timeout")

    h.fire("BTCUSDT", MONDAY)
    h.engine = h._engine(TimeoutAfterFill(h.broker))
    with pytest.raises(BrokerError):
        h.tick(MONDAY + timedelta(minutes=2))
    assert h.engine.state.pending is not None and h.engine.state.position is None
    h.restart()
    h.tick(MONDAY + timedelta(minutes=3))
    h.tick(MONDAY + timedelta(minutes=4))
    assert h.engine.state.position is not None
    assert h.engine.state.pending is None
    assert len([o for o in h.orders() if o["side"] == "BUY"]) == 1
    assert len([o for o in h.orders() if o["kind"] == "STOP_LOSS_LIMIT"]) == 1
    decisions = [e for e in h.store.events(50) if e["kind"] == "daily_decision"]
    assert decisions[0]["detail"]["skipped"] == "position_open"  # the engine's own guard


def test_order_that_never_reached_the_venue_is_cleared_after_grace(h: Harness) -> None:
    class DownBeforeSend:
        def __init__(self, inner: PaperBroker) -> None:
            self.inner = inner
            self.name = "down"

        def __getattr__(self, item):
            return getattr(self.inner, item)

        def market_buy(self, symbol, quantity, client_id):
            raise BrokerError("connect timeout")

    h.fire("BTCUSDT", MONDAY)
    h.engine = h._engine(DownBeforeSend(h.broker))
    with pytest.raises(BrokerError):
        h.tick(MONDAY + timedelta(minutes=2))
    h.restart()
    h.tick(MONDAY + timedelta(minutes=3))  # within grace: outcome unknown, do nothing
    assert h.engine.state.pending is not None
    assert [o for o in h.orders() if o["side"] == "BUY"] == []
    h.tick(MONDAY + timedelta(minutes=6))  # grace over: cleared, then the decision is retried
    assert "order_never_reached_venue" in h.kinds()
    assert len([o for o in h.orders() if o["side"] == "BUY"]) == 1


def test_stop_fill_books_a_loss_near_minus_one_r(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    h.market.minute("BTCUSDT", MONDAY + timedelta(minutes=5), "99", "99", "95", "95.2")
    h.market.prices["BTCUSDT"] = Decimal("95.2")
    h.tick(MONDAY + timedelta(minutes=10))
    assert h.engine.state.position is None
    trade = h.store.trades()[-1]
    assert trade["reason"] == "stop"
    assert Decimal("-1.1") < Decimal(trade["r_multiple"]) < Decimal("-0.9")


def test_gap_through_the_stop_fills_at_the_open_not_the_stop(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    h.market.minute("BTCUSDT", MONDAY + timedelta(minutes=5), "90", "90", "89", "89.5")
    h.market.prices["BTCUSDT"] = Decimal("89.5")
    h.tick(MONDAY + timedelta(minutes=10))
    trade = h.store.trades()[-1]
    assert Decimal(trade["exit_price"]) < Decimal("90")
    assert Decimal(trade["r_multiple"]) < Decimal("-2")  # gap risk is reported honestly


def test_position_is_closed_by_the_ten_day_cap(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    entry_at = MONDAY + timedelta(minutes=2)
    h.tick(entry_at)
    for day in range(1, 10):
        close = MONDAY + timedelta(days=day)
        h.hold("BTCUSDT", close)
        h.tick(close + timedelta(minutes=2))
        assert h.engine.state.position is not None
    h.tick(entry_at + timedelta(days=10))
    assert h.engine.state.position is None
    trade = h.store.trades()[-1]
    assert trade["reason"] == "max_holding_days"
    held = datetime.fromisoformat(trade["exited_at"]) - datetime.fromisoformat(trade["entered_at"])
    assert held <= timedelta(days=10)


def test_trend_loss_at_close_exits_and_does_not_reenter_same_close(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    tuesday = MONDAY + timedelta(days=1)
    h.hold("BTCUSDT", tuesday, trend=False)
    h.fire("ETHUSDT", tuesday)  # backtest: no entry on a close where a position was held
    h.tick(tuesday + timedelta(minutes=2))
    assert h.engine.state.position is None
    assert h.store.trades()[-1]["reason"] == "trend_lost"
    assert len([o for o in h.orders() if o["side"] == "BUY"]) == 1


def test_trailing_stop_only_moves_up(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    first = h.engine.state.position.stop
    tuesday = MONDAY + timedelta(days=1)
    h.market.prices["BTCUSDT"] = Decimal("120")
    h.signals[("BTCUSDT", tuesday)] = DaySignals(
        True, None, frozenset(), Decimal("120"), Decimal("3")
    )
    h.tick(tuesday + timedelta(minutes=2))
    raised = h.engine.state.position.stop
    assert raised > first
    wednesday = tuesday + timedelta(days=1)
    h.market.prices["BTCUSDT"] = Decimal("115")
    h.signals[("BTCUSDT", wednesday)] = DaySignals(
        True, None, frozenset(), Decimal("115"), Decimal("6")
    )
    h.tick(wednesday + timedelta(minutes=2))
    assert h.engine.state.position.stop >= raised
    open_stops = [o for o in h.orders() if o["kind"] == "STOP_LOSS_LIMIT" and o["status"] == "NEW"]
    assert len(open_stops) == 1  # the old resting stop was cancelled, never duplicated


def test_kill_switch_blocks_entries_and_flatten_sells(h: Harness) -> None:
    (h.tmp / KILL_FILE).write_text("kill", encoding="utf-8")
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    assert h.engine.state.position is None
    (h.tmp / KILL_FILE).unlink()
    tuesday = MONDAY + timedelta(days=1)
    h.fire("BTCUSDT", tuesday)
    h.tick(tuesday + timedelta(minutes=2))
    assert h.engine.state.position is not None
    (h.tmp / KILL_FILE).write_text("flatten", encoding="utf-8")
    h.tick(tuesday + timedelta(minutes=3))
    assert h.engine.state.position is None
    assert h.store.trades()[-1]["reason"] == "kill_switch_flatten"
    balances = h.broker.balances()
    assert balances["BTC"].total == 0


def test_missed_entry_window_means_no_late_entry(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(hours=3))
    assert h.engine.state.position is None
    assert h.store.events(1)[0]["detail"]["skipped"] == "missed_entry_window"


def test_xaut_weekend_entry_is_blocked(h: Harness) -> None:
    saturday = MONDAY + timedelta(days=5)
    h.fire("XAUTUSDT", saturday)
    h.tick(saturday + timedelta(minutes=2))
    assert h.engine.state.position is None
    assert h.store.events(1)[0]["detail"]["skipped"] == "xaut_weekend_entry_blocked"


def test_asset_allowlist_is_enforced(h: Harness) -> None:
    assets = tuple(
        a.model_copy(update={"allowed_strategies": ()}) if a.symbol == "BTCUSDT" else a
        for a in h.bundle.registry.assets
    )
    h.engine.bundle = h.bundle.model_copy(
        update={"registry": h.bundle.registry.model_copy(update={"assets": assets})}
    )
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    assert h.engine.state.position is None
    assert h.store.events(1)[0]["detail"]["skipped"] == "strategy_not_allowed_for_asset"


def test_reconcile_mismatch_halts_new_entries(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    state = h.store.get("paper_broker")
    state["balances"]["BTC"] = {"free": "0", "locked": "0"}  # someone sold it elsewhere
    h.store.put("paper_broker", state)
    h.restart()
    h.tick(MONDAY + timedelta(minutes=3))
    assert h.engine.state.halted and "venue holds" in h.engine.state.halted
    assert "reconcile_mismatch_halt" in h.kinds()


def test_daily_loss_circuit_exits_and_blocks_the_rest_of_the_day(tmp_path, monkeypatch) -> None:
    h = Harness(tmp_path, monkeypatch)
    limits = h.bundle.risk.limits.model_copy(update={"daily_loss_limit_pct": Decimal("0.1")})
    h.engine.bundle = h.bundle.model_copy(
        update={"risk": h.bundle.risk.model_copy(update={"limits": limits})}
    )
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    h.market.prices["BTCUSDT"] = Decimal("98")
    h.tick(MONDAY + timedelta(minutes=30))
    assert h.engine.state.position is None
    assert h.store.trades()[-1]["reason"] == "circuit_daily_loss"
    assert h.engine._entry_block_reason(MONDAY + timedelta(hours=1)) == "daily_loss_halt"
    # the daily halt clears at the next UTC day
    assert h.engine._entry_block_reason(MONDAY + timedelta(days=1, minutes=5)) is None


def test_long_only_paper_broker_refuses_to_sell_what_it_does_not_own(h: Harness) -> None:
    from tb.execution.models import OrderRejected

    with pytest.raises(OrderRejected):
        h.broker.market_sell("BTCUSDT", Decimal("0.1"), "x1")
    with pytest.raises(OrderRejected):
        h.broker.place_stop("BTCUSDT", Decimal("0.1"), Decimal("90"), Decimal("89"), "x2")


def test_paper_stop_cancel_releases_inventory(h: Harness) -> None:
    h.broker.market_buy("BTCUSDT", Decimal("0.5"), "b1")
    h.broker.place_stop("BTCUSDT", Decimal("0.5"), Decimal("90"), Decimal("89"), "s1")
    assert h.broker.balances()["BTC"].locked == Decimal("0.5")
    cancelled = h.broker.cancel("BTCUSDT", "s1")
    assert cancelled is not None and cancelled.status is OrderStatus.CANCELED
    assert h.broker.balances()["BTC"].free == Decimal("0.5")
    with pytest.raises(Exception, match="duplicate"):
        h.broker.market_buy("BTCUSDT", Decimal("0.1"), "b1")


def test_state_round_trips_through_a_restart(h: Harness) -> None:
    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    before = h.engine.state.to_json()
    h.restart()
    assert h.engine.state.to_json() == before


# ---------------------------------------------------------------- randomized invariants
from hypothesis import HealthCheck, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

_STEP = st.tuples(
    st.integers(min_value=-60, max_value=60),  # price move in basis points x10
    st.booleans(),  # does the strategy fire at this close?
    st.booleans(),  # is the weekly trend intact?
)


@settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(path=st.lists(_STEP, min_size=3, max_size=25))
def test_random_paths_keep_cash_holdings_and_risk_consistent(tmp_path_factory, path) -> None:
    tmp = tmp_path_factory.mktemp("prop")
    with pytest.MonkeyPatch.context() as mp:
        h = Harness(tmp, mp)
        now = MONDAY
        for day, (move, fires, trend) in enumerate(path):
            close = MONDAY + timedelta(days=day)
            old = h.market.prices["BTCUSDT"]
            new = (old * (1 + Decimal(move) / 1000)).quantize(Decimal("0.01"))
            # the day's path: a minute bar spanning old -> new, so paper stops can trigger
            h.market.minute(
                "BTCUSDT",
                close - timedelta(minutes=30),
                str(old),
                str(max(old, new)),
                str(min(old, new)),
                str(new),
            )
            h.market.prices["BTCUSDT"] = new
            if fires:
                h.fire("BTCUSDT", close, trend=trend)
            else:
                h.hold("BTCUSDT", close, trend=trend)
            now = close + timedelta(minutes=2)
            h.tick(now)
            state = h.engine.state
            balances = h.broker.balances()
            usdt = balances["USDT"].total
            btc = balances.get("BTC")
            # 1. the bot's own cash ledger equals the venue's quote balance to the satoshi
            assert state.cash == usdt
            # 2. long-only, one position, never more booked than actually held
            if state.position is None:
                assert btc is None or btc.total == 0
            else:
                assert btc is not None and btc.total >= state.position.quantity > 0
                # 3. planned all-in risk never exceeds 0.5% of equity at entry (+ rounding)
                assert state.position.risk_amount <= Decimal("0.005") * Decimal("1000") * 2
            # 4. every sale sold owned inventory only
            orders = h.orders()
            bought = sum(Decimal(o["executed_qty"]) for o in orders if o["side"] == "BUY")
            sold = sum(Decimal(o["executed_qty"]) for o in orders if o["side"] == "SELL")
            assert sold <= bought
        # 5. every closed trade's loss is bounded by risk unless the price gapped
        for trade in h.store.trades():
            assert Decimal(trade["r_multiple"]) > Decimal("-3")


def test_report_pnl_reconciles_with_the_bot_cash_ledger(h: Harness) -> None:
    from tb.paper.bot_performance import score

    h.fire("BTCUSDT", MONDAY)
    h.tick(MONDAY + timedelta(minutes=2))
    h.market.minute("BTCUSDT", MONDAY + timedelta(minutes=5), "99", "99", "95", "95.2")
    h.market.prices["BTCUSDT"] = Decimal("95.2")
    h.tick(MONDAY + timedelta(minutes=10))
    tuesday = MONDAY + timedelta(days=1)
    h.market.prices["BTCUSDT"] = Decimal("100")
    h.fire("BTCUSDT", tuesday)
    h.tick(tuesday + timedelta(minutes=2))
    h.market.prices["BTCUSDT"] = Decimal("110")
    (h.tmp / KILL_FILE).write_text("flatten", encoding="utf-8")
    h.tick(tuesday + timedelta(minutes=30))
    perf = score(
        h.store.trades(), [e for _, e in h.store.equity_curve()], starting_capital=Decimal(1000)
    )
    assert perf.trades == 2 and perf.wins == 1 and perf.losses == 1
    # every USDT of P&L in the report is real cash in the paper account, and vice versa
    assert perf.net_pnl == h.engine.state.cash - Decimal(1000)
    assert h.broker.balances()["USDT"].total == h.engine.state.cash


def test_breakout_account_trades_its_own_signal_only(tmp_path, monkeypatch) -> None:
    from tb.execution.config import load_live_config

    config = load_live_config().for_account("breakout20").model_dump()
    config.pop("account")
    h = Harness(tmp_path, monkeypatch, **config)
    h.engine.trial = load_live_config().for_account("breakout20").strategy.trial()
    h.fire("BTCUSDT", MONDAY)  # a pullback signal: not this account's trigger
    h.tick(MONDAY + timedelta(minutes=2))
    assert h.engine.state.position is None
    tuesday = MONDAY + timedelta(days=1)
    px = h.market.prices["BTCUSDT"]
    h.signals[("BTCUSDT", tuesday)] = DaySignals(
        True, Decimal("0.2"), frozenset({("breakout", "20")}), px, px * Decimal("0.03")
    )
    h.tick(tuesday + timedelta(minutes=2))
    assert h.engine.state.position is not None


def _volume_days(close: datetime, last_volume: str) -> list[Kline]:
    """20 ordinary days of volume 100, then the day closing at ``close``."""
    out = []
    for i in range(21):
        opened = close - timedelta(days=21 - i)
        vol = Decimal(last_volume) if i == 20 else Decimal(100)
        one = Decimal(100)
        out.append(Kline(opened, opened + timedelta(days=1), one, one, one, one, vol))
    return out


@pytest.mark.parametrize(("volume", "enters"), [("140", False), ("151", True)])
def test_volume_account_takes_a_breakout_only_on_high_volume(
    tmp_path, monkeypatch, volume: str, enters: bool
) -> None:
    from tb.execution.config import load_live_config

    account = load_live_config().for_account("volume20")
    h = Harness(tmp_path, monkeypatch, **account.model_dump())
    tuesday = MONDAY + timedelta(days=1)
    h.market.daily["BTCUSDT"] = _volume_days(tuesday, volume)
    px = h.market.prices["BTCUSDT"]
    h.signals[("BTCUSDT", tuesday)] = DaySignals(
        True, Decimal("0.2"), frozenset({("breakout", "20")}), px, px * Decimal("0.03")
    )
    h.tick(tuesday + timedelta(minutes=2))
    assert (h.engine.state.position is not None) is enters
    decision = next(e for e in h.store.events(50) if e["kind"] == "daily_decision")["detail"]
    if not enters:
        assert decision["skipped"] == "no_qualifying_signal"
        assert decision["signals"]["BTCUSDT"]["fires"] == []
