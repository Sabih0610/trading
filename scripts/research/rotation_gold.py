"""Crypto/gold rotation test (D-0079), pre-2025 data only.

Rules, costs, benchmarks and the decision rule are fixed in
reports/research/crypto-gold-rotation.md. Run:

    python -I scripts/research/rotation_gold.py <data root> <out dir>
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl

from tb.silver.daily_bars import load_silver

HOLDOUT = date(2025, 1, 1)
END = date(2024, 12, 30)
GOLD_DS, GOLD_INST = "daily-fx-metals-indices-histdata-2010-2024", "XAUUSD"
WINDOWS = {
    "binance": (
        "daily-crypto-binance-2017-2024",
        {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT"},
        date(2018, 4, 5),
    ),
    "kraken": (
        "daily-crypto-kraken-2013-2024",
        {"BTC": "XBTUSD", "ETH": "ETHUSD", "SOL": "SOLUSD"},
        date(2014, 6, 5),
    ),
}
CRYPTO = ("BTC", "ETH", "SOL")
COST = {"BTC": 0.0015, "ETH": 0.0017, "SOL": 0.0021, "GOLD": 0.0023}  # per side
SMA_N, MOM_N, ATR_N, STOP_K, RISK = 200, 90, 14, 1.5, 0.01
STALE_DAYS = 5
SEEDS = range(20261221, 20261321)  # 100 random-timing seeds
DECISION_WEEKDAY = 3  # Thursday's close = Friday 00:00 UTC

Weights = dict[str, float]


def as_date(x: date | datetime) -> date:
    return x.date() if isinstance(x, datetime) else x


@dataclass
class Asset:
    """One asset on the calendar: index i is the end of calendar day cal[i]."""

    close: list[float | None]
    fresh: list[tuple[float, float, float] | None]  # (open, high, low) on days with a bar
    nbars: list[int]
    sma: list[float | None]
    atr: list[float | None]
    last_bar: list[int | None]  # calendar index of the latest own bar


@dataclass
class Market:
    cal: list[date]
    assets: dict[str, Asset] = field(default_factory=dict)

    def eligible(self, k: str, i: int) -> bool:
        a = self.assets.get(k)
        if a is None or a.close[i] is None or a.nbars[i] < SMA_N:
            return False
        lb = a.last_bar[i]
        return lb is not None and i - lb <= STALE_DAYS

    def px(self, k: str, i: int) -> float:
        v = self.assets[k].close[i]
        assert v is not None
        return v


def build_asset(frame: pl.DataFrame, cal: list[date], crypto: bool) -> Asset:
    pos = {d: n for n, d in enumerate(cal)}
    n = len(cal)
    close: list[float | None] = [None] * n
    fresh: list[tuple[float, float, float] | None] = [None] * n
    own: list[tuple[int, float, float, float]] = []  # (cal idx, high, low, close)
    for row in frame.sort("day").iter_rows(named=True):
        known: datetime = row["known_at"]
        day: date = known.date() if not crypto else as_date(row["day"])
        if crypto:
            assert known == datetime.combine(day + timedelta(days=1), datetime.min.time(), UTC)
        else:
            assert known <= datetime.combine(day + timedelta(days=1), datetime.min.time(), UTC)
        if day not in pos or day >= HOLDOUT:
            continue
        i = pos[day]
        fresh[i] = (float(row["open"]), float(row["high"]), float(row["low"]))
        close[i] = float(row["close"])
        own.append((i, float(row["high"]), float(row["low"]), float(row["close"])))
    nbars, sma, atr, last_bar = [0] * n, [None] * n, [None] * n, [None] * n
    sma_at: dict[int, float] = {}
    atr_at: dict[int, float] = {}
    for j, (i, _h, _l, _c) in enumerate(own):
        if j + 1 >= SMA_N:
            sma_at[i] = sum(x[3] for x in own[j + 1 - SMA_N : j + 1]) / SMA_N
        if j >= ATR_N:
            trs = [
                max(own[m][1], own[m - 1][3]) - min(own[m][2], own[m - 1][3])
                for m in range(j + 1 - ATR_N, j + 1)
            ]
            atr_at[i] = sum(trs) / ATR_N
    count, cur_c, cur_sma, cur_atr, cur_last = 0, None, None, None, None
    own_idx = {x[0] for x in own}
    for i in range(n):
        if i in own_idx:
            count += 1
            cur_c, cur_last = close[i], i
            cur_sma, cur_atr = sma_at.get(i), atr_at.get(i)
        close[i], nbars[i], sma[i], atr[i], last_bar[i] = cur_c, count, cur_sma, cur_atr, cur_last
    return Asset(close, fresh, nbars, sma, atr, last_bar)


def load_market(root: Path, window: str) -> Market:
    ds, names, _start = WINDOWS[window]
    now = datetime.now(UTC)
    crypto_frame = load_silver(root, ds, now)
    gold_frame = load_silver(root, GOLD_DS, now).filter(pl.col("instrument") == GOLD_INST)
    first = min(
        crypto_frame.filter(pl.col("instrument").is_in(list(names.values())))["day"].min(),
        gold_frame["day"].min(),
    )
    cal, d = [], as_date(first)
    while d <= END:
        cal.append(d)
        d += timedelta(days=1)
    m = Market(cal)
    for k, inst in names.items():
        f = crypto_frame.filter(pl.col("instrument") == inst)
        if f.height:
            m.assets[k] = build_asset(f, cal, crypto=True)
    m.assets["GOLD"] = build_asset(gold_frame, cal, crypto=False)
    return m


# ---------- rules ----------


def r1(m: Market, i: int) -> Weights:
    def up(k: str) -> bool:
        a = m.assets[k]
        return m.eligible(k, i) and a.sma[i] is not None and m.px(k, i) > a.sma[i]

    trend = [k for k in CRYPTO if k in m.assets and up(k)]
    if trend:
        return {k: 1 / len(trend) for k in trend}
    if up("GOLD"):
        return {"GOLD": 1.0}
    return {}


def r2(m: Market, i: int) -> Weights:
    best, score = None, 0.0
    for k in (*CRYPTO, "GOLD"):
        if k not in m.assets or not m.eligible(k, i) or i < MOM_N:
            continue
        past = m.assets[k].close[i - MOM_N]
        if past is None:
            continue
        s = m.px(k, i) / past - 1
        if s > score:
            best, score = k, s
    return {best: 1.0} if best else {}


def state_of(w: Weights) -> str:
    if not w:
        return "cash"
    return "gold" if "GOLD" in w else "crypto"


def weights_for_state(m: Market, i: int, state: str) -> Weights:
    if state == "crypto":
        ks = [k for k in CRYPTO if k in m.assets and m.eligible(k, i)]
        return {k: 1 / len(ks) for k in ks} if ks else {}
    if state == "gold":
        return {"GOLD": 1.0} if m.eligible("GOLD", i) else {}
    return {}


# ---------- simulation ----------

Plan = Callable[[int], Weights | None]  # None = keep holdings


def run_full(m: Market, plan: Plan, a: int, b: int, decisions: set[int]) -> list[float]:
    """Form A: allocate equity to the weights; trade only the difference."""
    units: dict[str, float] = {}
    cash, values = 1.0, [1.0]
    for i in range(a, b + 1):
        if i in decisions:
            w = plan(i)
            if w is not None:
                value = cash + sum(u * m.px(k, i) for k, u in units.items())
                cur = {k: u * m.px(k, i) for k, u in units.items()}
                cost = sum(
                    abs(w.get(k, 0.0) * value - cur.get(k, 0.0)) * COST[k]
                    for k in set(w) | set(cur)
                )
                value -= cost
                units = {k: wk * value / m.px(k, i) for k, wk in w.items()}
                cash = value * (1 - sum(w.values()))
        values.append(cash + sum(u * m.px(k, i) for k, u in units.items()))
    return values


def run_bot(
    m: Market, plan: Plan, a: int, b: int, decisions: set[int], stats: dict | None = None
) -> list[float]:
    """Form B: weekly round trip, 1% risk per position at a 1.5 ATR stop, exposure <= 1.0."""
    pos: dict[str, tuple[float, float]] = {}  # asset -> (units, stop price)
    cash, values = 1.0, [1.0]
    for i in range(a, b + 1):
        for k in list(pos):
            bar = m.assets[k].fresh[i]
            if bar is None:
                continue
            units, stop = pos[k]
            o, _h, lo = bar
            if o <= stop:
                px = o
            elif lo <= stop:
                px = stop
            else:
                continue
            cash += units * px * (1 - COST[k])
            del pos[k]
            if stats is not None:
                stats["stops"] = stats.get("stops", 0) + 1
        if i in decisions:
            for k, (units, _s) in pos.items():
                cash += units * m.px(k, i) * (1 - COST[k])
            pos = {}
            w = plan(i) or {}
            value = cash
            for k, wk in w.items():
                atr = m.assets[k].atr[i]
                if atr is None or atr <= 0:
                    continue
                price = m.px(k, i)
                dist = STOP_K * atr / price
                frac = min(wk, RISK / dist)
                spend = frac * value
                cash -= spend
                pos[k] = (spend * (1 - COST[k]) / price, price * (1 - dist))
                if stats is not None:
                    stats["entries"] = stats.get("entries", 0) + 1
                    stats["exposure"] = stats.get("exposure", 0.0) + frac
        values.append(cash + sum(u * m.px(k, i) for k, (u, _s) in pos.items()))
    return values


def metrics(values: list[float], days: list[date]) -> dict:
    rets = [values[j + 1] / values[j] - 1 for j in range(len(values) - 1)]
    mult = values[-1] / values[0]
    mu = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1))
    peak, mdd = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        mdd = max(mdd, 1 - v / peak)
    by_year: dict[int, float] = {}
    prev = values[0]
    for j, d in enumerate(days):
        if j + 1 == len(days) or days[j + 1].year != d.year:
            by_year[d.year] = values[j + 1] / prev - 1
            prev = values[j + 1]
    return {
        "multiple": mult,
        "cagr": mult ** (365 / len(rets)) - 1,
        "sharpe": mu / sd * math.sqrt(365) if sd > 0 else 0.0,
        "max_dd": mdd,
        "by_year": by_year,
    }


def p95(xs: list[float]) -> float:
    s = sorted(xs)
    return s[math.ceil(0.95 * len(s)) - 1]


def study(m: Market, window: str) -> dict:
    start = WINDOWS[window][2]
    a = m.cal.index(start)
    b = len(m.cal) - 1
    days = m.cal[a : b + 1]
    decisions = {i for i in range(a, b + 1) if m.cal[i].weekday() == DECISION_WEEKDAY}
    assert m.cal[a].weekday() == DECISION_WEEKDAY and a in decisions
    out: dict = {"window": window, "start": str(start), "end": str(m.cal[b])}

    def first_of_month(i: int) -> bool:
        return i == a or m.cal[i].month != m.cal[i - 7].month

    bench = {
        "hold_btc": lambda i: {"BTC": 1.0} if i == a else None,
        "hold_gold": lambda i: {"GOLD": 1.0} if i == a else None,
        "fifty_fifty": lambda i: {"BTC": 0.5, "GOLD": 0.5} if first_of_month(i) else None,
    }
    out["benchmarks"] = {
        name: metrics(run_full(m, p, a, b, decisions), days) for name, p in bench.items()
    }
    rules = {"R1": lambda i: r1(m, i), "R2": lambda i: r2(m, i)}
    for name, rule in rules.items():
        states = [state_of(rule(i)) for i in sorted(decisions)]
        share = {s: states.count(s) / len(states) for s in ("crypto", "gold", "cash")}
        stats: dict = {}
        res = {
            "A": metrics(run_full(m, rule, a, b, decisions), days),
            "B": metrics(run_bot(m, rule, a, b, decisions, stats), days),
            "weeks": share,
            "bot_stats": {
                "entries": stats.get("entries", 0),
                "stops": stats.get("stops", 0),
                "mean_exposure": stats.get("exposure", 0.0) / max(1, stats.get("entries", 0)),
            },
        }
        if name == "R1":
            labels = list(share)
            probs = [share[s] for s in labels]
            rand = {"A": [], "B": []}
            for seed in SEEDS:
                rng = random.Random(seed)
                picks = {i: rng.choices(labels, probs)[0] for i in sorted(decisions)}

                def plan(i: int, picks: dict[int, str] = picks) -> Weights:
                    return weights_for_state(m, i, picks[i])

                rand["A"].append(metrics(run_full(m, plan, a, b, decisions), days)["sharpe"])
                rand["B"].append(metrics(run_bot(m, plan, a, b, decisions), days)["sharpe"])
            res["random_sharpe"] = {
                f: {"median": sorted(v)[len(v) // 2], "p95": p95(v)} for f, v in rand.items()
            }
            res["checks"] = {f: checks(res, out["benchmarks"], f) for f in ("A", "B")}
        out[name] = res
    return out


def checks(res: dict, bench: dict, form: str) -> dict:
    r = res[form]
    return {
        "1_cagr_above_0": r["cagr"] > 0,
        "2_sharpe_beats_btc_and_5050": r["sharpe"] > bench["hold_btc"]["sharpe"]
        and r["sharpe"] > bench["fifty_fifty"]["sharpe"],
        "3_sharpe_beats_random_p95": r["sharpe"] > res["random_sharpe"][form]["p95"],
        "4_drawdown_at_most_0.6x_btc": r["max_dd"] <= 0.6 * bench["hold_btc"]["max_dd"],
    }


def main() -> None:
    root, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {w: study(load_market(root, w), w) for w in WINDOWS}
    verdict = {}
    for form in ("A", "B"):
        ok = all(all(result[w]["R1"]["checks"][form].values()) for w in WINDOWS)
        verdict[form] = "passes" if ok else "fails"
    if verdict["B"] == "passes":
        result["verdict"] = "confirmed (R1-B)"
    elif verdict["A"] == "passes":
        result["verdict"] = "R1-B fails; R1-A passes (idea needs rules the bot forbids)"
    else:
        result["verdict"] = "no edge (R1-A and R1-B fail)"
    (out_dir / "rotation.json").write_text(json.dumps(result, indent=1, default=str))
    print(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
