"""`tb bot ...`: run, inspect and stop the trading bot.

Paper mode needs no keys. Testnet needs BINANCE_TESTNET_API_KEY/SECRET in `.env`. Live mode
stays locked behind the go-live gate in ``tb.execution.config.check_go_live``.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from tb.core.config import Settings, features_enabled, load_settings, repo_root
from tb.core.leases import WriterBusy, writer_lease
from tb.execution.alerts import notifier_from_settings
from tb.execution.binance_spot import BinanceSpotBroker
from tb.execution.config import (
    GO_LIVE_ACKNOWLEDGEMENT,
    GO_LIVE_FILE,
    GoLiveRefused,
    LiveConfig,
    Mode,
    check_go_live,
    load_live_config,
)
from tb.execution.engine import KILL_FILE, TradingEngine, reset_halt
from tb.execution.market_data import MAINNET_DATA_URL, PublicMarketData
from tb.execution.models import Broker, BrokerError
from tb.execution.paper import PaperBroker
from tb.execution.rotation_engine import RotationEngine
from tb.execution.state import StateStore
from tb.jobs.paper_session import (
    PaperStateError,
    export_state,
    import_state,
    run_session,
    summary_markdown,
)
from tb.paper.bot_performance import benchmark_comparison, score
from tb.risk.config import PolicyBundle, load_policy_bundle

app = typer.Typer(no_args_is_help=True, help="Run, inspect and stop the trading bot.")
console = Console()
logger = logging.getLogger("tb.jobs.bot")
_MAX_UNEXPECTED_ERRORS = 20


def _config(mode: Mode | None, account: str | None = None) -> LiveConfig:
    config = load_live_config()
    config = config if mode is None else config.model_copy(update={"mode": mode})
    try:
        return config.for_account(account)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from exc


def _evidence_days(root: Path, config: LiveConfig) -> int:
    days = 0
    for mode in (Mode.PAPER, Mode.TESTNET):
        db = root / config.state_dir / mode.value / "state.sqlite"
        if db.is_file():
            store = StateStore(db)
            try:
                days = max(days, store.operating_days())
            finally:
                store.close()
    return days


def build_engine(
    config: LiveConfig,
    *,
    settings: Settings | None = None,
    root: Path | None = None,
    bundle: PolicyBundle | None = None,
) -> TradingEngine | RotationEngine:
    """Wire the configured mode. Raises GoLiveRefused / typer.Exit with a clear reason."""
    root = repo_root() if root is None else root
    settings = load_settings() if settings is None else settings
    bundle = load_policy_bundle() if bundle is None else bundle
    state_dir = config.state_path(root)
    store = StateStore(state_dir / "state.sqlite")
    market = PublicMarketData(MAINNET_DATA_URL)
    broker: Broker
    if config.mode is Mode.PAPER:
        fees, slips = {}, {}
        for symbol in config.symbols:
            asset = bundle.registry.asset(symbol)
            assert asset is not None
            fees[symbol] = asset.cost_model.fee_bps
            slips[symbol] = asset.cost_model.slippage_bps_default
        broker = PaperBroker(
            market,
            store,
            fee_bps=fees,
            slippage_bps=slips,
            starting_quote=config.paper_starting_usdt,
        )
    elif config.mode is Mode.TESTNET:
        key, secret = settings.binance_testnet_api_key, settings.binance_testnet_api_secret
        if key is None or secret is None:
            store.close()
            raise GoLiveRefused(
                "testnet mode needs BINANCE_TESTNET_API_KEY and BINANCE_TESTNET_API_SECRET in .env"
            )
        spot = BinanceSpotBroker(key.get_secret_value(), secret.get_secret_value(), live=False)
        spot.sync_clock()
        broker = spot
    else:
        check_go_live(
            config,
            state_root=root / config.state_dir,
            evidence_days=_evidence_days(root, config),
            has_live_keys=features_enabled(settings)["binance_live"],
        )
        key, secret = settings.binance_api_key, settings.binance_api_secret
        assert key is not None and secret is not None
        spot = BinanceSpotBroker(key.get_secret_value(), secret.get_secret_value(), live=True)
        spot.sync_clock()
        broker = spot
    engine_class = RotationEngine if config.strategy.name == "trend_rotation" else TradingEngine
    return engine_class(
        config,
        broker,
        market,
        store,
        bundle,
        state_dir=state_dir,
        notifier=notifier_from_settings(settings),
    )


def _engine_or_exit(
    mode: Mode | None, account: str | None = None
) -> TradingEngine | RotationEngine:
    try:
        return build_engine(_config(mode, account))
    except GoLiveRefused as exc:
        console.print(f"[red]Refused:[/red] {exc}")
        raise typer.Exit(2) from exc


@app.command()
def run(
    mode: Mode | None = None,
    account: str | None = None,
    once: bool = False,
) -> None:
    """Run the bot loop (Ctrl+C to stop); --once runs a single tick. One bot per mode."""
    engine = _engine_or_exit(mode, account)
    lock = engine.state_dir / "bot.lock"
    try:
        with writer_lease(lock):
            _loop(engine, once=once)
    except WriterBusy as exc:
        console.print(f"[red]Another bot is already running for mode {engine.config.mode}.[/red]")
        raise typer.Exit(3) from exc
    finally:
        engine.store.close()


def _loop(engine: TradingEngine | RotationEngine, *, once: bool) -> None:
    interval = engine.config.loop_interval_seconds
    network_failures = unexpected = 0
    console.print(f"Bot running: mode={engine.config.mode.value} broker={engine.broker.name}")
    while True:
        try:
            engine.tick()
            network_failures = unexpected = 0
        except BrokerError as exc:
            network_failures += 1
            logger.warning("tick failed (venue): %s", exc)
            if network_failures in (5, 30, 120):
                engine.notifier.send(f"[{engine.config.mode.value}] venue unreachable: {exc}")
        except KeyboardInterrupt:
            console.print("Stopped by owner.")
            return
        except Exception as exc:
            unexpected += 1
            logger.exception("tick failed (unexpected)")
            engine.notifier.send(f"[{engine.config.mode.value}] bot error: {type(exc).__name__}")
            if unexpected >= _MAX_UNEXPECTED_ERRORS:
                raise
        if once:
            return
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            console.print("Stopped by owner.")
            return


@app.command("paper-session")
def paper_session(summary: Path | None = None) -> None:
    """Run every paper account for a few minutes, then stop (scheduled GitHub job, D-0083)."""
    root = repo_root()
    results = run_session(load_live_config(), root, lambda cfg: build_engine(cfg, root=root))
    text = summary_markdown(results, datetime.now(UTC))
    print(text)
    if summary is not None:
        with summary.open("a", encoding="utf-8") as handle:
            handle.write(text)
    if not all(r.ok for r in results):
        raise typer.Exit(1)


@app.command("paper-export")
def paper_export(dest: Path) -> None:
    """Copy all paper accounts' saved state into an empty folder (safe while they run)."""
    _move_state(lambda: export_state(load_live_config(), repo_root(), dest), "Exported")


