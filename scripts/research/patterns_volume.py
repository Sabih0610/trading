"""Pattern trials and volume-confirmed breakouts (protocol: reports/research/patterns-volume-2026-12.md).

Reuses scripts/research/swing_robustness.py unchanged. Run from the research worktree:

    .venv\\Scripts\\python.exe -I scripts\\research\\patterns_volume.py F:\\trading-data <out_dir>
"""

from __future__ import annotations

import json
import random
import sys
import time
from datetime import UTC, datetime, timedelta
from multiprocessing import Pool
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import swing_robustness as base

from tb.strategies.swing_rotation import DaySignals

KRAKEN = "daily-crypto-kraken-2013-2024"
KRAKEN_USD = set(
    "XBTUSD ETHUSD SOLUSD LTCUSD XRPUSD ADAUSD DOTUSD LINKUSD XDGUSD BCHUSD PAXGUSD".split()
)
KRAKEN_IN_SAMPLE = {(s, y) for s in ("XBTUSD", "ETHUSD", "SOLUSD") for y in range(2020, 2025)} | {
    ("PAXGUSD", y) for y in (2023, 2024)
}
PATTERNS = {18: "P30", 21: "P40", 24: "P60"}
VOLUME_MULTIPLE, VOLUME_DAYS = 1.5, 20
LO_Q, HI_Q = 0.00625, 0.99375  # 98.75% (Bonferroni over 4 new trials)
SEED = 20261211


def set_trials(trials: tuple[int, ...]) -> None:
    base.TRIALS = trials


def volume_ok_closes(piece: pl.DataFrame) -> set[datetime]:
    """Close times of days whose volume > 1.5 x mean of the previous 20 days' volume."""
    ok: set[datetime] = set()
    days, vols = piece["day"].to_list(), piece["volume"].to_list()
    for i in range(VOLUME_DAYS, len(days)):
        prev = vols[i - VOLUME_DAYS : i]
        v = vols[i]
        if v is None or v <= 0 or any(p is None for p in prev):
            continue
        if v > VOLUME_MULTIPLE * (sum(prev) / VOLUME_DAYS):
            d = days[i]
            ok.add(datetime(d.year, d.month, d.day, tzinfo=UTC) + timedelta(days=1))
    return ok


def run_piece_volume(job: tuple[str, str, str, pl.DataFrame]) -> list[dict]:
    allowed = volume_ok_closes(job[3])
    original = base.build_signal_table

    def filtered(series):  # type: ignore[no-untyped-def]
        out = {}
        for close, sig in original(series).items():
            if ("breakout", "20") in sig.fires and close not in allowed:
                sig = DaySignals(
                    trend=sig.trend,
                    momentum=sig.momentum,
                    fires=sig.fires - {("breakout", "20")},
                    close=sig.close,
                    atr14=sig.atr14,
                )
            out[close] = sig
        return out

    base.build_signal_table = filtered
    try:
        return base.run_piece(job)
    finally:
        base.build_signal_table = original


def jobs_for(root: Path, dataset: str, source: str, keep: set[str] | None) -> list[tuple]:
    frame = base.load_silver(root, dataset, datetime.now(UTC))
    assert frame["known_at"].max() < base.HOLDOUT
    out = []
    for inst in sorted(frame["instrument"].unique().to_list()):
        if keep is not None and inst not in keep:
            continue
        f = frame.filter(pl.col("instrument") == inst).sort("day")
        if f["high"].null_count():
            continue
        for k, p in enumerate(base.pieces(f)):
            out.append((source, inst, f"{inst}#{k + 1}", p))
    return out


def run(jobs: list[tuple], trials: tuple[int, ...], fn, tag: str, kraken: bool) -> list[dict]:  # type: ignore[no-untyped-def]
    t0 = time.time()
    rows: list[dict] = []
    with Pool(processes=8, initializer=set_trials, initargs=(trials,)) as pool:
        for res in pool.imap(fn, jobs):
            rows.extend(res)
    for r in rows:
        r["set"] = "kraken" if kraken else "main"
        r["variant"] = tag
        if kraken:
            r["in_sample"] = (r["instrument"], r["year"]) in KRAKEN_IN_SAMPLE
    print(
        f"  {tag} {'kraken' if kraken else 'main'}: {len(rows)} cells, {time.time() - t0:.0f}s",
        flush=True,
    )
    return rows


