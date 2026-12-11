"""Independent tests for the V20 volume gate (D-0074) and the volume20 paper account."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from tb.execution.config import LiveConfig, Mode, StrategyConfig, load_live_config
from tb.execution.live_signals import volume_confirmed, with_volume_gate
from tb.execution.market_data import Kline, parse_klines
from tb.execution.models import BrokerError
from tb.strategies.swing_rotation import DaySignals

T0 = datetime(2024, 1, 1, tzinfo=UTC)
ONE = Decimal(1)


def days(vols: list[float], start: datetime = T0) -> list[Kline]:
    out = []
    for i, v in enumerate(vols):
        o = start + timedelta(days=i)
        out.append(Kline(o, o + timedelta(days=1), ONE, ONE, ONE, ONE, Decimal(str(v))))
    return out


def close_of(k: list[Kline], i: int) -> datetime:
    return k[i].closed_at


# ------------------------------------------------------------------ kline parsing
def test_parse_reads_volume_and_rejects_negative() -> None:
    t0 = 1_798_761_600_000
    k = parse_klines([[t0, "10", "11", "9", "10.5", "123.4"]], "1d")
    assert k[0].volume == Decimal("123.4")
    assert parse_klines([[t0, "10", "11", "9", "10.5"]], "1d")[0].volume == 0
    with pytest.raises(BrokerError):
        parse_klines([[t0, "10", "11", "9", "10.5", "-1"]], "1d")
    with pytest.raises(BrokerError):
        parse_klines([[t0, "10", "11", "9", "10.5", "abc"]], "1d")


# ------------------------------------------------------------------ the rule
def test_confirmed_only_strictly_above_one_and_a_half_times_the_prior_mean() -> None:
    k = days([100.0] * 20 + [151.0])
    assert volume_confirmed(k, close_of(k, 20))
    k = days([100.0] * 20 + [150.0])  # exactly 1.5x is not "more than"
    assert not volume_confirmed(k, close_of(k, 20))


def test_needs_twenty_prior_days() -> None:
    k = days([100.0] * 19 + [1000.0])
    assert not volume_confirmed(k, close_of(k, 19))


def test_a_gap_in_the_window_is_not_confirmed() -> None:
    k = days([100.0] * 25)
    gapped = k[:10] + k[11:]  # one day missing inside the 20 prior days
    big = Kline(
        k[-1].opened_at + timedelta(days=1),
        k[-1].closed_at + timedelta(days=1),
        ONE,
        ONE,
        ONE,
        ONE,
        Decimal(10_000),
    )
    assert volume_confirmed([*k, big], big.closed_at)
    assert not volume_confirmed([*gapped, big], big.closed_at)


def test_zero_volume_and_unknown_close_are_not_confirmed() -> None:
    k = days([0.0] * 21)
    assert not volume_confirmed(k, close_of(k, 20))
    k = days([100.0] * 20 + [500.0])
    assert not volume_confirmed(k, close_of(k, 20) + timedelta(hours=1))
    assert not volume_confirmed([], close_of(k, 20))


@settings(max_examples=150, deadline=None)
@given(
    st.lists(st.floats(0, 1e6, allow_nan=False), min_size=21, max_size=40),
    st.lists(st.floats(0, 1e9, allow_nan=False), min_size=1, max_size=5),
)
def test_future_bars_never_change_the_answer(vols: list[float], future: list[float]) -> None:
    k = days(vols)
    at = close_of(k, len(k) - 1)
    assert volume_confirmed(k, at) == volume_confirmed(days(vols + future), at)


@settings(max_examples=150, deadline=None)
@given(st.lists(st.floats(1, 1e6, allow_nan=False), min_size=21, max_size=21))
def test_matches_the_research_formula(vols: list[float]) -> None:
    k = days(vols)
    prior = [Decimal(str(v)) for v in vols[:20]]
    expected = Decimal(str(vols[20])) > Decimal("1.5") * (sum(prior, Decimal(0)) / 20)
    assert volume_confirmed(k, close_of(k, 20)) == expected


# ------------------------------------------------------------------ the gate
def _sig(fires: set[tuple[str, str]]) -> DaySignals:
    return DaySignals(True, Decimal("0.1"), frozenset(fires), ONE, ONE)


def test_gate_drops_only_the_twenty_day_breakout() -> None:
    sig = _sig({("breakout", "20"), ("breakout", "40"), ("pullback", "sma20")})
    out = with_volume_gate(sig, confirmed=False)
    assert out.fires == {("breakout", "40"), ("pullback", "sma20")}
    assert with_volume_gate(sig, confirmed=True) is sig
    plain = _sig({("pullback", "sma20")})
    assert with_volume_gate(plain, confirmed=False) is plain


# ------------------------------------------------------------------ config
def test_shipped_volume_account_is_paper_trial_zero_with_the_gate() -> None:
    config = load_live_config()
    assert config.strategy.volume_confirm is False  # the main account is untouched
    acct = config.for_account("volume20")
    assert acct.strategy.volume_confirm is True
    assert acct.strategy.trial_index == 0 and acct.mode is Mode.PAPER
    assert config.for_account("breakout20").strategy.volume_confirm is False
    assert acct.state_path().name == "paper-volume20"
    with pytest.raises(ValueError, match="paper-only"):
        config.model_copy(update={"mode": Mode.LIVE}).for_account("volume20")


def test_gate_is_refused_on_the_main_account_and_on_other_trials() -> None:
    with pytest.raises(ValidationError, match="extra paper accounts only"):
        LiveConfig(strategy=StrategyConfig(trial_index=0, volume_confirm=True))
    with pytest.raises(ValidationError, match="20-day breakout"):
        LiveConfig(paper_accounts=[{"name": "v", "trial_index": 9, "volume_confirm": True}])
    with pytest.raises(ValidationError, match="20-day breakout"):
        LiveConfig(account="v", strategy=StrategyConfig(trial_index=9, volume_confirm=True))