@app.command("paper-import")
def paper_import(source: Path) -> None:
    """Install exported paper state; refuses missing, damaged or already present state."""
    _move_state(lambda: import_state(load_live_config(), repo_root(), source), "Imported")


def _move_state(action: Callable[[], list[str]], verb: str) -> None:
    try:
        print(f"{verb}: {', '.join(action())}")
    except PaperStateError as exc:
        print(f"Refused: {exc}")
        raise typer.Exit(2) from exc


@app.command()
def status(mode: Mode | None = None, account: str | None = None) -> None:
    """Show cash, position, halts and recent events (reads local state; no orders)."""
    config = _config(mode, account)
    db = config.state_path() / "state.sqlite"
    if not db.is_file():
        console.print(f"No state yet for mode {config.mode.value}. Start with: tb bot run")
        return
    store = StateStore(db)
    try:
        state = store.get("engine")
        console.print_json(json.dumps(state or {}, default=str))
        kill = config.state_path() / KILL_FILE
        console.print(f"Kill switch: {'ON' if kill.exists() else 'off'}")
        console.print(f"Operating days recorded: {store.operating_days()}")
        table = Table(title="Recent events")
        for column in ("at", "kind", "detail"):
            table.add_column(column)
        for event in store.events(15):
            table.add_row(event["at"][:19], event["kind"], json.dumps(event["detail"])[:120])
        console.print(table)
    finally:
        store.close()


