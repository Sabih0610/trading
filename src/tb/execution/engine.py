"""The trading bot: one deterministic tick = sync, protect, decide, act, persist.

Decision rules are the frozen P11p swing-rotation backtest (``swing_portfolio.simulate``):
decide at a completed UTC daily close, enter right after it (the backtest's next open), keep
one position, trail a 3-ATR chandelier stop, leave on a lost weekly trend, and never hold
past the 10-day cap. The RiskManager sizes every entry and has the final say.

Live-only safety on top of the backtest:
- a resting stop-loss order at the venue, plus a bot-side backup stop every tick;
- the net-equity circuit breaker is checked every tick, not only at the daily close;
- write-ahead order intents with deterministic client ids, so a crash or a timeout never
  double-buys: the next tick asks the venue what happened before doing anything else;
- reconciliation against venue balances; any mismatch halts new entries and alerts;
- a kill switch file, honoured every tick.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from tb.backtest.costs import CostAssumptions
from tb.backtest.swing_portfolio import AssetInputs, _choose
from tb.execution.alerts import LogNotifier, Notifier
from tb.execution.config import LiveConfig
from tb.execution.live_signals import (
    series_from_klines,
    signals_at,
    volume_confirmed,
    with_volume_gate,
)
from tb.execution.market_data import Kline, PublicMarketData
from tb.execution.models import (
    Broker,
    BrokerError,
    OrderRejected,
    OrderResult,
    OrderStatus,
    SymbolRules,
)
from tb.execution.state import StateStore
from tb.research.swing_data import SwingSeries
from tb.risk.account import AccountCircuitBreaker, SafetyState
from tb.risk.config import (
    AssetDefinition,
    PolicyBundle,
    SpotSymbolRules,
    effective_risk_limits,
)
from tb.risk.holding import holding_deadline
from tb.risk.manager import EntryRequest, RiskManager, RiskState
from tb.strategies.signals import (
    chandelier_exit,
    initial_exit_plan,
    passes_cost_filter,
    round_trip_cost,
)
from tb.strategies.swing_rotation import STRATEGY_NAME, TRAIL_ATR, DaySignals

logger = logging.getLogger("tb.execution.engine")

KILL_FILE = "KILL"
_STATE_KEY = "engine"
_PENDING_GRACE = timedelta(minutes=2)
_SNAPSHOT_EVERY = timedelta(minutes=5)
_GOLD = "XAUTUSDT"


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def _dt(value: Any) -> datetime | None:
    return None if value is None else datetime.fromisoformat(str(value))


@dataclass
class Position:
    symbol: str
    quantity: Decimal
    entry_price: Decimal
    cash_out: Decimal
    stop: Decimal
    risk_amount: Decimal
    entered_at: datetime
    deadline: datetime
    highest_close: Decimal
    stop_client_id: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "quantity": str(self.quantity),
            "entry_price": str(self.entry_price),
            "cash_out": str(self.cash_out),
            "stop": str(self.stop),
            "risk_amount": str(self.risk_amount),
            "entered_at": _iso(self.entered_at),
            "deadline": _iso(self.deadline),
            "highest_close": str(self.highest_close),
            "stop_client_id": self.stop_client_id,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Position:
        entered, deadline = _dt(data["entered_at"]), _dt(data["deadline"])
        assert entered is not None and deadline is not None
        return cls(
            symbol=data["symbol"],
            quantity=Decimal(data["quantity"]),
            entry_price=Decimal(data["entry_price"]),
            cash_out=Decimal(data["cash_out"]),
            stop=Decimal(data["stop"]),
            risk_amount=Decimal(data["risk_amount"]),
            entered_at=entered,
            deadline=deadline,
            highest_close=Decimal(data["highest_close"]),
            stop_client_id=data.get("stop_client_id"),
        )


@dataclass
class EngineState:
    cash: Decimal
    safety: SafetyState
    position: Position | None = None
    last_decision_close: datetime | None = None
    pending: dict[str, Any] | None = None
    halted: str | None = None
    seq: int = 0
    entries_by_day: dict[str, int] = field(default_factory=dict)
    last_snapshot: datetime | None = None
    exit_requested: str | None = None
    daily_attempt: dict[str, Any] | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "cash": str(self.cash),
            "safety": self.safety.model_dump(mode="json"),
            "position": None if self.position is None else self.position.to_json(),
            "last_decision_close": _iso(self.last_decision_close),
            "pending": self.pending,
            "halted": self.halted,
            "seq": self.seq,
            "entries_by_day": self.entries_by_day,
            "last_snapshot": _iso(self.last_snapshot),
            "exit_requested": self.exit_requested,
            "daily_attempt": self.daily_attempt,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> EngineState:
        return cls(
            cash=Decimal(data["cash"]),
            safety=SafetyState.model_validate(data["safety"]),
            position=None if data["position"] is None else Position.from_json(data["position"]),
            last_decision_close=_dt(data.get("last_decision_close")),
            pending=data.get("pending"),
            halted=data.get("halted"),
            seq=int(data.get("seq", 0)),
            entries_by_day=dict(data.get("entries_by_day", {})),
            last_snapshot=_dt(data.get("last_snapshot")),
            exit_requested=data.get("exit_requested"),
            daily_attempt=data.get("daily_attempt"),
        )


class TradingEngine:
    """Owns one mode's state database; ``tick()`` is safe to call at any frequency."""

    def __init__(
        self,
        config: LiveConfig,
        broker: Broker,
        market: PublicMarketData,
        store: StateStore,
        bundle: PolicyBundle,
        *,
        state_dir: Path,
        notifier: Notifier | None = None,
    ) -> None:
        self.config = config
        self.broker = broker
        self.market = market
        self.store = store
        self.bundle = bundle
        self.state_dir = state_dir
        self.notifier = notifier or LogNotifier()
        self.trial = config.strategy.trial()
        raw = store.get(_STATE_KEY)
        self.state: EngineState | None = None if raw is None else EngineState.from_json(raw)

    # ---- persistence and journal ------------------------------------------------------
    def _save(self) -> None:
        assert self.state is not None
        self.store.put(_STATE_KEY, self.state.to_json())

    def _event(self, now: datetime, kind: str, alert: bool = False, **detail: Any) -> None:
        self.store.event(now, kind, detail)
        logger.info("%s %s", kind, detail)
        if alert:
            text = f"[{self.config.mode.value}] {kind}: " + ", ".join(
                f"{k}={v}" for k, v in detail.items()
            )
            self.notifier.send(text)

    def _client_id(self, now: datetime, purpose: str) -> str:
        assert self.state is not None
        self.state.seq += 1
        return f"tb{self.config.mode.value[0]}{now:%y%m%d%H%M}{purpose}{self.state.seq}"

    # ---- policy helpers ---------------------------------------------------------------
    def _asset(self, symbol: str) -> AssetDefinition:
        asset = self.bundle.registry.asset(symbol)
        if asset is None:
            raise ValueError(f"unregistered asset {symbol}")
        return asset

    def _costs(self, symbol: str) -> CostAssumptions:
        return CostAssumptions.from_asset(self._asset(symbol))

    def _risk_manager(self, symbol: str, rules: SymbolRules) -> RiskManager:
        """The unchanged RiskManager, with this venue's live lot and notional filters."""
        venue_rules = SpotSymbolRules(
            tick_size=rules.tick_size,
            min_qty=rules.min_qty,
            step_size=rules.step_size,
            min_notional=rules.min_notional if rules.min_notional > 0 else None,
        )
        assets = tuple(
            a.model_copy(update={"exchange_rules": venue_rules}) if a.symbol == symbol else a
            for a in self.bundle.registry.assets
        )
        registry = self.bundle.registry.model_copy(update={"assets": assets})
        return RiskManager(self.bundle.model_copy(update={"registry": registry}))

    def kill_requested(self) -> str | None:
        path = self.state_dir / KILL_FILE
        if not path.exists():
            return None
        text = path.read_text(encoding="utf-8").strip().lower()
        return "flatten" if "flatten" in text else "kill"

    # ---- lifecycle ----------------------------------------------------------------------
    def _initialise(self, now: datetime) -> EngineState:
        quote = self.broker.balances().get("USDT")
        available = Decimal(0) if quote is None else quote.free
        cash = min(self.config.capital_cap_usdt, available)
        if cash <= 0:
            raise BrokerError("no USDT available to allocate to the bot")
        state = EngineState(
            cash=cash, safety=SafetyState(day=now.date(), day_start=cash, peak=cash)
        )
        self.state = state
        self._save()
        self._event(now, "bot_started", alert=True, cash=cash, broker=self.broker.name)
        return state

    def tick(self, now: datetime | None = None) -> None:
        """Run one complete cycle; raises BrokerError only when the venue is unreachable."""
        now = self.broker.server_time() if now is None else now
        state = self.state or self._initialise(now)
        self.broker.sync(now)
        if not self._resolve_pending(now):
            self._save()
            return  # an order's outcome is still unknown; do nothing else this tick
        self._check_stop(now)
        self._reconcile(now)
        if state.position is not None and state.exit_requested is not None:
            self._exit(now, state.exit_requested)  # retry an exit that did not complete
        if self.kill_requested() == "flatten" and state.position is not None:
            self._exit(now, "kill_switch_flatten")
        self._mark_and_guard(now)
        if state.position is not None and now >= state.position.deadline:
            self._exit(now, "max_holding_days")
        latest_close = now.replace(hour=0, minute=0, second=0, microsecond=0)
        due = now >= latest_close + timedelta(seconds=self.config.decision_delay_seconds)
        if due and (state.last_decision_close is None or latest_close > state.last_decision_close):
            self._daily(latest_close, now)
        if state.last_snapshot is None or now - state.last_snapshot >= _SNAPSHOT_EVERY:
            position_value = self._position_value() if state.position else Decimal(0)
            self.store.record_equity(now, state.cash + position_value, state.cash, position_value)
            state.last_snapshot = now
        self._save()

    # ---- order recovery -----------------------------------------------------------------
    def _resolve_pending(self, now: datetime) -> bool:
        """Settle a write-ahead order intent. Returns False while its outcome is unknown."""
        state = self.state
        assert state is not None
        pending = state.pending
        if pending is None:
            return True
        result = self.broker.get_order(pending["symbol"], pending["client_id"])
        created = _dt(pending["created_at"])
        assert created is not None
        if result is None:
            if now - created < _PENDING_GRACE:
                return False
            self._event(now, "order_never_reached_venue", **pending)
            state.pending = None
            return True
        if result.status.is_open:
            return False
        state.pending = None
        if result.executed_qty > 0:
            if pending["purpose"] == "entry":
                self._apply_entry(now, result, Decimal(pending["planned_stop"]))
            else:
                self._book_exit(now, [result], str(pending.get("reason", "exit")))
        return True

    # ---- protection ---------------------------------------------------------------------
    def _check_stop(self, now: datetime) -> None:
        state = self.state
        assert state is not None
        pos = state.position
        if pos is None:
            return
        if pos.stop_client_id is None:
            self._place_stop(now, pos)
            return
        result = self.broker.get_order(pos.symbol, pos.stop_client_id)
        if result is None:
            self._place_stop(now, pos)  # the stop never reached the venue
        elif result.status is OrderStatus.FILLED:
            self._book_exit(now, [result], "stop")
        elif not result.status.is_open:
            self._event(now, "stop_order_gone", alert=True, status=result.status.value)
            if result.executed_qty > 0:
                self._exit(now, "stop_partial", already=[result])
            else:
                self._place_stop(now, pos)

    def _place_stop(self, now: datetime, pos: Position) -> None:
        rules = self.broker.rules(pos.symbol)
        stop = rules.floor_price(pos.stop)
        buffer = 1 - self.config.stop_limit_buffer_bps / Decimal(10000)
        limit = rules.floor_price(stop * buffer)
        client_id = self._client_id(now, "S")
        pos.stop_client_id = client_id
        self._save()  # write-ahead: a crash after sending is recovered by get_order
        try:
            self.broker.place_stop(pos.symbol, pos.quantity, stop, limit, client_id)
        except OrderRejected as exc:
            pos.stop_client_id = None
            self._event(now, "stop_rejected", alert=True, reason=str(exc), code=exc.code)
            if "trigger" in str(exc).lower():
                self._exit(now, "stop_already_crossed")
            return
        self._event(now, "stop_placed", symbol=pos.symbol, stop=stop, limit=limit)

    def _position_value(self) -> Decimal:
        state = self.state
        assert state is not None and state.position is not None
        pos = state.position
        costs = self._costs(pos.symbol)
        value = pos.quantity * costs.exit_price(self.broker.ticker(pos.symbol).bid)
        return value - costs.fee(value)

    def _mark_and_guard(self, now: datetime) -> None:
        """Mark liquidation equity, run the circuit breaker and the bot-side backup stop."""
        state = self.state
        assert state is not None
        value = Decimal(0)
        if state.position is not None:
            pos = state.position
            bid = self.broker.ticker(pos.symbol).bid
            if bid <= pos.stop:
                self._exit(now, "stop_backup")
            else:
                value = self._position_value()
        circuit = AccountCircuitBreaker(state.safety, self.bundle.risk.limits)
        breach = circuit.observe(now, state.cash + value)
        state.safety = circuit.state
        if breach is not None and state.position is not None:
            self._event(now, "circuit_breaker", alert=True, reason=breach)
            self._exit(now, f"circuit_{breach}")

    def _reconcile(self, now: datetime) -> None:
        state = self.state
        assert state is not None
        if state.position is None:
            return
        rules = self.broker.rules(state.position.symbol)
        held = self.broker.balances().get(rules.base_asset)
        total = Decimal(0) if held is None else held.total
        if total < state.position.quantity:
            reason = (
                f"venue holds {total} {rules.base_asset}, bot expects {state.position.quantity}"
            )
            if state.halted != reason:
                state.halted = reason
                self._event(now, "reconcile_mismatch_halt", alert=True, detail=reason)

    # ---- daily decision -----------------------------------------------------------------
    def _klines(self) -> dict[str, tuple[list[Kline], list[Kline]]]:
        return {
            s: (self.market.klines(s, "1d", limit=1000), self.market.klines(s, "1w", limit=200))
            for s in self.config.symbols
        }

    def _daily(self, day_close: datetime, now: datetime) -> None:
        state = self.state
        assert state is not None
        data = self._klines()
        signals: dict[str, DaySignals] = {}
        inputs: dict[str, AssetInputs] = {}
        series_by: dict[str, SwingSeries] = {}
        for symbol, (daily, weekly) in data.items():
            series = series_from_klines(symbol, daily, weekly, now=now)
            sig = signals_at(series, day_close)
            if sig is not None and self.config.strategy.volume_confirm:
                sig = with_volume_gate(sig, volume_confirmed(daily, day_close))
            series_by[symbol] = series
            if sig is not None:
                signals[symbol] = sig
                inputs[symbol] = AssetInputs(
                    {}, {day_close: sig}, series.swing_lows, self._costs(symbol)
                )
        summary = {
            s: {
                "trend": sig.trend,
                "momentum": None
                if sig.momentum is None
                else str(sig.momentum.quantize(Decimal("0.0001"))),
                "fires": sorted("/".join(f) for f in sig.fires),
                "close": str(sig.close),
            }
            for s, sig in signals.items()
        }
        attempt = state.daily_attempt
        if attempt is None or attempt.get("close") != _iso(day_close):
            # Remember what was true at this close, so a retried tick never re-trails or
            # enters on the same day a position was closed (the backtest cannot either).
            attempt = {"close": _iso(day_close), "flat": state.position is None, "managed": False}
            state.daily_attempt = attempt
            self._save()
        flat_at_close = bool(attempt["flat"])
        # ---- position management at the close (trail, trend loss) ----
        if state.position is not None and not attempt["managed"]:
            pos = state.position
            sig = signals.get(pos.symbol)
            if sig is not None and sig.atr14 is not None:
                pos.highest_close = max(pos.highest_close, sig.close)
                trail = chandelier_exit(
                    previous_stop=pos.stop,
                    highest_close=pos.highest_close,
                    atr14=sig.atr14,
                    current_mark=sig.close,
                    atr_multiple=TRAIL_ATR,
                )
                if trail.close_required or not sig.trend:
                    self._exit(now, "trail_hit_at_close" if trail.close_required else "trend_lost")
                elif trail.stop > pos.stop:
                    self._raise_stop(now, pos, trail.stop)
        attempt["managed"] = True
        self._save()
        # ---- entry decision ----
        candidate = _choose(self.trial, day_close, inputs, None, 0.0) if flat_at_close else None
        halted = self._entry_block_reason(now)
        skip: str | None
        if not flat_at_close:
            skip = "position_open_at_close"
        elif state.position is not None or state.pending is not None:
            skip = "position_open"  # e.g. a retried tick after an entry already filled
        elif candidate is None:
            skip = "no_qualifying_signal"
        elif halted is not None:
            skip = halted
        elif now - day_close > timedelta(minutes=self.config.entry_window_minutes):
            skip = "missed_entry_window"
        else:
            skip = self._try_entry(
                now, day_close, candidate, signals[candidate], series_by[candidate]
            )
        chosen = candidate
        state.last_decision_close = day_close
        self._event(
            now,
            "daily_decision",
            alert=chosen is not None and skip is None,
            close=_iso(day_close),
            chosen=chosen,
            skipped=skip,
            signals=summary,
        )

    def _entry_block_reason(self, now: datetime) -> str | None:
        state = self.state
        assert state is not None
        if self.kill_requested() is not None:
            return "kill_switch"
        if state.halted is not None:
            return "halted"
        if state.safety.peak_halted:
            return "peak_drawdown_halt"
        if state.safety.daily_halted and state.safety.day == now.date():
            return "daily_loss_halt"
        return None

    def _try_entry(
        self,
        now: datetime,
        day_close: datetime,
        symbol: str,
        sig: DaySignals,
        series: SwingSeries,
    ) -> str | None:
        """Plan, size and send one entry; returns a skip reason or None when sent."""
        asset = self._asset(symbol)
        if STRATEGY_NAME not in asset.allowed_strategies:
            return "strategy_not_allowed_for_asset"
        if symbol == _GOLD and day_close.weekday() >= 5:
            return "xaut_weekend_entry_blocked"
        assert sig.atr14 is not None
        try:
            plan = initial_exit_plan(
                symbol=symbol,
                entry=sig.close,
                atr14=sig.atr14,
                as_of=day_close,
                swing_lows=series.swing_lows,
                stop_atr_multiple=self.trial.stop_k,
                target_r=None,
            )
        except ValueError:
            return "invalid_stop_plan"
        costs = self._costs(symbol)
        hurdle = round_trip_cost(
            entry=sig.close,
            fee_bps=costs.fee_bps,
            quoted_spread_bps=costs.spread_bps,
            slippage_bps=costs.slippage_bps,
            multiplier=costs.stress_multiplier,
        )
        if not passes_cost_filter(entry=sig.close, atr14=sig.atr14, round_trip=hurdle):
            return "cost_filter"
        return self._enter(now, symbol, plan.stop)

    def _enter(self, now: datetime, symbol: str, planned_stop: Decimal) -> str | None:
        state = self.state
        assert state is not None
        if state.position is not None or state.pending is not None:
            return "position_open"
        rules = self.broker.rules(symbol)
        costs = self._costs(symbol)
        ticker = self.broker.ticker(symbol)
        estimated_fill = costs.entry_price(ticker.mid)
        if planned_stop >= estimated_fill:
            return "stop_at_or_above_fill"
        quote = self.broker.balances().get(rules.quote_asset)
        quote_free = Decimal(0) if quote is None else quote.free
        today = now.date().isoformat()
        decision = self._risk_manager(symbol, rules).evaluate_entry(
            EntryRequest(
                symbol=symbol,
                timestamp=now,
                entry_price=estimated_fill,
                stop_price=planned_stop,
                price_is_fill=True,
            ),
            RiskState(
                equity=state.cash,
                cash=min(state.cash, quote_free),
                current_exposure=Decimal(0),
                current_holdings=Decimal(0),
                # flat here (guarded above), so cash is the whole equity and its change since
                # the day's anchor is realised P&L
                realized_pnl_day=state.cash - state.safety.day_start,
                start_of_day_equity=state.safety.day_start,
                completed_trades_today=state.entries_by_day.get(today, 0),
                kill_switch=self.kill_requested() is not None,
                peak_equity=state.safety.peak,
                open_positions=0,
            ),
            costs=costs,
        )
        if not decision.approved:
            return f"risk_rejected:{decision.reason_code}"
        quantity = rules.floor_qty(decision.quantity)
        if quantity < rules.min_qty or quantity * ticker.ask < rules.min_notional:
            return "below_exchange_minimum"
        client_id = self._client_id(now, "E")
        state.pending = {
            "purpose": "entry",
            "client_id": client_id,
            "symbol": symbol,
            "quantity": str(quantity),
            "planned_stop": str(planned_stop),
            "created_at": _iso(now),
        }
        self._save()  # write-ahead before the order leaves
        try:
            result = self.broker.market_buy(symbol, quantity, client_id)
        except OrderRejected as exc:
            state.pending = None
            self._event(now, "entry_rejected_by_venue", alert=True, reason=str(exc))
            return "venue_rejected"
        state.pending = None
        self._apply_entry(now, result, planned_stop)
        return None

    def _apply_entry(self, now: datetime, result: OrderResult, planned_stop: Decimal) -> None:
        state = self.state
        assert state is not None
        if result.executed_qty <= 0:
            return
        rules = self.broker.rules(result.symbol)
        costs = self._costs(result.symbol)
        net = result.executed_qty - result.commission_base
        quantity = rules.floor_qty(net)
        cash_out = result.quote_qty + result.commission_quote
        state.cash -= cash_out
        fill = result.avg_price or Decimal(0)
        stop_px = costs.exit_price(planned_stop)
        risk_amount = max(
            cash_out - quantity * stop_px + costs.fee(quantity * stop_px), Decimal("0.00000001")
        )
        limits = effective_risk_limits(self._asset(result.symbol), self.bundle.risk.limits)
        state.position = Position(
            symbol=result.symbol,
            quantity=quantity,
            entry_price=fill,
            cash_out=cash_out,
            stop=planned_stop,
            risk_amount=risk_amount,
            entered_at=now,
            deadline=holding_deadline(now, limits),
            highest_close=fill,
        )
        today = now.date().isoformat()
        state.entries_by_day[today] = state.entries_by_day.get(today, 0) + 1
        self._event(
            now,
            "entry_filled",
            alert=True,
            symbol=result.symbol,
            quantity=quantity,
            price=fill,
            stop=planned_stop,
            cash_out=cash_out,
        )
        self._save()
        if fill <= planned_stop:
            self._exit(now, "filled_below_stop")
            return
        self._place_stop(now, state.position)

    def _raise_stop(self, now: datetime, pos: Position, new_stop: Decimal) -> None:
        """Never loosen: cancel the resting stop, then rest a higher one."""
        if new_stop <= pos.stop:
            return
        if pos.stop_client_id is not None:
            cancelled = self.broker.cancel(pos.symbol, pos.stop_client_id)
            if cancelled is not None and cancelled.executed_qty > 0:
                if cancelled.status is OrderStatus.FILLED:
                    self._book_exit(now, [cancelled], "stop")
                else:
                    self._exit(now, "stop_partial", already=[cancelled])
                return
        old = pos.stop
        pos.stop = new_stop
        pos.stop_client_id = None
        self._event(now, "stop_raised", symbol=pos.symbol, old=old, new=new_stop)
        self._place_stop(now, pos)

    def _exit(self, now: datetime, reason: str, already: list[OrderResult] | None = None) -> None:
        """Sell the bot's whole position at market (after pulling its resting stop)."""
        state = self.state
        assert state is not None
        pos = state.position
        if pos is None:
            return
        state.exit_requested = reason
        fills = list(already or [])
        if pos.stop_client_id is not None and not fills:
            cancelled = self.broker.cancel(pos.symbol, pos.stop_client_id)
            pos.stop_client_id = None
            if cancelled is not None and cancelled.executed_qty > 0:
                fills.append(cancelled)
                if cancelled.status is OrderStatus.FILLED:
                    self._book_exit(now, fills, "stop")
                    return
        rules = self.broker.rules(pos.symbol)
        remaining = rules.floor_qty(pos.quantity - sum((f.executed_qty for f in fills), Decimal(0)))
        if remaining > 0:
            client_id = self._client_id(now, "X")
            state.pending = {
                "purpose": "exit",
                "client_id": client_id,
                "symbol": pos.symbol,
                "quantity": str(remaining),
                "reason": reason,
                "created_at": _iso(now),
            }
            self._save()
            try:
                fills.append(self.broker.market_sell(pos.symbol, remaining, client_id))
            except OrderRejected as exc:
                state.pending = None
                halt = f"exit failed: {exc}"
                if state.halted != halt:
                    state.halted = halt
                    self._event(now, "exit_rejected_halt", alert=True, reason=str(exc))
                self._save()
                return
            state.pending = None
        self._book_exit(now, fills, reason)

    def _book_exit(self, now: datetime, fills: list[OrderResult], reason: str) -> None:
        state = self.state
        assert state is not None
        pos = state.position
        if pos is None:
            return
        sold = sum((f.executed_qty for f in fills), Decimal(0))
        proceeds = sum(
            (
                f.quote_qty - f.commission_quote - f.commission_base * (f.avg_price or 0)
                for f in fills
            ),
            Decimal(0),
        )
        state.cash += proceeds
        pnl = proceeds - pos.cash_out
        exit_price = (sum((f.quote_qty for f in fills), Decimal(0)) / sold) if sold else Decimal(0)
        trade = {
            "symbol": pos.symbol,
            "entered_at": pos.entered_at,
            "exited_at": now,
            "quantity": sold,
            "entry_price": pos.entry_price,
            "exit_price": exit_price,
            "pnl": pnl,
            "r_multiple": pnl / pos.risk_amount,
            "reason": reason,
        }
        self.store.record_trade(trade)
        state.position = None
        state.exit_requested = None
        self._event(
            now,
            "exit_filled",
            alert=True,
            symbol=pos.symbol,
            reason=reason,
            price=exit_price,
            pnl=pnl.quantize(Decimal("0.01")),
            r=(pnl / pos.risk_amount).quantize(Decimal("0.01")),
        )
        self._save()

    # ---- reporting ----------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        state = self.state
        if state is None:
            return {"mode": self.config.mode.value, "started": False}
        return {
            "mode": self.config.mode.value,
            "broker": self.broker.name,
            "started": True,
            "cash": str(state.cash),
            "position": None if state.position is None else state.position.to_json(),
            "last_decision_close": _iso(state.last_decision_close),
            "halted": state.halted,
            "kill": self.kill_requested(),
            "safety": state.safety.model_dump(mode="json"),
            "pending_order": state.pending,
            "trades": len(self.store.trades()),
            "operating_days": self.store.operating_days(),
        }


def reset_halt(engine: TradingEngine, now: datetime, *, clear_peak: bool = False) -> None:
    """Owner action: clear a reconcile/exit halt (and, explicitly, the peak-drawdown latch)."""
    state = engine.state
    if state is None:
        return
    state.halted = None
    if clear_peak:
        equity = state.cash
        state.safety = SafetyState(day=now.date(), day_start=equity, peak=equity)
    engine._save()
    engine._event(now, "owner_reset_halt", alert=True, clear_peak=clear_peak)
