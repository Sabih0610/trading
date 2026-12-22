"""Independent scenarios for the paper trend-rotation engine (D-0079 rule, D-0080 limits).

Real RotationEngine, PaperBroker, RiskManager, circuit breaker and state store; only the
public market is faked, with daily bars shaped so each asset is above or below its average.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tb.execution.config import LiveConfig, Mode, PaperAccount
from tb.execution.engine import KILL_FILE
from tb.execution.market_data import Kline
from tb.execution.models import BrokerError, SymbolRules, Ticker
from tb.execution.paper import PaperBroker
from tb.execution.rotation_engine import RotationEngine
from tb.execution.state import StateStore
from tb.risk.config import load_policy_bundle

D = Decimal
FRIDAY = datetime(2026, 12, 11, tzinfo=UTC)  # a decision close
NEXT_FRIDAY = FRIDAY + timedelta(days=7)
PRICES = {"BTCUSDT": D("100"), "ETHUSDT": D("50"), "SOLUSDT": D("20"), "XAUTUSDT": D("3000")}


class FakeMarket:
    def __init__(self) -> None:
        self.now = FRIDAY
        self.prices = dict(PRICES)
        self.trend: dict[str, bool] = dict.fromkeys(PRICES, True)
        self.minutes: dict[str, list[Kline]] = defaultdict(list)

    def server_time(self) -> datetime:
        return self.now

    def rules(self, symbol: str) -> SymbolRules:
        return SymbolRules(
            symbol, symbol.removesuffix("USDT"), "USDT", D("0.01"), D("0.0001"), D("0.0001"), D("5")
        )

    def ticker(self, symbol: str) -> Ticker:
        p = self.prices[symbol]
        return Ticker(symbol, p * D("0.9999"), p * D("1.0001"))

    def klines(self, symbol, interval, limit=1000, start=None):
        if interval == "1m":
            rows = [k for k in self.minutes[symbol] if start is None or k.opened_at >= start]
            return rows[:limit]
        assert interval == "1d"
        # 260 completed days ending at the latest 00:00; a straight line into today's price
        end = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        p, n, out = self.prices[symbol], 260, []
        start_px = p * (D("0.7") if self.trend[symbol] else D("1.3"))
        for i in range(n):
            c = start_px + (p - start_px) * D(i + 1) / n
            opened = end - timedelta(days=n - i)
            out.append(
                Kline(opened, opened + timedelta(days=1), c, c * D("1.01"), c * D("0.99"), c)
            )
        return out[-limit:]

    def crash_minute(self, symbol: str, at: datetime, low: Decimal) -> None:
        p = self.prices[symbol]
        self.minutes[symbol].append(Kline(at, at + timedelta(minutes=1), p, p, low, low))
        self.prices[symbol] = low


class FlakyBroker(PaperBroker):
    """Sends the order, then loses the reply (a timeout after the venue filled it)."""

    fail_next_buy = False

    def market_buy(self, symbol, quantity, client_id):  # type: ignore[no-untyped-def]
        result = super().market_buy(symbol, quantity, client_id)
        if self.fail_next_buy:
            self.fail_next_buy = False
            raise BrokerError("timeout after send")
        return result


class Harness:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.market = FakeMarket()
        account = PaperAccount(
            name="rotation",
            strategy="trend_rotation",
            max_open_positions=4,
            max_peak_drawdown_pct=D("15"),
        )
        self.config = LiveConfig(paper_accounts=(account,)).for_account("rotation")
        self.bundle = load_policy_bundle()
        self.store = StateStore(tmp / "state.sqlite")
        self.restart()

    def restart(self) -> None:
        self.broker = FlakyBroker(
            self.market,  # type: ignore[arg-type]
            self.store,
            fee_bps={s: D("10") for s in PRICES},
            slippage_bps={s: D("3") for s in PRICES},
            starting_quote=D("1000"),
        )
        self.engine = RotationEngine(
            self.config,
            self.broker,
            self.market,  # type: ignore[arg-type]
            self.store,
            self.bundle,
            state_dir=self.tmp,
        )

    def tick(self, at: datetime) -> None:
        self.market.now = at
        self.engine.tick(at)

    @property
    def held(self) -> set[str]:
        assert self.engine.state is not None
        return set(self.engine.state.positions)

    def kinds(self, kind: str) -> list[dict]:
        return [e["detail"] for e in self.store.events(500) if e["kind"] == kind]


@pytest.fixture
def h(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


def equity(h: Harness) -> Decimal:
    st = h.engine.state
    assert st is not None
    return st.cash + h.engine._holdings_value()


def test_friday_buys_every_in_trend_crypto_sized_by_risk(h: Harness) -> None:
    h.market.trend["SOLUSDT"] = False
    h.tick(FRIDAY + timedelta(minutes=2))
    assert h.held == {"BTCUSDT", "ETHUSDT"}
    st = h.engine.state
    assert st is not None
    start = D("1000")
    exposure = sum((p.cash_out for p in st.positions.values()), D(0))
    assert exposure <= start  # never more than 1.0x
    for pos in st.positions.values():
        assert pos.risk_amount <= start * D("0.005") * D("1.001")  # 0.5% risk each
        assert pos.cash_out <= start / 2 * D("1.001")  # never above its weight
        assert pos.stop < pos.entry_price
        assert pos.stop_client_id is not None  # a resting stop protects it
        assert pos.deadline - pos.entered_at <= timedelta(days=10)


def test_gold_only_when_no_crypto_is_in_trend_and_cash_when_nothing_is(h: Harness) -> None:
    for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        h.market.trend[s] = False
    h.tick(FRIDAY + timedelta(minutes=2))
    assert h.held == {"XAUTUSDT"}
    h.market.trend["XAUTUSDT"] = False
    h.tick(NEXT_FRIDAY + timedelta(minutes=2))
    assert h.held == set()
    assert [t["reason"] for t in h.store.trades()] == ["weekly_rebalance"]


def test_nothing_happens_between_fridays(h: Harness) -> None:
    for day in range(1, 7):
        h.tick(FRIDAY + timedelta(days=day, minutes=2))
    assert h.held == set()
    decisions = h.kinds("daily_decision")
    assert len(decisions) == 6
    assert all(d["skipped"] == "not_decision_day" for d in decisions)


def test_each_week_sells_everything_then_rebuys_the_new_targets(h: Harness) -> None:
    h.tick(FRIDAY + timedelta(minutes=2))
    assert h.held == {"BTCUSDT", "ETHUSDT", "SOLUSDT"}
    h.market.trend["ETHUSDT"] = False
    h.tick(NEXT_FRIDAY + timedelta(minutes=2))
    assert h.held == {"BTCUSDT", "SOLUSDT"}
    reasons = [t["reason"] for t in h.store.trades()]
    assert reasons == ["weekly_rebalance"] * 3


def test_a_retried_friday_tick_neither_resells_nor_rebuys(h: Harness) -> None:
    h.tick(FRIDAY + timedelta(minutes=2))
    before = {s: p.quantity for s, p in h.engine.state.positions.items()}  # type: ignore[union-attr]
    assert h.engine.state is not None
    h.engine.state.last_decision_close = None  # force the same close to be handled again
    h.tick(FRIDAY + timedelta(minutes=3))
    h.restart()
    h.tick(FRIDAY + timedelta(minutes=4))
    after = {s: p.quantity for s, p in h.engine.state.positions.items()}  # type: ignore[union-attr]
    assert after == before
    assert h.store.trades() == []


def test_a_lost_reply_after_the_fill_is_recovered_without_a_double_buy(h: Harness) -> None:
    h.broker.fail_next_buy = True
    with pytest.raises(BrokerError):
        h.tick(FRIDAY + timedelta(minutes=2))
    h.restart()  # the process dies and comes back
    h.tick(FRIDAY + timedelta(minutes=3))
    h.tick(FRIDAY + timedelta(minutes=4))
    assert h.held == {"BTCUSDT", "ETHUSDT", "SOLUSDT"}
    balances = h.broker.balances()
    st = h.engine.state
    assert st is not None
    for symbol, pos in st.positions.items():
        assert balances[symbol.removesuffix("USDT")].total == pos.quantity  # bought once


def test_a_stop_closes_only_that_position(h: Harness) -> None:
    h.tick(FRIDAY + timedelta(minutes=2))
    st = h.engine.state
    assert st is not None
    stop = st.positions["SOLUSDT"].stop
    h.market.crash_minute("SOLUSDT", FRIDAY + timedelta(hours=3), stop * D("0.98"))
    h.tick(FRIDAY + timedelta(hours=3, minutes=2))
    assert h.held == {"BTCUSDT", "ETHUSDT"}
    trades = h.store.trades()
    assert len(trades) == 1 and trades[0]["symbol"] == "SOLUSDT"
    assert trades[0]["reason"] in {"stop", "stop_backup"}
    assert D(trades[0]["pnl"]) > -D("1000") * D("0.005") * 2  # a small, bounded loss


def test_missed_entry_window_sells_last_week_but_buys_nothing(h: Harness) -> None:
    h.tick(FRIDAY + timedelta(minutes=2))
    h.tick(NEXT_FRIDAY + timedelta(hours=5))  # the bot was down for hours after the close
    assert h.held == set()
    week = h.kinds("daily_decision")[0]
    assert set(week["outcomes"].values()) == {"missed_entry_window"}


def test_kill_switch_blocks_entries_and_flatten_sells_everything(h: Harness) -> None:
    h.tick(FRIDAY + timedelta(minutes=2))
    (h.tmp / KILL_FILE).write_text("kill", encoding="utf-8")
    h.tick(NEXT_FRIDAY + timedelta(minutes=2))
    assert h.held == set()
    week = h.kinds("daily_decision")[0]
    assert set(week["outcomes"].values()) == {"kill_switch"}
    (h.tmp / KILL_FILE).unlink()
    h.tick(NEXT_FRIDAY + timedelta(days=7, minutes=2))
    assert h.held
    (h.tmp / KILL_FILE).write_text("flatten", encoding="utf-8")
    h.tick(NEXT_FRIDAY + timedelta(days=7, minutes=30))
    assert h.held == set()


def test_peak_drawdown_halt_sells_all_and_stops_new_weeks(h: Harness) -> None:
    h.tick(FRIDAY + timedelta(minutes=2))
    st = h.engine.state
    assert st is not None
    st.safety = st.safety.model_copy(update={"peak": D("1300")})  # equity is ~1000: -23%
    h.tick(FRIDAY + timedelta(minutes=10))
    assert h.held == set()
    assert st.safety.peak_halted
    h.tick(NEXT_FRIDAY + timedelta(minutes=2))
    assert h.held == set()
    week = h.kinds("daily_decision")[0]
    assert set(week["outcomes"].values()) == {"peak_drawdown_halt"}


def test_a_ten_percent_fall_does_not_halt_this_account(h: Harness) -> None:
    h.tick(FRIDAY + timedelta(minutes=2))
    st = h.engine.state
    assert st is not None
    st.safety = st.safety.model_copy(update={"peak": equity(h) / D("0.9")})
    h.tick(FRIDAY + timedelta(minutes=10))
    assert not st.safety.peak_halted
    assert h.held == {"BTCUSDT", "ETHUSDT", "SOLUSDT"}


def test_the_engine_refuses_anything_but_a_paper_rotation_account(h: Harness) -> None:
    for config in (
        h.config.model_copy(update={"mode": Mode.TESTNET}),
        h.config.model_copy(update={"account": None}),
        LiveConfig(),
    ):
        with pytest.raises(ValueError):
            RotationEngine(
                config,
                h.broker,
                h.market,  # type: ignore[arg-type]
                h.store,
                h.bundle,
                state_dir=h.tmp,
            )
