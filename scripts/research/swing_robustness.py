"""Frozen swing trials 9 and 0 on the D-0069 daily markets (protocol in
reports/research/swing-robustness-2026-12.md). Run from the credential-free research worktree:

    .venv\\Scripts\\python.exe -I <this file> F:\\trading-data <out_dir>
"""

from __future__ import annotations

import json
import random
import statistics as st
import sys
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from multiprocessing import Pool
from pathlib import Path

import polars as pl

from tb.backtest.costs import CostAssumptions
from tb.backtest.swing_portfolio import AssetInputs, simulate
from tb.features.swing import SwingFeatures
from tb.research.swing_data import SwingSeries
from tb.risk.config import load_policy_bundle
from tb.risk.manager import RiskManager
from tb.silver.daily_bars import load_silver
from tb.strategies.signals import CompletedBar, ConfirmedSwingLow
from tb.strategies.swing_rotation import build_signal_table, preregistered_trials

DATASETS = {
    "crypto": "daily-crypto-binance-2017-2024",
    "histdata": "daily-fx-metals-indices-histdata-2010-2024",
}
FX = set("EURUSD GBPUSD USDJPY AUDUSD USDCAD USDCHF NZDUSD EURGBP EURJPY GBPJPY".split())
TRIALS = (9, 0)
SEEDS = range(20261208, 20261228)  # 20 random-entry seeds
BOOT, BOOT_SEED = 5000, 20261208
SPLIT_GAP = timedelta(days=7)
BRIDGE_GAP = timedelta(days=4)
MIN_PIECE, WARMUP = 300, 300
HOLDOUT = datetime(2025, 1, 1, tzinfo=UTC)
LOW_COST = __import__("os").environ.get("SWING_LOW_COST") == "1"  # secondary run
IN_SAMPLE = {
    **{(s, y): True for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT") for y in range(2020, 2025)},
    **{("PAXGUSDT", y): True for y in (2023, 2024)},
    **{("XAUUSD", y): True for y in range(2021, 2025)},
}


def group(source: str, inst: str) -> str:
    if source == "crypto":
        return "crypto"
    return "fx" if inst in FX else "other"


def pieces(frame: pl.DataFrame) -> list[pl.DataFrame]:
    days = frame["day"].to_list()
    out, start = [], 0
    for i in range(1, len(days)):
        if days[i] - days[i - 1] > SPLIT_GAP:
            out.append(frame[start:i])
            start = i
    out.append(frame[start:])
    return [p for p in out if p.height >= MIN_PIECE]


def series(label: str, piece: pl.DataFrame, crypto: bool) -> SwingSeries:
    feats = SwingFeatures(timedelta(days=1))
    daily: list[CompletedBar] = []
    atr: dict[datetime, Decimal] = {}
    lows: list[ConfirmedSwingLow] = []
    prev: datetime | None = None
    for r in piece.iter_rows(named=True):
        opened = datetime(r["day"].year, r["day"].month, r["day"].day, tzinfo=UTC)
        closed = opened + timedelta(days=1)
        assert closed <= HOLDOUT
        o, h, lo, c = (Decimal(str(r[k])) for k in ("open", "high", "low", "close"))
        bridge = (not crypto) and prev is not None and opened - prev <= BRIDGE_GAP
        out = feats.update(
            {
                "timestamp_utc": opened,
                "bar_end_utc": closed,
                "complete": True,
                "open": o,
                "high": h,
                "low": lo,
                "close": c,
            },
            calendar_contiguous=bridge,
        )
        prev = opened
        daily.append(CompletedBar(label, "1d", opened, closed, o, h, lo, c, True))
        if out["atr14"] is not None and out["atr14"] > 0:
            atr[opened] = Decimal(str(out["atr14"]))
        if out["confirmed_swing_low"] is not None:
            lows.append(
                ConfirmedSwingLow(
                    label,
                    Decimal(str(out["confirmed_swing_low"])),
                    out["confirmed_swing_low_bar_utc"],
                    out["swing_low_confirmed_at"],
                )
            )
    weekly: list[CompletedBar] = []
    by_week: dict[datetime, list[CompletedBar]] = {}
    for b in daily:
        by_week.setdefault(b.opened_at - timedelta(days=b.opened_at.weekday()), []).append(b)
    for monday, bars in sorted(by_week.items()):
        need = 7 if crypto else 4
        weekly.append(
            CompletedBar(
                label,
                "1w",
                monday,
                monday + timedelta(days=7),
                bars[0].open,
                max(b.high for b in bars),
                min(b.low for b in bars),
                bars[-1].close,
                len(bars) >= need,
            )
        )
    return SwingSeries(label, tuple(daily), tuple(weekly), atr, tuple(lows))


def run_piece(job: tuple[str, str, str, pl.DataFrame]) -> list[dict]:
    source, inst, piece_id, piece = job
    crypto = source == "crypto"
    label = "BTCUSDT" if crypto else "XAUTUSDT"
    bundle = load_policy_bundle()
    risk = RiskManager(bundle)
    asset = bundle.registry.asset(label)
    assert asset is not None
    s = series(label, piece, crypto)
    inputs = {
        label: AssetInputs(
            bars={b.opened_at: b for b in s.daily},
            signals=build_signal_table(s),
            swing_lows=s.swing_lows,
            costs=CostAssumptions(
                fee_bps=Decimal(1), spread_bps=Decimal(2), slippage_bps=Decimal(1)
            )
            if LOW_COST and not crypto
            else CostAssumptions.from_asset(asset),
        )
    }
    first, last = s.daily[0].opened_at, s.daily[-1].closed_at
    trials = {t.index: t for t in preregistered_trials()}
    rows = []
    for year in range(first.year, 2025):
        start = datetime(year, 1, 1, tzinfo=UTC)
        stop = min(datetime(year + 1, 1, 1, tzinfo=UTC), last, HOLDOUT)
        if (start - first).days < WARMUP or stop - start < timedelta(days=60):
            continue
        for ti in TRIALS:
            t = trials[ti]
            res = simulate(t, inputs, risk, start=start, stop=stop)
            ev = res.evidence
            rs = [tr.net_r for tr in ev.trades]
            eq = 1.0
            for r in ev.daily_returns:
                eq *= 1 + r
            n_days = max(1, (stop - start).days - 10)
            p = min(1.0, len(rs) / n_days) if rs else 0.0
            rand = []
            if rs:
                for seed in SEEDS:
                    rv = simulate(
                        None,
                        inputs,
                        risk,
                        start=start,
                        stop=stop,
                        stop_k=t.stop_k,
                        rng=random.Random(seed),
                        p_random=p,
                    ).evidence
                    rand.append([tr.net_r for tr in rv.trades])
            rows.append(
                {
                    "trial": ti,
                    "source": source,
                    "group": group(source, inst),
                    "instrument": inst,
                    "piece": piece_id,
                    "year": year,
                    "in_sample": IN_SAMPLE.get((inst, year), False),
                    "days": (stop - start).days,
                    "r": rs,
                    "net_return": eq - 1,
                    "max_dd": ev.max_dd,
                    "random_r": rand,
                }
            )
    return rows


def boot_ci(cells: list[list[float]], rng: random.Random) -> tuple[float, float]:
    cells = [c for c in cells if c]
    if len(cells) < 2:
        return (float("nan"), float("nan"))
    means = []
    for _ in range(BOOT):
        pick = [cells[rng.randrange(len(cells))] for _ in cells]
        flat = [x for c in pick for x in c]
        means.append(sum(flat) / len(flat))
    means.sort()
    return means[int(0.025 * BOOT)], means[int(0.975 * BOOT) - 1]


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def decide(rows: list[dict]) -> dict:
    rng = random.Random(BOOT_SEED)
    out = {}
    for ti in TRIALS:
        oos = [r for r in rows if r["trial"] == ti and not r["in_sample"]]
        ins = [r for r in rows if r["trial"] == ti and r["in_sample"]]
        all_r = [x for r in oos for x in r["r"]]
        lo, hi = boot_ci([r["r"] for r in oos], rng)
        rand_means = []
        for k in range(len(SEEDS)):
            flat = [x for r in oos if r["random_r"] for x in r["random_r"][k]]
            rand_means.append(mean(flat))
        rand_means.sort()
        rand_p95 = rand_means[int(0.95 * len(rand_means)) - 1] if rand_means else float("nan")
        groups = {}
        for g in ("crypto", "fx", "other"):
            gr = [x for r in oos if r["group"] == g for x in r["r"]]
            gl, gh = boot_ci([r["r"] for r in oos if r["group"] == g], rng)
            groups[g] = {
                "trades": len(gr),
                "mean_r": mean(gr),
                "ci": (gl, gh),
                "cells": sum(1 for r in oos if r["group"] == g),
                "cells_positive": sum(1 for r in oos if r["group"] == g and r["net_return"] > 0),
            }
        c1 = mean(all_r) > 0 and lo > 0
        c2 = mean(all_r) > rand_p95
        c3 = sum(1 for g in groups.values() if g["mean_r"] > 0) >= 2
        by_year = {}
        for y in sorted({r["year"] for r in oos}):
            yr = [x for r in oos if r["year"] == y for x in r["r"]]
            by_year[y] = {"trades": len(yr), "mean_r": mean(yr)}
        ins_r = [x for r in ins for x in r["r"]]
        out[ti] = {
            "oos_cells": len(oos),
            "oos_trades": len(all_r),
            "oos_mean_r": mean(all_r),
            "oos_ci": (lo, hi),
            "random_mean_r_median": st.median(rand_means) if rand_means else None,
            "random_mean_r_p95": rand_p95,
            "groups": groups,
            "by_year": by_year,
            "oos_cells_positive_return": sum(1 for r in oos if r["net_return"] > 0),
            "oos_median_net_return": st.median([r["net_return"] for r in oos]) if oos else None,
            "in_sample_trades": len(ins_r),
            "in_sample_mean_r": mean(ins_r),
            "checks": {"mean_r_ci_above_0": c1, "beats_random_p95": c2, "two_of_three_groups": c3},
            "verdict": "holds up on other markets"
            if (c1 and c2 and c3)
            else "does not hold up broadly",
        }
    return out


def main() -> None:
    root, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    jobs = []
    for source, ds in DATASETS.items():
        frame = load_silver(root, ds, now)
        assert frame["known_at"].max() < HOLDOUT
        for inst in sorted(frame["instrument"].unique().to_list()):
            f = frame.filter(pl.col("instrument") == inst).sort("day")
            if f["high"].null_count():
                continue
            for k, p in enumerate(pieces(f)):
                jobs.append((source, inst, f"{inst}#{k + 1}", p))
    print(len(jobs), "pieces", flush=True)
    t0 = time.time()
    rows: list[dict] = []
    with Pool(processes=8) as pool:
        for i, res in enumerate(pool.imap(run_piece, jobs)):
            rows.extend(res)
            print(
                f"  {i + 1}/{len(jobs)} {jobs[i][2]}: {len(res)} cells, {time.time() - t0:.0f}s",
                flush=True,
            )
    (out_dir / "cells.json").write_text(json.dumps(rows, default=str), encoding="utf-8")
    result = decide(rows)
    (out_dir / "verdict.json").write_text(
        json.dumps(result, indent=1, default=str), encoding="utf-8"
    )
    print(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
