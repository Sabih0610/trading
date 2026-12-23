"""Trial 9 crypto confirmation on Kraken (protocol: reports/research/trial9-kraken-confirm-2026-12.md).

Reuses scripts/research/swing_robustness.py unchanged. Run from the research worktree:

    .venv\\Scripts\\python.exe -I scripts\\research\\trial9_kraken.py F:\\trading-data <out_dir>
"""

from __future__ import annotations

import json
import random
import sys
import time
from datetime import UTC, datetime
from multiprocessing import Pool
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import swing_robustness as base

DATASET = "daily-crypto-kraken-2013-2024"
REPORT_ONLY = {"XBTEUR", "ETHEUR"}  # repeat BTC and ETH
IN_SAMPLE = {(s, y) for s in ("XBTUSD", "ETHUSD", "SOLUSD") for y in range(2020, 2025)} | {
    ("PAXGUSD", y) for y in (2023, 2024)
}
NEW_YEARS = range(2014, 2019)  # part B: never looked at in the Binance study
SEED = 20261211
PRIMARY, SECONDARY = 9, 0


def summarize(rows: list[dict], trial: int, rng: random.Random) -> dict:
    a = [
        r
        for r in rows
        if r["trial"] == trial and not r["in_sample"] and r["instrument"] not in REPORT_ONLY
    ]
    b = [r for r in a if r["year"] in NEW_YEARS]
    a_r = [x for r in a for x in r["r"]]
    b_r = [x for r in b for x in r["r"]]
    lo, hi = base.boot_ci([r["r"] for r in a], rng)
    rand = sorted(
        base.mean([x for r in a if r["random_r"] for x in r["random_r"][k]])
        for k in range(len(base.SEEDS))
    )
    p95 = rand[int(0.95 * len(rand)) - 1]
    c1 = base.mean(a_r) > 0 and lo > 0
    c2 = base.mean(a_r) > p95
    c3 = bool(b_r) and base.mean(b_r) > 0
    ins = [x for r in rows if r["trial"] == trial and r["in_sample"] for x in r["r"]]
    eur = [
        x for r in rows if r["trial"] == trial and r["instrument"] in REPORT_ONLY for x in r["r"]
    ]
    return {
        "part_a": {
            "cells": len(a),
            "trades": len(a_r),
            "mean_r": base.mean(a_r),
            "ci": (lo, hi),
            "random_median": rand[len(rand) // 2],
            "random_p95": p95,
            "cells_positive": sum(1 for r in a if r["net_return"] > 0),
        },
        "part_b": {
            "cells": len(b),
            "trades": len(b_r),
            "mean_r": base.mean(b_r),
            "which": sorted({f"{r['instrument']} {r['year']}" for r in b}),
        },
        "by_instrument": {
            i: {
                "trades": len(v := [x for r in a if r["instrument"] == i for x in r["r"]]),
                "mean_r": base.mean(v),
            }
            for i in sorted({r["instrument"] for r in a})
        },
        "by_year": {
            y: {
                "trades": len(v := [x for r in a if r["year"] == y for x in r["r"]]),
                "mean_r": base.mean(v),
            }
            for y in sorted({r["year"] for r in a})
        },
        "in_sample": {"trades": len(ins), "mean_r": base.mean(ins)},
        "eur_pairs_report_only": {"trades": len(eur), "mean_r": base.mean(eur)},
        "checks": {
            "a_mean_ci_above_0": c1,
            "a_beats_random_p95": c2,
            "b_mean_above_0": c3,
        },
        "verdict": "confirmed on Kraken" if (c1 and c2 and c3) else "not confirmed",
    }


def main() -> None:
    root, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    frame = base.load_silver(root, DATASET, datetime.now(UTC))
    assert frame["known_at"].max() < base.HOLDOUT
    jobs = []
    for inst in sorted(frame["instrument"].unique().to_list()):
        f = frame.filter(pl.col("instrument") == inst).sort("day")
        for k, p in enumerate(base.pieces(f)):
            jobs.append(("crypto", inst, f"{inst}#{k + 1}", p))
    print(len(jobs), "pieces:", " ".join(j[2] for j in jobs), flush=True)
    t0 = time.time()
    rows: list[dict] = []
    with Pool(processes=8) as pool:
        for res in pool.imap(base.run_piece, jobs):
            rows.extend(res)
    for r in rows:
        r["in_sample"] = (r["instrument"], r["year"]) in IN_SAMPLE
    print(f"{len(rows)} cells in {time.time() - t0:.0f}s", flush=True)
    (out_dir / "cells.json").write_text(json.dumps(rows, default=str), encoding="utf-8")
    rng = random.Random(SEED)
    result = {
        "primary_trial_9": summarize(rows, PRIMARY, rng),
        "secondary_trial_0": summarize(rows, SECONDARY, rng),
    }
    (out_dir / "verdict.json").write_text(
        json.dumps(result, indent=1, default=str), encoding="utf-8"
    )
    print(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
