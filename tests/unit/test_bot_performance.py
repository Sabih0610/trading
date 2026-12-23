"""Hand-computed checks of the bot performance scorer."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from tb.paper.bot_performance import (
    MIN_TRADES_TO_JUDGE,
    benchmark_comparison,
    max_drawdown_pct,
    mean_ci95,
    score,
)


def _trade(r: str, pnl: str, symbol: str = "BTCUSDT", reason: str = "stop", days: int = 2):
    return {
        "symbol": symbol,
        "entered_at": "2026-12-07T00:01:00+00:00",
        "exited_at": f"2026-12-{7 + days:02d}T00:01:00+00:00",
        "r_multiple": r,
        "pnl": pnl,
        "reason": reason,
    }


def test_empty_history_is_reported_without_crashing() -> None:
    perf = score([], [])
    assert perf.trades == 0 and perf.win_rate is None and perf.mean_r is None
    assert perf.profit_factor is None and perf.max_drawdown_pct == 0
    assert "No closed trades" in perf.verdict


def test_metrics_match_hand_calculation() -> None:
    trades = [
        _trade("2.0", "10", reason="trend_lost", days=4),
        _trade("-1.0", "-5", symbol="ETHUSDT"),
        _trade("1.0", "5", days=6),
        _trade("-1.0", "-5"),
    ]
    perf = score(trades, [Decimal(1000), Decimal(1010), Decimal(1005)])
    assert perf.trades == 4 and perf.wins == 2 and perf.losses == 2
    assert perf.win_rate == 0.5
    assert perf.net_pnl == Decimal(5)
    assert perf.return_pct == pytest.approx(0.5)
    assert perf.mean_r == pytest.approx(0.25)
    assert perf.median_r == pytest.approx(0.0)
    assert perf.total_r == pytest.approx(1.0)
    assert perf.avg_win_r == pytest.approx(1.5) and perf.avg_loss_r == pytest.approx(-1.0)
    assert perf.profit_factor == pytest.approx(15 / 10)
    assert perf.avg_holding_days == pytest.approx((4 + 2 + 6 + 2) / 4)
    assert perf.exit_reasons == {"trend_lost": 1, "stop": 3}
    assert perf.per_symbol["ETHUSDT"]["trades"] == 1
    assert perf.per_symbol["BTCUSDT"]["net_pnl"] == Decimal(10)
    assert perf.max_drawdown_pct == pytest.approx(5 / 1010 * 100)


def test_drawdown_uses_running_peak() -> None:
    curve = [Decimal(x) for x in (100, 120, 90, 130, 117)]
    assert max_drawdown_pct(curve) == pytest.approx(25.0)  # 120 -> 90


def test_confidence_interval_formula() -> None:
    values = [1.0, -1.0, 2.0, -1.0]
    lo, hi = mean_ci95(values)
    sd = math.sqrt(sum((v - 0.25) ** 2 for v in values) / 3)
    assert lo == pytest.approx(0.25 - 1.96 * sd / 2)
    assert hi == pytest.approx(0.25 + 1.96 * sd / 2)
    assert mean_ci95([1.0]) is None


def test_verdict_refuses_to_judge_small_samples_even_if_all_winners() -> None:
    perf = score([_trade("2", "10") for _ in range(MIN_TRADES_TO_JUDGE - 1)], [])
    assert "Too few trades" in perf.verdict


def test_verdict_states_edge_only_when_the_whole_interval_is_positive() -> None:
    good = [_trade(r, "1") for r in ["0.5", "0.6", "0.4", "0.5"] * 6]
    assert "Positive edge" in score(good, []).verdict
    bad = [_trade(r, "-1") for r in ["-0.5", "-0.6", "-0.4", "-0.5"] * 6]
    assert "Losing" in score(bad, []).verdict
    mixed = [_trade(r, "0") for r in ["2", "-1", "-1", "1"] * 6]
    assert "No proven edge" in score(mixed, []).verdict


def test_benchmark_comparison_scales_expected_trades_by_days() -> None:
    perf = score([_trade("1", "5")], [Decimal(1000)])
    text = benchmark_comparison(perf, 365)
    assert "about 21.0" in text["trade frequency"]
    assert "+1.00 R" in text["mean R"] and "+0.13" in text["mean R"]