@app.command()
def trades(mode: Mode | None = None, account: str | None = None) -> None:
    """List closed trades with P&L and R multiple."""
    config = _config(mode, account)
    db = config.state_path() / "state.sqlite"
    if not db.is_file():
        console.print("No trades yet.")
        return
    store = StateStore(db)
    try:
        rows = store.trades()
    finally:
        store.close()
    table = Table(title=f"Closed trades ({config.mode.value})")
    for column in ("symbol", "entered_at", "exited_at", "pnl", "r_multiple", "reason"):
        table.add_column(column)
    total = Decimal(0)
    for row in rows:
        total += Decimal(row["pnl"])
        table.add_row(
            row["symbol"],
            row["entered_at"][:16],
            row["exited_at"][:16],
            f"{Decimal(row['pnl']):.2f}",
            f"{Decimal(row['r_multiple']):.2f}",
            row["reason"],
        )
    console.print(table)
    console.print(f"Trades: {len(rows)}  Net P&L: {total:.2f} USDT")


@app.command()
def report(mode: Mode | None = None, account: str | None = None) -> None:
    """Score the bot: win rate, R per trade, profit factor, drawdown, versus the backtest."""
    config = _config(mode, account)
    db = config.state_path() / "state.sqlite"
    if not db.is_file():
        console.print(f"No state yet for mode {config.mode.value}.")
        return
    store = StateStore(db)
    try:
        rows = store.trades()
        curve = [e for _, e in store.equity_curve()]
        days = store.operating_days()
    finally:
        store.close()
    perf = score(rows, curve)
    table = Table(title=f"Bot performance ({config.mode.value}, {days} operating days)")
    table.add_column("Measure")
    table.add_column("Value")

    def pct(x: float | None) -> str:
        return "n/a" if x is None else f"{x:.1%}"

    def r(x: float | None) -> str:
        return "n/a" if x is None else f"{x:+.2f} R"

    ci = perf.mean_r_ci95
    for name, value in (
        ("Closed trades", str(perf.trades)),
        ("Wins / losses", f"{perf.wins} / {perf.losses}"),
        ("Win rate", pct(perf.win_rate)),
        ("Net P&L", f"{perf.net_pnl:.2f} USDT"),
        ("Return on start", "n/a" if perf.return_pct is None else f"{perf.return_pct:+.2f}%"),
        ("Mean R per trade", r(perf.mean_r)),
        ("95% range of mean R", "n/a" if ci is None else f"{ci[0]:+.2f} to {ci[1]:+.2f} R"),
        ("Median R", r(perf.median_r)),
        ("Average win / loss", f"{r(perf.avg_win_r)} / {r(perf.avg_loss_r)}"),
        ("Profit factor", "n/a" if perf.profit_factor is None else f"{perf.profit_factor:.2f}"),
        ("Max drawdown", f"{perf.max_drawdown_pct:.2f}%"),
        (
            "Average holding",
            "n/a" if perf.avg_holding_days is None else f"{perf.avg_holding_days:.1f} days",
        ),
        ("Exit reasons", ", ".join(f"{k}: {v}" for k, v in perf.exit_reasons.items()) or "-"),
    ):
        table.add_row(name, value)
    console.print(table)
    if perf.per_symbol:
        sym = Table(title="By asset")
        for column in ("symbol", "trades", "mean R", "net P&L"):
            sym.add_column(column)
        for s, v in perf.per_symbol.items():
            sym.add_row(s, str(v["trades"]), f"{v['mean_r']:+.2f}", f"{v['net_pnl']:.2f}")
        console.print(sym)
    bench = Table(title="Versus the frozen 2024 backtest (reference only)")
    bench.add_column("Measure")
    bench.add_column("Bot vs backtest")
    for name, value in benchmark_comparison(perf, days).items():
        bench.add_row(name, value)
    console.print(bench)
    console.print(f"[bold]Verdict:[/bold] {perf.verdict}")


