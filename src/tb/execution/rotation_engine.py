"""Paper-only engine for the crypto/gold trend rotation (D-0079 rule, D-0080 owner limits).

Every Friday 00:00 UTC close it sells everything it holds, then buys the week's targets
(``tb.strategies.trend_rotation``): up to four positions, each sized by the unchanged
RiskManager at the configured risk per trade and never above its weight, each with a resting
stop 1.5 ATR below entry. Other days it only protects: stops, the net-equity circuit breaker
(15% peak halt for this paper account, 2% daily loss as everywhere), the 10-day holding cap
and the kill switch. Same crash-safety as the main engine: write-ahead order intents with
deterministic client ids, resolved by asking the venue before anything else.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from tb.backtest.costs import CostAssumptions
from tb.execution.alerts import LogNotifier, Notifier
from tb.execution.config import LiveConfig, Mode
from tb.execution.engine import KILL_FILE, Position
from tb.execution.market_data import PublicMarketData
from tb.execution.models import Broker, BrokerError, OrderRejected, OrderResult, OrderStatus
from tb.execution.state import StateStore
from tb.risk.account import AccountCircuitBreaker, SafetyState
from tb.risk.config import (
    AssetDefinition,
    PaperRotationLimits,
    PolicyBundle,
    SpotSymbolRules,
    effective_risk_limits,
)
from tb.risk.holding import holding_deadline
from tb.risk.manager import EntryRequest, RiskManager, RiskState
from tb.strategies import trend_rotation as rule

logger = logging.getLogger("tb.execution.rotation")

_STATE_KEY = "engine"
_PENDING_GRACE = timedelta(minutes=2)
_SNAPSHOT_EVERY = timedelta(minutes=5)
_TINY = Decimal("0.00000001")


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def _dt(value: Any) -> datetime | None:
    return None if value is None else datetime.fromisoformat(str(value))


def rotation_bundle(bundle: PolicyBundle, config: LiveConfig) -> PolicyBundle:
    """The policy with this paper account's owner-approved limits (validated, never looser
    than PaperRotationLimits allows); every other limit is the global one."""
    values = bundle.risk.limits.model_dump()
    if config.strategy.max_open_positions is not None:
        values["max_open_positions"] = config.strategy.max_open_positions
    if config.strategy.max_peak_drawdown_pct is not None:
        values["max_peak_drawdown_pct"] = config.strategy.max_peak_drawdown_pct
    limits = PaperRotationLimits.model_validate(values)
    risk = bundle.risk.model_copy(update={"limits": limits})
    return bundle.model_copy(update={"risk": risk})


@dataclass
class RotationState:
    cash: Decimal
    safety: SafetyState
    positions: dict[str, Position] = field(default_factory=dict)
    last_decision_close: datetime | None = None
    pending: dict[str, Any] | None = None
    halted: str | None = None
    seq: int = 0
    entries_by_day: dict[str, int] = field(default_factory=dict)
    last_snapshot: datetime | None = None
    exit_requested: dict[str, str] = field(default_factory=dict)
    week: dict[str, Any] | None = None  # progress of the current weekly rebalance

    def to_json(self) -> dict[str, Any]:
        return {
            "strategy": rule.STRATEGY_NAME,
            "cash": str(self.cash),
            "safety": self.safety.model_dump(mode="json"),
            "positions": {s: p.to_json() for s, p in self.positions.items()},
            "last_decision_close": _iso(self.last_decision_close),
            "pending": self.pending,
            "halted": self.halted,
            "seq": self.seq,
            "entries_by_day": self.entries_by_day,
            "last_snapshot": _iso(self.last_snapshot),
            "exit_requested": self.exit_requested,
            "week": self.week,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RotationState:
        if data.get("strategy") != rule.STRATEGY_NAME:
            raise ValueError("state folder belongs to another strategy")
        return cls(
            cash=Decimal(data["cash"]),
            safety=SafetyState.model_validate(data["safety"]),
            positions={s: Position.from_json(p) for s, p in data["positions"].items()},
            last_decision_close=_dt(data.get("last_decision_close")),
            pending=data.get("pending"),
            halted=data.get("halted"),
            seq=int(data.get("seq", 0)),
            entries_by_day=dict(data.get("entries_by_day", {})),
            last_snapshot=_dt(data.get("last_snapshot")),
            exit_requested=dict(data.get("exit_requested", {})),
            week=data.get("week"),
        )


class RotationEngine:
    """One paper account's rotation; ``tick()`` is safe to call at any frequency."""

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
        if config.mode is not Mode.PAPER or config.account is None:
            raise ValueError("the trend rotation runs only as an extra paper account")
        if config.strategy.name != rule.STRATEGY_NAME:
            raise ValueError("RotationEngine needs strategy trend_rotation")
        missing = set(rule.SYMBOLS) - set(config.symbols)
        if missing:
            raise ValueError(f"trend_rotation needs symbols {sorted(missing)}")
        self.config = config
        self.broker = broker
        self.market = market
        self.store = store
        self.bundle = rotation_bundle(bundle, config)
        self.state_dir = state_dir
        self.notifier = notifier or LogNotifier()
        raw = store.get(_STATE_KEY)
        self.state: RotationState | None = None if raw is None else RotationState.from_json(raw)

    # ---- persistence and journal ------------------------------------------------------
    def _save(self) -> None:
        assert self.state is not None
        self.store.put(_STATE_KEY, self.state.to_json())

    def _event(self, now: datetime, kind: str, alert: bool = False, **detail: Any) -> None:
        self.store.event(now, kind, detail)
        logger.info("%s %s", kind, detail)
        if alert:
            text = f"[paper-{self.config.account}] {kind}: " + ", ".join(
                f"{k}={v}" for k, v in detail.items()
            )
            self.notifier.send(text)

    def _client_id(self, now: datetime, purpose: str) -> str:
        assert self.state is not None
        self.state.seq += 1
        return f"tbr{now:%y%m%d%H%M}{purpose}{self.state.seq}"

    # ---- policy helpers ---------------------------------------------------------------
    def _asset(self, symbol: str) -> AssetDefinition:
        asset = self.bundle.registry.asset(symbol)
        if asset is None:
            raise ValueError(f"unregistered asset {symbol}")
        return asset

    def _costs(self, symbol: str) -> CostAssumptions:
        return CostAssumptions.from_asset(self._asset(symbol))

    def _risk_manager(self, symbol: str) -> RiskManager:
        rules = self.broker.rules(symbol)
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
    def _initialise(self, now: datetime) -> RotationState:
        quote = self.broker.balances().get("USDT")
        available = Decimal(0) if quote is None else quote.free
        cash = min(self.config.capital_cap_usdt, available)
        if cash <= 0:
            raise BrokerError("no USDT available to allocate to the bot")
        state = RotationState(
            cash=cash, safety=SafetyState(day=now.date(), day_start=cash, peak=cash)
        )
        self.state = state
        self._save()
        self._event(now, "bot_started", alert=True, cash=cash, strategy=rule.STRATEGY_NAME)
        return state

    def tick(self, now: datetime | None = None) -> None:
        now = self.broker.server_time() if now is None else now
        state = self.state or self._initialise(now)
        self.broker.sync(now)
        if not self._resolve_pending(now):
            self._save()
            return
        for symbol in list(state.positions):
            self._check_stop(now, symbol)
        self._reconcile(now)
        for symbol, reason in list(state.exit_requested.items()):
            if symbol in state.positions:
                self._exit(now, symbol, reason)
        if self.kill_requested() == "flatten":
            self._exit_all(now, "kill_switch_flatten")
        self._mark_and_guard(now)
        for symbol, pos in list(state.positions.items()):
            if now >= pos.deadline:
                self._exit(now, symbol, "max_holding_days")
        latest_close = now.replace(hour=0, minute=0, second=0, microsecond=0)
        due = now >= latest_close + timedelta(seconds=self.config.decision_delay_seconds)
        if due and (state.last_decision_close is None or latest_close > state.last_decision_close):
            self._daily(latest_close, now)
        if state.last_snapshot is None or now - state.last_snapshot >= _SNAPSHOT_EVERY:
            held = self._holdings_value()
            self.store.record_equity(now, state.cash + held, state.cash, held)
            state.last_snapshot = now
        self._save()

    # ---- order recovery -----------------------------------------------------------------
    def _resolve_pending(self, now: datetime) -> bool:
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
                self._book_exit(now, pending["symbol"], [result], str(pending.get("reason")))
        return True

    # ---- protection ---------------------------------------------------------------------
    def _check_stop(self, now: datetime, symbol: str) -> None:
        state = self.state
        assert state is not None
        pos = state.positions.get(symbol)
        if pos is None:
            return
        if pos.stop_client_id is None:
            self._place_stop(now, pos)
            return
        result = self.broker.get_order(symbol, pos.stop_client_id)
        if result is None:
            self._place_stop(now, pos)
        elif result.status is OrderStatus.FILLED:
            self._book_exit(now, symbol, [result], "stop")
        elif not result.status.is_open:
            self._event(now, "stop_order_gone", alert=True, symbol=symbol, status=result.status)
            if result.executed_qty > 0:
                self._exit(now, symbol, "stop_partial", already=[result])
            else:
                self._place_stop(now, pos)

    def _place_stop(self, now: datetime, pos: Position) -> None:
        rules = self.broker.rules(pos.symbol)
        stop = rules.floor_price(pos.stop)
        buffer = 1 - self.config.stop_limit_buffer_bps / Decimal(10000)
        limit = rules.floor_price(stop * buffer)
        client_id = self._client_id(now, "S")
        pos.stop_client_id = client_id
        self._save()
        try:
            self.broker.place_stop(pos.symbol, pos.quantity, stop, limit, client_id)
        except OrderRejected as exc:
            pos.stop_client_id = None
            self._event(now, "stop_rejected", alert=True, symbol=pos.symbol, reason=str(exc))
            if "trigger" in str(exc).lower():
                self._exit(now, pos.symbol, "stop_already_crossed")
            return
        self._event(now, "stop_placed", symbol=pos.symbol, stop=stop, limit=limit)

    def _value(self, pos: Position) -> Decimal:
        costs = self._costs(pos.symbol)
        value = pos.quantity * costs.exit_price(self.broker.ticker(pos.symbol).bid)
        return value - costs.fee(value)

    def _holdings_value(self) -> Decimal:
        state = self.state
        assert state is not None
        return sum((self._value(p) for p in state.positions.values()), Decimal(0))

    def _mark_and_guard(self, now: datetime) -> None:
        state = self.state
        assert state is not None
        for symbol, pos in list(state.positions.items()):
            if self.broker.ticker(symbol).bid <= pos.stop:
                self._exit(now, symbol, "stop_backup")
        circuit = AccountCircuitBreaker(state.safety, self.bundle.risk.limits)
        breach = circuit.observe(now, state.cash + self._holdings_value())
        state.safety = circuit.state
        if breach is not None and state.positions:
            self._event(now, "circuit_breaker", alert=True, reason=breach)
            self._exit_all(now, f"circuit_{breach}")

    def _reconcile(self, now: datetime) -> None:
        state = self.state
        assert state is not None
        balances = self.broker.balances()
        for symbol, pos in state.positions.items():
            base = self.broker.rules(symbol).base_asset
            held = balances.get(base)
            total = Decimal(0) if held is None else held.total
            if total < pos.quantity:
                reason = f"venue holds {total} {base}, bot expects {pos.quantity}"
                if state.halted != reason:
                    state.halted = reason
                    self._event(now, "reconcile_mismatch_halt", alert=True, detail=reason)

    # ---- weekly decision ----------------------------------------------------------------
    def _views(self, day_close: datetime) -> dict[str, rule.AssetView | None]:
        return {
            s: rule.asset_view(self.market.klines(s, "1d", limit=1000), day_close)
            for s in rule.SYMBOLS
        }

    def _daily(self, day_close: datetime, now: datetime) -> None:
        state = self.state
        assert state is not None
        if not rule.is_decision_close(day_close):
            state.last_decision_close = day_close
            self._event(
                now,
                "daily_decision",
                close=_iso(day_close),
                skipped="not_decision_day",
                holding=sorted(state.positions),
            )
            return
        week = state.week
        if week is None or week.get("close") != _iso(day_close):
            week = {"close": _iso(day_close), "exited": False, "targets": None, "done": {}}
            state.week = week
            self._save()
        # 1. sell everything held from last week (stops and orders are pulled first), once:
        #    a retried tick after this week's entries must never sell them again
        if not week.get("exited"):
            self._exit_all(now, "weekly_rebalance")
            if state.positions or state.pending is not None:
                self._save()
                return  # an exit is still unresolved; the next tick retries
            week["exited"] = True
            self._save()
        # 2. the targets, computed once per week from completed bars only
        if week["targets"] is None:
            views = self._views(day_close)
            week["targets"] = {s: str(w) for s, w in rule.targets(views).items()}
            week["views"] = {
                s: None
                if v is None
                else {"close": str(v.close), "sma200": str(v.sma), "atr14": str(v.atr)}
                for s, v in views.items()
            }
            self._save()
        # 3. buy each target once
        block = self._entry_block_reason(now)
        late = now - day_close > timedelta(minutes=self.config.entry_window_minutes)
        for symbol, weight in week["targets"].items():
            if symbol in week["done"]:
                continue
            if state.pending is not None:
                self._save()
                return  # an entry is unresolved; continue next tick
            if block is not None:
                outcome: str | None = block
            elif late:
                outcome = "missed_entry_window"
            else:
                outcome = self._try_entry(now, day_close, symbol, Decimal(weight), week)
            week["done"][symbol] = outcome or "entered"
            self._save()
        state.last_decision_close = day_close
        self._event(
            now,
            "daily_decision",
            alert=True,
            close=_iso(day_close),
            targets=week["targets"],
            outcomes=week["done"],
            views=week.get("views"),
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
        self, now: datetime, day_close: datetime, symbol: str, weight: Decimal, week: dict[str, Any]
    ) -> str | None:
        state = self.state
        assert state is not None
        if symbol in state.positions:
            return "already_held"
        asset = self._asset(symbol)
        if rule.STRATEGY_NAME not in asset.allowed_strategies:
            return "strategy_not_allowed_for_asset"
        if symbol == rule.GOLD and day_close.weekday() >= 5:
            return "xaut_weekend_entry_blocked"
        view = week["views"][symbol]
        if view is None:
            return "no_view"
        planned_stop = Decimal(view["close"]) - rule.STOP_ATR * Decimal(view["atr14"])
        if planned_stop <= 0:
            return "invalid_stop_plan"
        rules = self.broker.rules(symbol)
        costs = self._costs(symbol)
        ticker = self.broker.ticker(symbol)
        estimated_fill = costs.entry_price(ticker.mid)
        if planned_stop >= estimated_fill:
            return "stop_at_or_above_fill"
        held_value = self._holdings_value()
        equity = state.cash + held_value
        quote = self.broker.balances().get(rules.quote_asset)
        quote_free = Decimal(0) if quote is None else quote.free
        today = now.date().isoformat()
        cap = weight * equity / estimated_fill
        if cap <= 0:
            return "no_weight"
        decision = self._risk_manager(symbol).evaluate_entry(
            EntryRequest(
                symbol=symbol,
                timestamp=now,
                entry_price=estimated_fill,
                stop_price=planned_stop,
                price_is_fill=True,
                requested_quantity=cap,
            ),
            RiskState(
                equity=equity,
                cash=min(state.cash, quote_free),
                current_exposure=held_value,
                current_holdings=Decimal(0),
                realized_pnl_day=equity - state.safety.day_start,
                start_of_day_equity=state.safety.day_start,
                completed_trades_today=state.entries_by_day.get(f"{today}:{symbol}", 0),
                kill_switch=self.kill_requested() is not None,
                peak_equity=state.safety.peak,
                open_positions=len(state.positions),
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
        self._save()
        try:
            result = self.broker.market_buy(symbol, quantity, client_id)
        except OrderRejected as exc:
            state.pending = None
            self._event(now, "entry_rejected_by_venue", alert=True, symbol=symbol, reason=str(exc))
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
        quantity = rules.floor_qty(result.executed_qty - result.commission_base)
        cash_out = result.quote_qty + result.commission_quote
        state.cash -= cash_out
        fill = result.avg_price or Decimal(0)
        stop_px = costs.exit_price(planned_stop)
        risk_amount = max(cash_out - quantity * stop_px + costs.fee(quantity * stop_px), _TINY)
        limits = effective_risk_limits(self._asset(result.symbol), self.bundle.risk.limits)
        pos = Position(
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
        state.positions[result.symbol] = pos
        key = f"{now.date().isoformat()}:{result.symbol}"
        state.entries_by_day[key] = state.entries_by_day.get(key, 0) + 1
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
            self._exit(now, result.symbol, "filled_below_stop")
            return
        self._place_stop(now, pos)

    # ---- exits --------------------------------------------------------------------------
    def _exit_all(self, now: datetime, reason: str) -> None:
        state = self.state
        assert state is not None
        for symbol in list(state.positions):
            if state.pending is not None:
                return  # one order at a time; the rest follow next tick
            self._exit(now, symbol, reason)

    def _exit(
        self, now: datetime, symbol: str, reason: str, already: list[OrderResult] | None = None
    ) -> None:
        state = self.state
        assert state is not None
        pos = state.positions.get(symbol)
        if pos is None:
            return
        state.exit_requested[symbol] = reason
        fills = list(already or [])
        if pos.stop_client_id is not None and not fills:
            cancelled = self.broker.cancel(symbol, pos.stop_client_id)
            pos.stop_client_id = None
            if cancelled is not None and cancelled.executed_qty > 0:
                fills.append(cancelled)
                if cancelled.status is OrderStatus.FILLED:
                    self._book_exit(now, symbol, fills, "stop")
                    return
        rules = self.broker.rules(symbol)
        remaining = rules.floor_qty(pos.quantity - sum((f.executed_qty for f in fills), Decimal(0)))
        if remaining > 0:
            client_id = self._client_id(now, "X")
            state.pending = {
                "purpose": "exit",
                "client_id": client_id,
                "symbol": symbol,
                "quantity": str(remaining),
                "reason": reason,
                "created_at": _iso(now),
            }
            self._save()
            try:
                fills.append(self.broker.market_sell(symbol, remaining, client_id))
            except OrderRejected as exc:
                state.pending = None
                halt = f"exit failed: {exc}"
                if state.halted != halt:
                    state.halted = halt
                    self._event(now, "exit_rejected_halt", alert=True, symbol=symbol)
                self._save()
                return
            state.pending = None
        self._book_exit(now, symbol, fills, reason)

    def _book_exit(self, now: datetime, symbol: str, fills: list[OrderResult], reason: str) -> None:
        state = self.state
        assert state is not None
        pos = state.positions.get(symbol)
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
        self.store.record_trade(
            {
                "symbol": symbol,
                "entered_at": pos.entered_at,
                "exited_at": now,
                "quantity": sold,
                "entry_price": pos.entry_price,
                "exit_price": exit_price,
                "pnl": pnl,
                "r_multiple": pnl / pos.risk_amount,
                "reason": reason,
            }
        )
        del state.positions[symbol]
        state.exit_requested.pop(symbol, None)
        self._event(
            now,
            "exit_filled",
            alert=True,
            symbol=symbol,
            reason=reason,
            price=exit_price,
            pnl=pnl.quantize(Decimal("0.01")),
            r=(pnl / pos.risk_amount).quantize(Decimal("0.01")),
        )
        self._save()

    def reset_halt(self, now: datetime, *, clear_peak: bool = False) -> None:
        """Owner action: clear a reconcile/exit halt (and, explicitly, the peak latch)."""
        state = self.state
        if state is None:
            return
        state.halted = None
        if clear_peak:
            equity = state.cash + self._holdings_value()
            state.safety = SafetyState(day=now.date(), day_start=equity, peak=equity)
        self._save()
        self._event(now, "owner_reset_halt", alert=True, clear_peak=clear_peak)

    # ---- reporting ----------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        state = self.state
        if state is None:
            return {"mode": self.config.mode.value, "started": False}
        return {
            "mode": self.config.mode.value,
            "account": self.config.account,
            "strategy": rule.STRATEGY_NAME,
            "started": True,
            "cash": str(state.cash),
            "positions": {s: p.to_json() for s, p in state.positions.items()},
            "last_decision_close": _iso(state.last_decision_close),
            "halted": state.halted,
            "kill": self.kill_requested(),
            "safety": state.safety.model_dump(mode="json"),
            "pending_order": state.pending,
            "trades": len(self.store.trades()),
            "operating_days": self.store.operating_days(),
        }
