"""Validated trading-bot configuration (`config/live.yaml`) and the go-live gate."""

from __future__ import annotations

import json
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tb.core.config import load_config, load_yaml, repo_root
from tb.risk.config import (
    ROTATION_PAPER_MAX_OPEN_POSITIONS,
    ROTATION_PAPER_MAX_PEAK_DRAWDOWN_PCT,
)
from tb.strategies.swing_rotation import LABELS, SwingTrial, preregistered_trials

StrategyName = Literal["swing_rotation", "trend_rotation"]

MIN_PAPER_DAYS_BEFORE_LIVE = 30  # AGENTS.md section 1: at least 30 days of paper trading
GO_LIVE_FILE = "GO-LIVE.json"
GO_LIVE_ACKNOWLEDGEMENT = (
    "I am the owner. I accept that this bot trades my real money on Binance spot, that the "
    "strategy has no proven edge, and that I can lose the capital cap."
)


class Mode(StrEnum):
    PAPER = "paper"
    TESTNET = "testnet"
    LIVE = "live"


class StrategyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: StrategyName = "swing_rotation"
    trial_index: int = Field(default=9, ge=0)
    # V20 (D-0074): the 20-day breakout only fires on a high-volume day. Paper accounts only.
    volume_confirm: bool = False
    # Trend rotation (D-0079/D-0080): owner-approved paper-only limits; None keeps the global.
    max_open_positions: int | None = Field(default=None, ge=1, le=ROTATION_PAPER_MAX_OPEN_POSITIONS)
    max_peak_drawdown_pct: Decimal | None = Field(
        default=None, gt=0, le=ROTATION_PAPER_MAX_PEAK_DRAWDOWN_PCT
    )

    @model_validator(mode="after")
    def rotation_settings_only_for_rotation(self) -> StrategyConfig:
        if self.name != "trend_rotation" and (
            self.max_open_positions is not None or self.max_peak_drawdown_pct is not None
        ):
            raise ValueError("position and drawdown overrides are for trend_rotation only")
        if self.name == "trend_rotation" and self.volume_confirm:
            raise ValueError("volume_confirm does not apply to trend_rotation")
        return self

    def trial(self) -> SwingTrial:
        trials = preregistered_trials()
        if self.trial_index >= len(trials):
            raise ValueError("unknown swing trial index")
        return trials[self.trial_index]


