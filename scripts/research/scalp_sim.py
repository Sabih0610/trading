"""Owner's '$1 a time' idea on Binance 1-minute bars, 2020-2024 (pre-holdout only).

Each day, inside a 12-hour window (12:00-24:00 UTC): buy $100 at a minute open; sell when the price is
+1% (the $1); then buy again at the next minute's open; repeat until the window ends. Profit is taken out,
so every trade uses $100.
  A: stop at -1%.   B: no stop, sell what is left at window end.   C: never sell at a loss
  (hold until +1%, however many days that takes; trades only start inside the window).
Costs per side: 0.10% fee + 0.01% half spread + 0.03% slippage (the bot's BTC registry), and 0.
Target and stop fill at their price (minus slippage); if both are touched in one minute, the stop wins.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(r"F:\trading-data")
DS = "binance-vision-spot-1m-2020-2024"
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
YEARS = range(2020, 2025)
STAKE, TARGET, STOP = 100.0, 0.01, 0.01
WIN_START, WIN_LEN = 12 * 60, 12 * 60  # minutes after UTC midnight


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def load(sym: str) -> pl.DataFrame:
    frames = []
    for y in YEARS:
        m = json.loads(
            (ROOT / f"data/manifests/binance_vision/{DS}/{sym}-{y}.json").read_text("utf-8")
        )
        out = m["outputs"]["gold/1m"]
        p = ROOT / out["path"]
        assert sha(p) == out["sha256"], p
        frames.append(pl.read_parquet(p, columns=["timestamp_utc", "open", "high", "low", "close"]))
    df = pl.concat(frames).unique("timestamp_utc").sort("timestamp_utc").drop_nulls()
    assert df["timestamp_utc"].max().year < 2025
    return df


def simulate(df: pl.DataFrame, side_cost: float, variant: str) -> dict:
    ts = df["timestamp_utc"].to_numpy()
    o, h, lo, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    minute = ((ts - ts.astype("datetime64[D]")) // np.timedelta64(1, "m")).astype(int)
    day = ts.astype("datetime64[D]")
    in_win = (minute >= WIN_START) & (minute < WIN_START + WIN_LEN)
    # last in-window minute of each day
    trades = []  # (entry day, pnl $, held minutes)
    i, n = 0, len(o)
    idx_win = np.flatnonzero(in_win)
    while True:
        k = np.searchsorted(idx_win, i)
        if k >= len(idx_win):
            break
        i = idx_win[k]
        d = day[i]
        entry = o[i] * (1 + side_cost)
        qty = STAKE / entry
        tgt = o[i] * (1 + TARGET)
        stp = o[i] * (1 - STOP)
        if variant == "C":
            end = n - 1
        else:
            day_end = np.searchsorted(day, d + np.timedelta64(1, "D")) - 1
            end = day_end
            while end > i and not in_win[end]:
                end -= 1
        hit_t = np.flatnonzero(h[i : end + 1] >= tgt)
        t_at = hit_t[0] + i if len(hit_t) else None
        s_at = None
        if variant == "A":
            hit_s = np.flatnonzero(lo[i : end + 1] <= stp)
            s_at = hit_s[0] + i if len(hit_s) else None
        if s_at is not None and (t_at is None or s_at <= t_at):
            exit_px, j = stp * (1 - side_cost), s_at
        elif t_at is not None:
            exit_px, j = tgt * (1 - side_cost), t_at
        else:
            exit_px, j = c[end] * (1 - side_cost), end
        trades.append((d, qty * exit_px - STAKE, j - i))
        i = j + 1
    days = np.array([t[0] for t in trades])
    pnl = np.array([t[1] for t in trades])
    held = np.array([t[2] for t in trades])
    by_day = pl.DataFrame({"day": days, "pnl": pnl}).group_by("day").agg(pl.col("pnl").sum())
    by_month = (
        by_day.with_columns(pl.col("day").dt.truncate("1mo").alias("m"))
        .group_by("m")
        .agg(pl.col("pnl").sum())
    )
    by_year = (
        by_day.with_columns(pl.col("day").dt.year().alias("y"))
        .group_by("y")
        .agg(pl.col("pnl").sum())
        .sort("y")
    )
    n_days = len(np.unique(day[in_win]))
    return {
        "trades": len(pnl),
        "trades_per_day": len(pnl) / n_days,
        "win_rate": float((pnl > 0).mean()),
        "avg_win": float(pnl[pnl > 0].mean()) if (pnl > 0).any() else 0.0,
        "avg_loss": float(pnl[pnl <= 0].mean()) if (pnl <= 0).any() else 0.0,
        "total": float(pnl.sum()),
        "per_month": float(pnl.sum()) / (n_days / 30.44),
        "days_positive": float((by_day["pnl"] > 0).mean()),
        "worst_day": float(by_day["pnl"].min()),
        "best_day": float(by_day["pnl"].max()),
        "months_positive": f"{int((by_month['pnl'] > 0).sum())}/{by_month.height}",
        "worst_month": float(by_month["pnl"].min()),
        "by_year": {int(r["y"]): round(r["pnl"], 2) for r in by_year.iter_rows(named=True)},
        "longest_hold_days": float(held.max()) / 1440,
        "worst_trade": float(pnl.min()),
    }


def main() -> None:
    out = {}
    for sym in SYMBOLS:
        df = load(sym)
        print(sym, df.height, "minutes", flush=True)
        for cost in (0.0014, 0.0):
            for v in ("A", "B", "C"):
                r = simulate(df, cost, v)
                out[f"{sym} {v} cost={cost}"] = r
                print(
                    f"  {v} cost {cost:.2%}: total ${r['total']:+.0f}, per month ${r['per_month']:+.2f}, "
                    f"{r['trades_per_day']:.2f} trades/day, win {r['win_rate']:.0%}, "
                    f"days+ {r['days_positive']:.0%}, months+ {r['months_positive']}, "
                    f"worst day ${r['worst_day']:+.2f}, worst month ${r['worst_month']:+.2f}, "
                    f"worst trade ${r['worst_trade']:+.2f}, longest hold {r['longest_hold_days']:.0f} d, "
                    f"years {r['by_year']}",
                    flush=True,
                )
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
