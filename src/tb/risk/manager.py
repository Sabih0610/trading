"""Deterministic final-authority sizing and entry rejection manager."""

from __future__ import annotations

from datetime import datetime
from decimal import ROUND_DOWN, Decimal, localcontext
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tb.backtest.costs import CostAssumptions
from tb.risk.account import equity_breach
from tb.risk.config import (
    AssetDefinition,
    PolicyBundle,
    effective_risk_limits,
    load_policy_bundle,
)
from tb.risk.guards import (
    OrderIntent,
    OrderSide,
    RiskViolation,
    assert_long_only,
    assert_spot,
    assert_tradable,
    check_daily_loss,
    check_session,
    check_trade_count,
)


class RejectionCode(StrEnum):
    """Stable machine-readable entry rejection reasons."""

    KILL_SWITCH = "kill_switch"
    ENTRY_SIDE_INVALID = "entry_side_invalid"
    ASSET_POLICY = "asset_policy"
    MARKET_POLICY = "market_policy"
    SESSION_POLICY = "session_policy"
    DAILY_LOSS = "daily_loss"
    TRADE_COUNT = "trade_count"
    STOP_INVALID = "stop_invalid"
    NO_CAPACITY = "no_capacity"
    QUANTITY_FILTER = "quantity_filter"
    NOTIONAL_FILTER = "notional_filter"
    PEAK_DRAWDOWN = "peak_drawdown"
    POSITION_LIMIT = "position_limit"


class EntryRequest(BaseModel):
    """Facts required to size one proposed long-only entry."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    symbol: str
    side: OrderSide = OrderSide.BUY
    timestamp: datetime
    entry_price: Decimal = Field(gt=0)
    stop_price: Decimal = Field(gt=0)
    requested_quantity: Decimal | None = Field(default=None, gt=0)
    market: str = "spot"
    price_is_fill: bool = False


class RiskState(BaseModel):
    """Portfolio and daily state visible to deterministic risk checks."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    equity: Decimal = Field(gt=0)
    cash: Decimal = Field(ge=0)
    current_exposure: Decimal = Field(ge=0)
    current_holdings: Decimal = Field(ge=0)
    realized_pnl_day: Decimal
    start_of_day_equity: Decimal = Field(gt=0)
    completed_trades_today: int = Field(ge=0)
    kill_switch: bool = False
    peak_equity: Decimal | None = Field(default=None, gt=0)
    open_positions: int = Field(default=0, ge=0)


