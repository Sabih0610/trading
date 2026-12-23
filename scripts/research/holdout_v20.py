"""One-time sealed test of V20 on 2025-2026 (protocol: reports/research/holdout-v20-2025-2026.md).

Dry run (default): window 2023-01-01..2024-12-01 from existing data only, no download.
Sealed run (once, owner-approved for today):

    set TB_SEALED_V20_APPROVED=<today's UTC date, YYYY-MM-DD>
    .venv\\Scripts\\python.exe -I scripts\\research\\holdout_v20.py F:\\trading-data <out_dir> --sealed

Run from the credential-free research worktree.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import random
import sys
import time
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from multiprocessing import Pool
from pathlib import Path
from typing import ClassVar

import httpx
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import swing_robustness as base

from tb.backtest.costs import CostAssumptions
from tb.backtest.swing_portfolio import AssetInputs, simulate
from tb.features.swing import SwingFeatures
from tb.research.swing_data import SwingSeries
from tb.risk.config import load_policy_bundle
from tb.risk.manager import RiskManager
from tb.strategies.signals import CompletedBar, ConfirmedSwingLow
from tb.strategies.swing_rotation import DaySignals, build_signal_table, preregistered_trials

DATASET = "daily-crypto-binance-2017-2024"
VISION = "https://data.binance.vision/data/spot/monthly/klines"
REPO = Path(__file__).resolve().parents[2]
MARKER = REPO / "reports/research/holdout-v20-2025-2026.used"
SEALED = (datetime(2025, 1, 1, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC))
DRY = (datetime(2023, 1, 1, tzinfo=UTC), datetime(2024, 12, 1, tzinfo=UTC))
MONTHS = [(2024, 12)] + [(y, m) for y in (2025, 2026) for m in range(1, 13) if (y, m) <= (2026, 11)]
UNIVERSE_MIN_LAST = date(2024, 12, 1)
VOLUME_MULTIPLE, VOLUME_DAYS = 1.5, 20
BOOT, BOOT_SEED, MIN_TRADES = 5000, 20261220, 30
WINDOW = DRY  # set by the pool initializer


class SealedRunFeatures(SwingFeatures):
    """Same arithmetic; the 2025 refusal is lifted only inside an owner-approved sealed run."""

    _holdout: ClassVar[datetime | None] = None


def set_window(window: tuple[datetime, datetime]) -> None:
    global WINDOW
    WINDOW = window


# ------------------------------------------------------------------ data
def fetch_month(client: httpx.Client, sym: str, y: int, m: int, raw: Path) -> list[dict] | None:
    name = f"{sym}-1d-{y}-{m:02d}.zip"
    url = f"{VISION}/{sym}/1d/{name}"
    r = client.get(url)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    check = client.get(url + ".CHECKSUM")
    check.raise_for_status()
    want = check.text.split()[0].lower()
    got = hashlib.sha256(r.content).hexdigest()
    if got != want:
        raise SystemExit(f"checksum mismatch for {name}")
    (raw / name).write_bytes(r.content)
    rows = []
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        member = z.namelist()[0]
        for row in csv.reader(io.TextIOWrapper(z.open(member), encoding="utf-8")):
            if not row or not row[0].isdigit():
                continue
            t = int(row[0])
            t = t // 1000 if t > 10**14 else t  # microseconds from 2025
            opened = datetime.fromtimestamp(t / 1000, UTC)
            if (opened.hour, opened.minute, opened.second) != (0, 0, 0):
                raise SystemExit(f"{name}: bar not at 00:00 UTC")
            rows.append(
                {
                    "instrument": sym,
                    "day": opened.date(),
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                }
            )
    return rows


def download(symbols: list[str], raw: Path) -> pl.DataFrame:
    raw.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    with httpx.Client(timeout=60, headers={"User-Agent": "PrivateResearch/1.0"}) as client:
        for sym in symbols:
            got = 0
            for y, m in MONTHS:
                part = fetch_month(client, sym, y, m, raw)
                if part:
                    rows.extend(part)
                    got += 1
            print(f"  {sym}: {got}/{len(MONTHS)} months", flush=True)
    return pl.DataFrame(rows).unique(["instrument", "day"]).sort(["instrument", "day"])


def check_overlap(old: pl.DataFrame, new: pl.DataFrame) -> None:
    a = old.filter(pl.col("day") >= date(2024, 12, 1))
    b = new.filter(pl.col("day") <= date(2024, 12, 30))
    j = a.join(b, on=["instrument", "day"], suffix="_n")
    if j.height == 0 or j.height != b.height:
        raise SystemExit(f"overlap check: {j.height} joined rows vs {b.height} downloaded")
    for c in ("open", "high", "low", "close", "volume"):
        bad = j.filter((pl.col(c) - pl.col(f"{c}_n")).abs() > 1e-9 * pl.col(c).abs().clip(1e-12))
        if bad.height:
            raise SystemExit(f"overlap check failed on {c}: {bad.head(3)}")
    print(f"  overlap check passed on {j.height} Dec-2024 bars", flush=True)


# ------------------------------------------------------------------ simulation
def series(piece: pl.DataFrame, sealed: bool) -> SwingSeries:
    label = "BTCUSDT"
    feats = (SealedRunFeatures if sealed else SwingFeatures)(timedelta(days=1))
    daily: list[CompletedBar] = []
    atr: dict[datetime, Decimal] = {}
    lows: list[ConfirmedSwingLow] = []
    for r in piece.iter_rows(named=True):
        opened = datetime(r["day"].year, r["day"].month, r["day"].day, tzinfo=UTC)
        closed = opened + timedelta(days=1)
        assert closed <= WINDOW[1]
        o, h, lo, c = (Decimal(str(r[k])) for k in ("open", "high", "low", "close"))
        out = feats.update(
            {
                "timestamp_utc": opened,
                "bar_end_utc": closed,
                "complete": True,
                "open": o,
                "high": h,
                "low": lo,
                "close": c,
            }
        )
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
    by_week: dict[datetime, list[CompletedBar]] = {}
    for b in daily:
        by_week.setdefault(b.opened_at - timedelta(days=b.opened_at.weekday()), []).append(b)
    weekly = [
        CompletedBar(
            label,
            "1w",
            monday,
            monday + timedelta(days=7),
            bars[0].open,
            max(b.high for b in bars),
            min(b.low for b in bars),
            bars[-1].close,
            len(bars) >= 7,
        )
        for monday, bars in sorted(by_week.items())
    ]
    return SwingSeries(label, tuple(daily), tuple(weekly), atr, tuple(lows))


def volume_ok(piece: pl.DataFrame) -> set[datetime]:
    """Closes of days with volume > 1.5 x mean of the previous 20 days (as D-0074)."""
    ok: set[datetime] = set()
    days, vols = piece["day"].to_list(), piece["volume"].to_list()
    for i in range(VOLUME_DAYS, len(days)):
        prev, v = vols[i - VOLUME_DAYS : i], vols[i]
        if v is None or v <= 0 or any(p is None for p in prev):
            continue
        if v > VOLUME_MULTIPLE * (sum(prev) / VOLUME_DAYS):  # same float rule as the study
            d = days[i]
            ok.add(datetime(d.year, d.month, d.day, tzinfo=UTC) + timedelta(days=1))
    return ok


def gate(table: dict[datetime, DaySignals], allowed: set[datetime]) -> dict[datetime, DaySignals]:
    out = {}
    for close, sig in table.items():
        if ("breakout", "20") in sig.fires and close not in allowed:
            sig = DaySignals(
                sig.trend, sig.momentum, sig.fires - {("breakout", "20")}, sig.close, sig.atr14
            )
        out[close] = sig
    return out


def run_piece(job: tuple[str, str, pl.DataFrame, bool]) -> list[dict]:
    inst, piece_id, piece, sealed = job
    bundle = load_policy_bundle()
    risk = RiskManager(bundle)
    asset = bundle.registry.asset("BTCUSDT")
    assert asset is not None
    s = series(piece, sealed)
    plain = build_signal_table(s)
    trial = {t.index: t for t in preregistered_trials()}[0]
    first, last = s.daily[0].opened_at, s.daily[-1].closed_at
    rows = []
    for variant, table in (("V20", gate(plain, volume_ok(piece))), ("T0", plain)):
        inputs = {
            "BTCUSDT": AssetInputs(
                bars={b.opened_at: b for b in s.daily},
                signals=table,
                swing_lows=s.swing_lows,
                costs=CostAssumptions.from_asset(asset),
            )
        }
        for year in range(WINDOW[0].year, WINDOW[1].year + 1):
            start = max(datetime(year, 1, 1, tzinfo=UTC), WINDOW[0])
            stop = min(datetime(year + 1, 1, 1, tzinfo=UTC), WINDOW[1], last)
            if start < first or (start - first).days < base.WARMUP:
                continue
            if stop - start < timedelta(days=60):
                continue
            ev = simulate(trial, inputs, risk, start=start, stop=stop).evidence
            rs = [tr.net_r for tr in ev.trades]
            eq = 1.0
            for r in ev.daily_returns:
                eq *= 1 + r
            p = min(1.0, len(rs) / max(1, (stop - start).days - 10)) if rs else 0.0
            rand = []
            if rs and variant == "V20":
                for seed in base.SEEDS:
                    rv = simulate(
                        None,
                        inputs,
                        risk,
                        start=start,
                        stop=stop,
                        stop_k=trial.stop_k,
                        rng=random.Random(seed),
                        p_random=p,
                    ).evidence
                    rand.append([tr.net_r for tr in rv.trades])
            rows.append(
                {
                    "variant": variant,
                    "instrument": inst,
                    "piece": piece_id,
                    "year": year,
                    "r": rs,
                    "net_return": eq - 1,
                    "max_dd": ev.max_dd,
                    "random_r": rand,
                }
            )
    return rows


# ------------------------------------------------------------------ decision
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


def decide(rows: list[dict]) -> dict:
    rng = random.Random(BOOT_SEED)
    v = [r for r in rows if r["variant"] == "V20"]
    t = [r for r in rows if r["variant"] == "T0"]
    vr = [x for r in v for x in r["r"]]
    tr = [x for r in t for x in r["r"]]
    lo, hi = boot_ci([r["r"] for r in v], rng)
    rand = sorted(
        base.mean([x for r in v if r["random_r"] for x in r["random_r"][k]])
        for k in range(len(base.SEEDS))
    )
    p95 = rand[int(0.95 * len(rand)) - 1] if rand else float("nan")
    m = base.mean(vr)
    checks = {
        "1_mean_and_ci_above_0": m > 0 and lo > 0,
        "2_beats_random_p95": m > p95,
        "3_beats_trial0": m > base.mean(tr),
        "4_at_least_30_trades": len(vr) >= MIN_TRADES,
    }
    if not checks["4_at_least_30_trades"]:
        verdict = "inconclusive"
    else:
        verdict = "confirmed" if all(checks.values()) else "not confirmed"
    major = {"BTCUSDT", "ETHUSDT", "SOLUSDT"}
    return {
        "window": [WINDOW[0].isoformat(), WINDOW[1].isoformat()],
        "cells": len(v),
        "trades": len(vr),
        "mean_r": m,
        "ci95": (lo, hi),
        "random_median": rand[len(rand) // 2] if rand else None,
        "random_p95": p95,
        "trial0_trades": len(tr),
        "trial0_mean_r": base.mean(tr),
        "checks": checks,
        "verdict": verdict,
        "by_year": {
            y: {
                "trades": len([x for r in v if r["year"] == y for x in r["r"]]),
                "mean_r": base.mean([x for r in v if r["year"] == y for x in r["r"]]),
            }
            for y in sorted({r["year"] for r in v})
        },
        "btc_eth_sol": {
            "trades": len([x for r in v if r["instrument"] in major for x in r["r"]]),
            "mean_r": base.mean([x for r in v if r["instrument"] in major for x in r["r"]]),
        },
        "trades_per_coin": {
            i: sum(len(r["r"]) for r in v if r["instrument"] == i)
            for i in sorted({r["instrument"] for r in v})
        },
        "median_cell_return": sorted(r["net_return"] for r in v)[len(v) // 2] if v else None,
    }


# ------------------------------------------------------------------ main
def main() -> None:
    root, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    sealed = "--sealed" in sys.argv[3:]
    window = SEALED if sealed else DRY
    set_window(window)
    if sealed:
        today = datetime.now(UTC).date().isoformat()
        if os.environ.get("TB_SEALED_V20_APPROVED") != today:
            raise SystemExit("sealed run needs TB_SEALED_V20_APPROVED=<today's UTC date>")
        if MARKER.exists() or (out_dir / "verdict.json").exists():
            raise SystemExit("the sealed V20 test has already been used; it runs only once")
        MARKER.write_text(f"sealed V20 test started {datetime.now(UTC).isoformat()}\n", "utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    old = base.load_silver(root, DATASET, datetime.now(UTC))
    assert old["known_at"].max() < base.HOLDOUT
    old = old.select(["instrument", "day", "open", "high", "low", "close", "volume"])
    last = old.group_by("instrument").agg(pl.col("day").max())
    symbols = sorted(last.filter(pl.col("day") >= UNIVERSE_MIN_LAST)["instrument"].to_list())
    print(f"{len(symbols)} coins: {' '.join(symbols)}", flush=True)
    if sealed:
        new = download(symbols, out_dir / "raw")
        check_overlap(old, new)
        frame = pl.concat(
            [
                old.filter(pl.col("day") < date(2024, 12, 31)),
                new.filter(pl.col("day") >= date(2024, 12, 31)),
            ]
        )
    else:
        frame = old
    frame = frame.filter(
        pl.col("instrument").is_in(symbols) & (pl.col("day") < window[1].date())
    ).sort(["instrument", "day"])
    jobs = []
    for inst in symbols:
        f = frame.filter(pl.col("instrument") == inst)
        for k, p in enumerate(base.pieces(f)):
            jobs.append((inst, f"{inst}#{k + 1}", p, sealed))
    print(f"{len(jobs)} pieces", flush=True)
    t0 = time.time()
    rows: list[dict] = []
    with Pool(processes=8, initializer=set_window, initargs=(window,)) as pool:
        for res in pool.imap(run_piece, jobs):
            rows.extend(res)
    print(f"  {len(rows)} cells, {time.time() - t0:.0f}s", flush=True)
    (out_dir / "cells.json").write_text(json.dumps(rows, default=str), encoding="utf-8")
    result = {"mode": "sealed" if sealed else "dry run", **decide(rows)}
    (out_dir / "verdict.json").write_text(
        json.dumps(result, indent=1, default=str), encoding="utf-8"
    )
    print(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