def boot(cells: list[list[float]], rng: random.Random) -> tuple[float, float]:
    cells = [c for c in cells if c]
    if len(cells) < 2:
        return (float("nan"), float("nan"))
    means = []
    for _ in range(base.BOOT):
        pick = [cells[rng.randrange(len(cells))] for _ in cells]
        flat = [x for c in pick for x in c]
        means.append(sum(flat) / len(flat))
    means.sort()
    return means[int(LO_Q * base.BOOT)], means[int(HI_Q * base.BOOT) - 1]


def stats(cells: list[dict], rng: random.Random) -> dict:
    rs = [x for r in cells for x in r["r"]]
    lo, hi = boot([r["r"] for r in cells], rng)
    rand = sorted(
        base.mean([x for r in cells if r["random_r"] for x in r["random_r"][k]])
        for k in range(len(base.SEEDS))
    )
    p95 = rand[int(0.95 * len(rand)) - 1]
    return {
        "cells": len(cells),
        "trades": len(rs),
        "mean_r": base.mean(rs),
        "ci_9875": (lo, hi),
        "random_median": rand[len(rand) // 2],
        "random_p95": p95,
        "ci_above_0": lo > 0,
        "beats_random": base.mean(rs) > p95,
    }


def oos(rows: list[dict], variant: str, where: str, trial: int) -> list[dict]:
    return [
        r
        for r in rows
        if r["variant"] == variant
        and r["set"] == where
        and r["trial"] == trial
        and not r["in_sample"]
        and (where == "main" or r["instrument"] in KRAKEN_USD)
    ]


def main() -> None:
    root, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    main_jobs = jobs_for(root, base.DATASETS["crypto"], "crypto", None) + jobs_for(
        root, base.DATASETS["histdata"], "histdata", None
    )
    kraken_jobs = jobs_for(root, KRAKEN, "crypto", KRAKEN_USD)
    crypto_jobs = [j for j in main_jobs if j[0] == "crypto"]
    print(f"{len(main_jobs)} main pieces, {len(kraken_jobs)} Kraken pieces", flush=True)
    pat = tuple(PATTERNS)
    rows = (
        run(main_jobs, pat, base.run_piece, "pattern", False)
        + run(kraken_jobs, pat, base.run_piece, "pattern", True)
        + run(crypto_jobs, (0,), run_piece_volume, "V20", False)
        + run(kraken_jobs, (0,), run_piece_volume, "V20", True)
        + run(crypto_jobs, (0,), base.run_piece, "T0", False)
        + run(kraken_jobs, (0,), base.run_piece, "T0", True)
    )
    (out_dir / "cells.json").write_text(json.dumps(rows, default=str), encoding="utf-8")
    rng = random.Random(SEED)
    result: dict = {}
    for trial, name in PATTERNS.items():
        m = oos(rows, "pattern", "main", trial)
        groups = {
            g: base.mean([x for r in m if r["group"] == g for x in r["r"]])
            for g in ("crypto", "fx", "other")
        }
        ms, ks = stats(m, rng), stats(oos(rows, "pattern", "kraken", trial), rng)
        two_groups = sum(1 for v in groups.values() if v > 0) >= 2
        ok = (
            ms["ci_above_0"]
            and ms["beats_random"]
            and two_groups
            and ks["ci_above_0"]
            and ks["beats_random"]
        )
        result[name] = {
            "trial": trial,
            "main": ms,
            "groups_mean_r": groups,
            "group_trades": {g: sum(len(r["r"]) for r in m if r["group"] == g) for g in groups},
            "two_of_three_groups": two_groups,
            "kraken": ks,
            "verdict": "works" if ok else "does not work",
        }
    v20 = {}
    for where in ("main", "kraken"):
        vs = stats(oos(rows, "V20", where, 0), rng)
        ts = stats(oos(rows, "T0", where, 0), rng)
        vs["beats_trial0"] = vs["mean_r"] > ts["mean_r"]
        v20[where] = {"V20": vs, "trial0": ts}
    ok = all(
        v20[w]["V20"]["ci_above_0"]
        and v20[w]["V20"]["beats_random"]
        and v20[w]["V20"]["beats_trial0"]
        for w in v20
    )
    result["V20"] = {**v20, "verdict": "works" if ok else "does not work"}
    (out_dir / "verdict.json").write_text(
        json.dumps(result, indent=1, default=str), encoding="utf-8"
    )
    print(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