class PaperAccount(BaseModel):
    """An extra paper-only account running another frozen trial with its own state and cash."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,19}$")
    strategy: StrategyName = "swing_rotation"
    trial_index: int = Field(default=0, ge=0)
    volume_confirm: bool = False
    max_open_positions: int | None = None
    max_peak_drawdown_pct: Decimal | None = None

    def strategy_config(self) -> StrategyConfig:
        return StrategyConfig(
            name=self.strategy,
            trial_index=self.trial_index,
            volume_confirm=self.volume_confirm,
            max_open_positions=self.max_open_positions,
            max_peak_drawdown_pct=self.max_peak_drawdown_pct,
        )


class LiveConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    schema_version: Literal[1] = 1
    mode: Mode = Mode.PAPER
    live_trading_enabled: bool = False
    strategy: StrategyConfig = StrategyConfig()
    symbols: tuple[str, ...] = LABELS
    capital_cap_usdt: Decimal = Field(default=Decimal("1000"), gt=0)
    paper_starting_usdt: Decimal = Field(default=Decimal("1000"), gt=0)
    loop_interval_seconds: int = Field(default=60, ge=15, le=3600)
    decision_delay_seconds: int = Field(default=60, ge=5, le=3600)
    entry_window_minutes: int = Field(default=120, ge=1, le=720)
    stop_limit_buffer_bps: Decimal = Field(default=Decimal("50"), gt=0, le=500)
    min_paper_days_before_live: int = Field(default=MIN_PAPER_DAYS_BEFORE_LIVE)
    state_dir: str = "work/live"
    paper_accounts: tuple[PaperAccount, ...] = ()
    account: str | None = None  # set by for_account(); never written in live.yaml

    @field_validator("symbols")
    @classmethod
    def symbols_are_rotation_assets(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value or any(s not in LABELS for s in value) or len(set(value)) != len(value):
            raise ValueError(f"symbols must be distinct members of {LABELS}")
        return value

    @field_validator("min_paper_days_before_live")
    @classmethod
    def paper_days_cannot_be_lowered(cls, value: int) -> int:
        if value < MIN_PAPER_DAYS_BEFORE_LIVE:
            raise ValueError(f"at least {MIN_PAPER_DAYS_BEFORE_LIVE} paper days are required")
        return value

    @field_validator("state_dir")
    @classmethod
    def state_dir_is_private_relative(cls, value: str) -> str:
        path = Path(value)
        if path.is_absolute() or ".." in path.parts or (path.parts and path.parts[0] == "data"):
            raise ValueError("state_dir must be a relative folder outside data/")
        return value

    @model_validator(mode="after")
    def trial_exists(self) -> LiveConfig:
        if self.strategy.name == "trend_rotation":
            if self.account is None:
                raise ValueError("trend_rotation is for extra paper accounts only")
            return self
        trial = self.strategy.trial()
        if self.strategy.volume_confirm:
            if self.account is None:
                raise ValueError("volume_confirm is for extra paper accounts only")
            if (trial.trigger, trial.param) != ("breakout", "20"):
                raise ValueError("volume_confirm only applies to a 20-day breakout trial")
        return self

    @model_validator(mode="after")
    def accounts_are_paper_and_unique(self) -> LiveConfig:
        names = [a.name for a in self.paper_accounts]
        if len(set(names)) != len(names):
            raise ValueError("paper account names must be unique")
        trials = len(preregistered_trials())
        if any(a.trial_index >= trials for a in self.paper_accounts):
            raise ValueError("unknown swing trial index in paper_accounts")
        for a in self.paper_accounts:
            a.strategy_config()  # validates the strategy's own settings
            t = preregistered_trials()[a.trial_index]
            if a.volume_confirm and (t.trigger, t.param) != ("breakout", "20"):
                raise ValueError("volume_confirm only applies to a 20-day breakout trial")
        if self.account is not None and self.mode is not Mode.PAPER:
            raise ValueError("extra strategy accounts are paper-only")
        return self

    def for_account(self, name: str | None) -> LiveConfig:
        """The config for one extra paper account (its own trial, state folder and cash)."""
        if name is None:
            return self
        account = next((a for a in self.paper_accounts if a.name == name), None)
        if account is None:
            raise ValueError(f"unknown paper account {name!r}; add it to paper_accounts")
        if self.mode is not Mode.PAPER:
            raise ValueError("extra strategy accounts are paper-only")
        return self.model_copy(
            update={
                "account": name,
                "strategy": account.strategy_config(),
            }
        )

    def state_path(self, root: Path | None = None) -> Path:
        folder = self.mode.value if self.account is None else f"{self.mode.value}-{self.account}"
        return (repo_root() if root is None else root) / self.state_dir / folder


def load_live_config(path: Path | None = None) -> LiveConfig:
    return load_config("live.yaml", LiveConfig) if path is None else load_yaml(path, LiveConfig)


class GoLiveRefused(RuntimeError):
    """Real-money mode stays locked; the message says which condition is missing."""


def check_go_live(
    config: LiveConfig, *, state_root: Path, evidence_days: int, has_live_keys: bool
) -> None:
    """Every condition must hold before a real-money broker can be constructed."""
    if config.mode is not Mode.LIVE:
        return
    if not config.live_trading_enabled:
        raise GoLiveRefused("live_trading_enabled is false in config/live.yaml")
    if not has_live_keys:
        raise GoLiveRefused("BINANCE_API_KEY / BINANCE_API_SECRET are not set in .env")
    if evidence_days < config.min_paper_days_before_live:
        raise GoLiveRefused(
            f"only {evidence_days} paper/testnet operating days recorded; "
            f"{config.min_paper_days_before_live} required"
        )
    signed = state_root / Mode.LIVE.value / GO_LIVE_FILE
    try:
        payload = json.loads(signed.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GoLiveRefused(f"signed go-live file missing or unreadable: {signed}") from exc
    if not isinstance(payload, dict) or payload.get("acknowledgement") != GO_LIVE_ACKNOWLEDGEMENT:
        raise GoLiveRefused("go-live acknowledgement text does not match")
    try:
        signed_cap = Decimal(str(payload["capital_cap_usdt"]))
    except (KeyError, ArithmeticError, ValueError) as exc:
        raise GoLiveRefused("go-live file has no capital_cap_usdt") from exc
    if config.capital_cap_usdt > signed_cap:
        raise GoLiveRefused("config capital_cap_usdt exceeds the signed go-live cap")
    if not str(payload.get("owner", "")).strip() or not str(payload.get("signed_on", "")).strip():
        raise GoLiveRefused("go-live file must name the owner and the signing date")