class RiskDecision(BaseModel):
    """Approved maximum quantity or an immutable rejection."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    approved: bool
    quantity: Decimal = Field(ge=0)
    risk_amount: Decimal = Field(ge=0)
    reason_code: RejectionCode | None = None
    detail: str | None = None


def _reject(code: RejectionCode, detail: str) -> RiskDecision:
    return RiskDecision(
        approved=False,
        quantity=Decimal("0"),
        risk_amount=Decimal("0"),
        reason_code=code,
        detail=detail,
    )


def _floor_divide(numerator: Decimal, denominator: Decimal) -> Decimal:
    """Positive capacity division cannot round a permitted quantity upward."""
    with localcontext() as context:
        context.rounding = ROUND_DOWN
        return numerator / denominator


def _step_quantity(quantity: Decimal, step: Decimal) -> Decimal:
    """Floor the step count, then preserve its exact lot-step product."""
    steps = _floor_divide(quantity, step).to_integral_value(rounding=ROUND_DOWN)
    with localcontext() as context:
        context.rounding = ROUND_DOWN
        context.prec = max(context.prec, len(steps.as_tuple().digits) + len(step.as_tuple().digits))
        return steps * step


def _round_quantity(quantity: Decimal, asset: AssetDefinition) -> Decimal:
    rules = asset.exchange_rules
    if rules is None or rules.step_size is None:
        with localcontext() as context:
            context.rounding = ROUND_DOWN
            return +quantity
    return _step_quantity(quantity, rules.step_size)


class RiskManager:
    """Apply every hard policy and return a non-overridable entry ceiling."""

    def __init__(self, bundle: PolicyBundle | None = None) -> None:
        self.bundle = load_policy_bundle() if bundle is None else bundle

    def evaluate_entry(
        self, request: EntryRequest, state: RiskState, *, costs: CostAssumptions | None = None
    ) -> RiskDecision:
        """Approve the maximum safe buy quantity or return one reason code."""

        if state.kill_switch:
            return _reject(RejectionCode.KILL_SWITCH, "Kill switch is active")
        if request.side is not OrderSide.BUY:
            return _reject(RejectionCode.ENTRY_SIDE_INVALID, "New entries must buy owned inventory")
        try:
            asset = assert_tradable(request.symbol, self.bundle.registry)
        except RiskViolation as exc:
            return _reject(RejectionCode.ASSET_POLICY, str(exc))
        if request.symbol != asset.symbol:
            return _reject(
                RejectionCode.ASSET_POLICY, "Entry symbol must use its canonical registry form"
            )
        if not request.market.strip():
            return _reject(RejectionCode.MARKET_POLICY, "Entry market cannot be blank")
        try:
            intent = OrderIntent(
                symbol=request.symbol,
                side=request.side,
                quantity=Decimal("1"),
                current_holdings=state.current_holdings,
                market=request.market,
            )
        except ValidationError:
            return _reject(RejectionCode.MARKET_POLICY, "Entry intent is invalid")
        try:
            assert_spot(intent)
        except RiskViolation as exc:
            return _reject(RejectionCode.MARKET_POLICY, str(exc))
        limits = effective_risk_limits(asset, self.bundle.risk.limits)
        try:
            check_session(asset, request.timestamp, is_entry=True, limits=limits)
        except RiskViolation as exc:
            return _reject(RejectionCode.SESSION_POLICY, str(exc))
        breach = equity_breach(
            min(state.equity, state.start_of_day_equity + state.realized_pnl_day),
            state.start_of_day_equity,
            state.peak_equity or state.start_of_day_equity,
            limits,
        )
        if breach is not None:
            return _reject(RejectionCode(breach), "Account net-equity shutdown")
        # current_holdings is the requested symbol's own holding: never add to a held asset.
        # With the default single-position limit, any exposure at all also blocks an entry.
        if (
            state.open_positions >= limits.max_open_positions
            or state.current_holdings > 0
            or (limits.max_open_positions == 1 and state.current_exposure > 0)
        ):
            return _reject(RejectionCode.POSITION_LIMIT, "One simultaneous position is permitted")
        try:
            check_daily_loss(
                state.realized_pnl_day,
                state.start_of_day_equity,
                limits.daily_loss_limit_pct,
            )
        except RiskViolation as exc:
            return _reject(RejectionCode.DAILY_LOSS, str(exc))
        try:
            check_trade_count(state.completed_trades_today, limits.max_trades_per_day_per_asset)
        except RiskViolation as exc:
            return _reject(RejectionCode.TRADE_COUNT, str(exc))
        if request.stop_price >= request.entry_price:
            return _reject(RejectionCode.STOP_INVALID, "Long entry stop must be below entry")

        friction = CostAssumptions.from_asset(asset) if costs is None else costs
        entry_price = (
            request.entry_price
            if request.price_is_fill
            else friction.entry_price(request.entry_price)
        )
        stop_exit = friction.exit_price(request.stop_price)
        stop_distance = (
            entry_price - stop_exit + friction.fee(entry_price) + friction.fee(stop_exit)
        )
        risk_budget = state.equity * limits.risk_per_trade_pct / Decimal("100")
        quantity = _floor_divide(risk_budget, stop_distance)
        exposure_capacity = max(
            state.equity * limits.max_total_exposure_multiple - state.current_exposure,
            Decimal("0"),
        )
        quantity = min(
            quantity,
            _floor_divide(exposure_capacity, entry_price + stop_distance),
            _floor_divide(state.cash, entry_price + friction.fee(entry_price)),
        )
        if request.requested_quantity is not None:
            quantity = min(quantity, request.requested_quantity)
        quantity = _round_quantity(quantity, asset)
        if quantity <= 0:
            return _reject(RejectionCode.NO_CAPACITY, "No cash, exposure, or risk capacity")

        rules = asset.exchange_rules
        if rules is not None:
            if rules.min_qty is not None and quantity < rules.min_qty:
                return _reject(RejectionCode.QUANTITY_FILTER, "Quantity is below the minimum")
            if rules.max_qty is not None and quantity > rules.max_qty:
                quantity = _round_quantity(rules.max_qty, asset)
            notional = quantity * entry_price
            if rules.min_notional is not None and notional < rules.min_notional:
                return _reject(RejectionCode.NOTIONAL_FILTER, "Notional is below the minimum")
            if rules.max_notional is not None and notional > rules.max_notional:
                quantity = _round_quantity(_floor_divide(rules.max_notional, entry_price), asset)
            if rules.min_qty is not None and quantity < rules.min_qty:
                return _reject(RejectionCode.QUANTITY_FILTER, "Capped quantity is below minimum")
            if rules.min_notional is not None and quantity * entry_price < rules.min_notional:
                return _reject(RejectionCode.NOTIONAL_FILTER, "Capped notional is below minimum")
        risk_amount = quantity * stop_distance
        if quantity <= 0:
            return _reject(RejectionCode.NO_CAPACITY, "Exchange caps leave no executable quantity")
        return RiskDecision(approved=True, quantity=quantity, risk_amount=risk_amount)

    def constrain_fill(
        self,
        symbol: str,
        proposed_quantity: Decimal,
        price: Decimal,
        *,
        market_order: bool,
    ) -> RiskDecision:
        """Round and cap a partial fill so it still satisfies exchange rules."""

        if proposed_quantity <= 0:
            return _reject(RejectionCode.NO_CAPACITY, "No cash or bar volume")
        try:
            asset = assert_tradable(symbol, self.bundle.registry)
        except RiskViolation as exc:
            return _reject(RejectionCode.ASSET_POLICY, str(exc))
        rules = asset.exchange_rules
        if rules is None:
            quantity = _round_quantity(proposed_quantity, asset)
            if quantity <= 0:
                return _reject(
                    RejectionCode.NO_CAPACITY, "Precision rounding leaves no fill quantity"
                )
            return RiskDecision(
                approved=True,
                quantity=quantity,
                risk_amount=Decimal("0"),
            )
        step_size = (
            rules.market_step_size
            if market_order and rules.market_step_size is not None
            else rules.step_size
        )
        maximum_quantity = (
            rules.market_max_qty
            if market_order and rules.market_max_qty is not None
            else rules.max_qty
        )
        minimum_quantity = (
            rules.market_min_qty
            if market_order and rules.market_min_qty is not None
            else rules.min_qty
        )
        quantity = proposed_quantity
        if maximum_quantity is not None:
            quantity = min(quantity, maximum_quantity)
        if rules.max_notional is not None:
            quantity = min(quantity, _floor_divide(rules.max_notional, price))
        if step_size is not None:
            quantity = _step_quantity(quantity, step_size)
        if quantity <= 0:
            return _reject(RejectionCode.NO_CAPACITY, "Exchange rounding leaves no fill quantity")
        if minimum_quantity is not None and quantity < minimum_quantity:
            return _reject(RejectionCode.QUANTITY_FILTER, "Partial fill is below the minimum")
        notional = quantity * price
        if rules.min_notional is not None and notional < rules.min_notional:
            return _reject(
                RejectionCode.NOTIONAL_FILTER, "Partial fill notional is below the minimum"
            )
        return RiskDecision(approved=True, quantity=quantity, risk_amount=Decimal("0"))

    @staticmethod
    def validate_inventory_sale(symbol: str, quantity: Decimal, holdings: Decimal) -> None:
        """Reject an inventory sale beyond owned quantity."""

        assert_long_only(
            OrderIntent(
                symbol=symbol,
                side=OrderSide.SELL,
                quantity=quantity,
                current_holdings=holdings,
                market="spot",
            )
        )
