"""Independent tests: the trend-rotation rule (D-0079) and its paper-only limits (D-0080)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from tb.execution.config import LiveConfig, Mode, PaperAccount, StrategyConfig
from tb.execution.market_data import Kline
from tb.risk.account import AccountCircuitBreaker, SafetyState
from tb.risk.config import (
    PaperRotationLimits,
    RiskLimits,
    effective_risk_limits,
    load_policy_bundle,
)
from tb.risk.manager import EntryRequest, RiskManager, RiskState
from tb.strategies import trend_rotation as rule

FRIDAY = datetime(2026, 12, 11, tzinfo=UTC)  # 00:00 UTC Friday = Thursday's close
D = Decimal


def bars(closes: list[str | Decimal], end: datetime = FRIDAY, spread: str = "1") -> list[Kline]:
    out, n = [], len(closes)
    for i, c in enumerate(closes):
        opened = end - timedelta(days=n - i)
        cd = D(c)
        out.append(
            Kline(opened, opened + timedelta(days=1), cd, cd + D(spread), cd - D(spread), cd)
        )
    return out


# ---- the rule ---------------------------------------------------------------------------


def test_view_is_the_200_day_average_and_14_day_true_range() -> None:
    closes = [D(i) for i in range(1, 251)]  # 1..250
    view = rule.asset_view(bars(closes), FRIDAY)
    assert view is not None
    assert view.close == 250
    assert view.sma == sum(D(i) for i in range(51, 251)) / 200
    # each day: high = c+1, low = c-1, previous close = c-1 -> true range = 2
    assert view.atr == D(2)
    assert view.in_trend


def test_true_range_uses_the_previous_close_on_a_gap() -> None:
    closes = [D(100)] * 249 + [D(130)]
    view = rule.asset_view(bars(closes), FRIDAY)
    assert view is not None
    # last day: high 131, low 129, previous close 100 -> range 31; other 13 days: 2
    assert view.atr == (D(31) + 13 * D(2)) / 14


def test_no_view_without_200_bars_a_gap_or_the_closing_bar() -> None:
    assert rule.asset_view(bars(["10"] * 199), FRIDAY) is None
    gappy = bars(["10"] * 250)
    del gappy[100]
    assert rule.asset_view(gappy, FRIDAY) is None
    stale = bars(["10"] * 250, end=FRIDAY - timedelta(days=1))
    assert rule.asset_view(stale, FRIDAY) is None


@settings(max_examples=40, deadline=None)
@given(st.lists(st.decimals(min_value=1, max_value=10**6, places=2), min_size=1, max_size=30))
def test_bars_after_the_close_never_change_the_decision(future: list[Decimal]) -> None:
    """No lookahead: anything that closes after the decision time is ignored."""
    past = bars([D(100 + i) for i in range(220)])
    later = bars(future, end=FRIDAY + timedelta(days=len(future)))
    assert rule.asset_view(past + later, FRIDAY) == rule.asset_view(past, FRIDAY)


def view(close: str, sma: str) -> rule.AssetView:
    return rule.AssetView(D(close), D(sma), D("1"))


def test_targets_hold_in_trend_cryptos_equally_then_gold_then_cash() -> None:
    up, down = view("110", "100"), view("90", "100")
    both = rule.targets({"BTCUSDT": up, "ETHUSDT": up, "SOLUSDT": down, "XAUTUSDT": up})
    assert both == {"BTCUSDT": D(1) / 2, "ETHUSDT": D(1) / 2}
    assert rule.targets({"BTCUSDT": down, "ETHUSDT": None, "XAUTUSDT": up}) == {"XAUTUSDT": D(1)}
    assert rule.targets({"BTCUSDT": down, "XAUTUSDT": down}) == {}
    assert rule.targets({}) == {}
    assert rule.targets({"BTCUSDT": view("100", "100")}) == {}  # equal is not above


@given(st.lists(st.sampled_from([None, "up", "down"]), min_size=4, max_size=4))
def test_weights_never_exceed_the_whole_account(states: list[str | None]) -> None:
    views = {
        s: None if v is None else (view("110", "100") if v == "up" else view("90", "100"))
        for s, v in zip(rule.SYMBOLS, states, strict=True)
    }
    weights = rule.targets(views)
    assert sum(weights.values(), D(0)) <= 1
    assert all(w > 0 for w in weights.values())
    assert not ("XAUTUSDT" in weights and len(weights) > 1)


def test_decisions_only_at_the_friday_close() -> None:
    assert rule.is_decision_close(FRIDAY)
    assert not rule.is_decision_close(FRIDAY + timedelta(days=1))
    assert not rule.is_decision_close(FRIDAY + timedelta(hours=1))
    assert FRIDAY.weekday() < 5  # an XAUT entry on this close is a weekday entry


# ---- limits -----------------------------------------------------------------------------


def base_limits() -> dict:
    return load_policy_bundle().risk.limits.model_dump()


def test_global_limits_still_refuse_a_second_position_and_a_looser_peak_halt() -> None:
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(base_limits() | {"max_open_positions": 2})
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(base_limits() | {"max_peak_drawdown_pct": D("6")})


def test_rotation_limits_stop_at_four_positions_and_fifteen_percent() -> None:
    ok = PaperRotationLimits.model_validate(
        base_limits() | {"max_open_positions": 4, "max_peak_drawdown_pct": D("15")}
    )
    assert ok.max_open_positions == 4
    for bad in ({"max_open_positions": 5}, {"max_peak_drawdown_pct": D("15.01")}):
        with pytest.raises(ValidationError):
            PaperRotationLimits.model_validate(base_limits() | bad)
    # every inherited hard ceiling still applies
    for bad in (
        {"risk_per_trade_pct": D("1.01")},
        {"daily_loss_limit_pct": D("3.01")},
        {"max_total_exposure_multiple": D("1.01")},
        {"max_holding_days": 11},
        {"allow_xaut_weekend_entries": True},
    ):
        with pytest.raises(ValidationError):
            PaperRotationLimits.model_validate(base_limits() | bad)


def test_asset_overrides_keep_the_rotation_limits() -> None:
    bundle = load_policy_bundle()
    limits = PaperRotationLimits.model_validate(
        base_limits() | {"max_open_positions": 4, "max_peak_drawdown_pct": D("15")}
    )
    xaut = bundle.registry.asset("XAUTUSDT")
    assert xaut is not None
    merged = effective_risk_limits(xaut, limits)
    assert isinstance(merged, PaperRotationLimits)
    assert merged.max_open_positions == 4
    assert merged.risk_per_trade_pct == D("0.25")


def manager(limits: RiskLimits) -> RiskManager:
    bundle = load_policy_bundle()
    risk = bundle.risk.model_copy(update={"limits": limits})
    return RiskManager(bundle.model_copy(update={"risk": risk}))


def risk_state(**kw: object) -> RiskState:
    base: dict[str, object] = {
        "equity": D("1000"),
        "cash": D("800"),
        "current_exposure": D("200"),
        "current_holdings": D(0),
        "realized_pnl_day": D(0),
        "start_of_day_equity": D("1000"),
        "completed_trades_today": 0,
        "peak_equity": D("1000"),
        "open_positions": 1,
    }
    return RiskState(**(base | kw))  # type: ignore[arg-type]


REQUEST = EntryRequest(
    symbol="ETHUSDT",
    timestamp=FRIDAY + timedelta(minutes=2),
    entry_price=D("100"),
    stop_price=D("95"),
    price_is_fill=True,
)


def test_default_limits_still_block_any_second_position() -> None:
    decision = manager(load_policy_bundle().risk.limits).evaluate_entry(REQUEST, risk_state())
    assert not decision.approved and decision.reason_code == "position_limit"


def test_rotation_limits_allow_a_second_asset_within_exposure_and_risk() -> None:
    limits = PaperRotationLimits.model_validate(base_limits() | {"max_open_positions": 4})
    m = manager(limits)
    ok = m.evaluate_entry(REQUEST, risk_state())
    assert ok.approved
    assert ok.risk_amount <= D("5.0000001")  # 0.5% of 1000
    assert ok.quantity * D("100") <= D("800")  # exposure 1.0x minus what is already held
    full = m.evaluate_entry(REQUEST, risk_state(open_positions=4))
    assert not full.approved and full.reason_code == "position_limit"
    same = m.evaluate_entry(REQUEST, risk_state(current_holdings=D("1")))
    assert not same.approved and same.reason_code == "position_limit"
    no_room = m.evaluate_entry(REQUEST, risk_state(current_exposure=D("1000"), cash=D("0")))
    assert not no_room.approved


def test_peak_halt_at_fifteen_not_five_percent_for_the_rotation_account() -> None:
    limits = PaperRotationLimits.model_validate(
        base_limits() | {"max_open_positions": 4, "max_peak_drawdown_pct": D("15")}
    )
    start = SafetyState(day=FRIDAY.date(), day_start=D("1000"), peak=D("1000"))
    days = [FRIDAY + timedelta(days=i) for i in range(15)]
    breaker = AccountCircuitBreaker(start, limits)
    # fall 1.5% a day: never a 2% daily loss, crosses 15% from the peak on day 11
    equity, results = D("1000"), []
    for day in days:
        results.append(breaker.observe(day, equity))
        equity *= D("0.985")
    assert results[:5] == [None] * 5  # a global (5%) account would have halted on day 4
    assert "peak_drawdown" in results
    first = results.index("peak_drawdown")
    assert D("1000") * D("0.985") ** first <= D("850")


# ---- config -----------------------------------------------------------------------------


def rotation_account(**kw: object) -> PaperAccount:
    return PaperAccount(
        name="rotation",
        strategy="trend_rotation",
        max_open_positions=4,
        max_peak_drawdown_pct=D("15"),
        **kw,  # type: ignore[arg-type]
    )


def test_rotation_is_paper_account_only() -> None:
    with pytest.raises(ValidationError):
        LiveConfig(strategy=StrategyConfig(name="trend_rotation"))
    cfg = LiveConfig(paper_accounts=(rotation_account(),))
    assert cfg.for_account("rotation").strategy.name == "trend_rotation"
    with pytest.raises(ValueError):
        cfg.model_copy(update={"mode": Mode.TESTNET}).for_account("rotation")


def test_limit_overrides_are_bounded_and_rotation_only() -> None:
    with pytest.raises(ValidationError):
        LiveConfig(paper_accounts=(rotation_account(volume_confirm=True),))
    with pytest.raises(ValidationError):
        StrategyConfig(name="trend_rotation", max_open_positions=5)
    with pytest.raises(ValidationError):
        StrategyConfig(name="trend_rotation", max_peak_drawdown_pct=D("20"))
    with pytest.raises(ValidationError):
        LiveConfig(paper_accounts=(PaperAccount(name="x", trial_index=0, max_open_positions=2),))


def test_shipped_config_has_the_owner_approved_rotation_account() -> None:
    from tb.execution.config import load_live_config

    cfg = load_live_config().for_account("rotation")
    assert cfg.strategy.name == "trend_rotation"
    assert cfg.strategy.max_open_positions == 4
    assert cfg.strategy.max_peak_drawdown_pct == D("15")
    assert load_live_config().strategy.name == "swing_rotation"  # the main bot is unchanged