@app.command()
def compare() -> None:
    """Side-by-side scores of every strategy account that has run (paper, accounts, testnet)."""
    config = load_live_config()
    base = repo_root() / config.state_dir
    table = Table(title="Strategy accounts compared")
    for column in (
        "account",
        "trial",
        "days",
        "trades",
        "win rate",
        "mean R",
        "profit factor",
        "net P&L",
        "max DD",
    ):
        table.add_column(column)
    trials: dict[str | None, int | str] = {None: config.strategy.trial_index}
    for a in config.paper_accounts:
        trials[a.name] = a.strategy if a.strategy != "swing_rotation" else a.trial_index
    for folder in sorted(p for p in base.glob("*") if (p / "state.sqlite").is_file()):
        store = StateStore(folder / "state.sqlite")
        try:
            perf = score(store.trades(), [e for _, e in store.equity_curve()])
            days = store.operating_days()
        finally:
            store.close()
        account = folder.name.split("-", 1)[1] if "-" in folder.name else None
        table.add_row(
            folder.name,
            str(trials.get(account, "?")),
            str(days),
            str(perf.trades),
            "n/a" if perf.win_rate is None else f"{perf.win_rate:.0%}",
            "n/a" if perf.mean_r is None else f"{perf.mean_r:+.2f}",
            "n/a" if perf.profit_factor is None else f"{perf.profit_factor:.2f}",
            f"{perf.net_pnl:.2f}",
            f"{perf.max_drawdown_pct:.2f}%",
        )
    console.print(table)
    console.print(
        "Judge only after 20+ closed trades per account; until then, differences can be luck."
    )


@app.command()
def kill(
    mode: Mode | None = None,
    account: str | None = None,
    flatten: bool = False,
) -> None:
    """Stop new entries now; --flatten also sells the open position at market."""
    config = _config(mode, account)
    path = config.state_path() / KILL_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        ("flatten" if flatten else "kill") + f" {datetime.now(UTC).isoformat()}\n", encoding="utf-8"
    )
    console.print(f"Kill switch ON for {config.mode.value}{' (flatten)' if flatten else ''}.")


@app.command()
def resume(
    mode: Mode | None = None,
    account: str | None = None,
    clear_peak: bool = False,
) -> None:
    """Remove the kill switch and clear a halt; --clear-peak also clears the 5% drawdown latch."""
    config = _config(mode, account)
    path = config.state_path() / KILL_FILE
    path.unlink(missing_ok=True)
    db = config.state_path() / "state.sqlite"
    if db.is_file():
        engine = _engine_or_exit(mode, account)
        try:
            if isinstance(engine, RotationEngine):
                engine.reset_halt(datetime.now(UTC), clear_peak=clear_peak)
            else:
                reset_halt(engine, datetime.now(UTC), clear_peak=clear_peak)
        finally:
            engine.store.close()
    console.print(f"Kill switch off for {config.mode.value}.")


@app.command("go-live-template")
def go_live_template() -> None:
    """Print the go-live file the owner must sign before real-money mode can start."""
    config = load_live_config()
    target = repo_root() / config.state_dir / Mode.LIVE.value / GO_LIVE_FILE
    template = {
        "owner": "<your full name>",
        "signed_on": "<YYYY-MM-DD>",
        "capital_cap_usdt": str(config.capital_cap_usdt),
        "acknowledgement": GO_LIVE_ACKNOWLEDGEMENT,
    }
    console.print(f"Save this, filled in, as: {target}")
    console.print_json(json.dumps(template))
