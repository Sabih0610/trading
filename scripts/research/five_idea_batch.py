"""Batch test of five untested crypto/gold ideas, pre-2025 data only.

Rules, limits and pass marks are fixed in reports/research/five-idea-batch.md. Run:

    python -I scripts/research/five_idea_batch.py <data root> <out dir> [--check]
"""

from __future__ import annotations

import json
import math
import random
import sys
from datetime import UTC, date, datetime, timedelta
from multiprocessing import Pool
from pathlib import Path
from typing import NamedTuple

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import itertools

import rotation_gold as g

from tb.silver.daily_bars import load_silver
from tb.silver.treasury import load_context

RISK = {"BTC": 0.005, "ETH": 0.005, "SOL": 0.005, "GOLD": 0.0025}
DAILY_LOSS, SEED, DRAWS, ALPHA = 0.02, 20261222, 500, 0.01
MAIN = ("binance", date(2018, 4, 5), date(2024, 12, 30))
EARLY = ("kraken", date(2014, 6, 5), date(2018, 4, 4))
S16_WINDOW = ("binance", date(2021, 2, 4), date(2024, 12, 30))
RULES = ("S6", "S11", "S12a", "S12b", "S16", "R1")


class Entry(NamedTuple):
    i: int  # bought at the close of calendar day i
    asset: str
    weight: float
    risk_mult: float
    hold: int  # sold at the close of day i + hold


def own_closes(m: g.Market, k: str) -> list[float]:
    a = m.assets[k]
    return [c for c, f in zip(a.close, a.fresh, strict=True) if f is not None and c is not None]


def simulate(
    m: g.Market,
    entries: list[Entry],
    a: int,
    b: int,
    costx: float = 1.0,
    risk: dict[str, float] | None = None,
    daily_loss: float | None = DAILY_LOSS,
) -> tuple[list[float], dict[str, int]]:
    risk = RISK if risk is None else risk
    by_day: dict[int, list[Entry]] = {}
    for e in entries:
        by_day.setdefault(e.i, []).append(e)
    pos: dict[str, tuple[float, float, int]] = {}  # units, stop, exit day
    cash, values = 1.0, [1.0]
    stats = {"trades": 0, "stops": 0, "loss_days": 0}

    def cost(k: str) -> float:
        return g.COST[k] * costx

    for i in range(a, b + 1):
        for k in list(pos):
            bar = m.assets[k].fresh[i]
            units, stop, _ = pos[k]
            if bar is None or (bar[0] > stop and bar[2] > stop):
                continue
            cash += units * min(stop, bar[0]) * (1 - cost(k))
            del pos[k]
            stats["stops"] += 1
        marked = cash + sum(u * m.px(k, i) for k, (u, _s, _x) in pos.items())
        halted = daily_loss is not None and marked <= values[-1] * (1 - daily_loss)
        stats["loss_days"] += int(halted)
        for k in list(pos):
            if halted or i >= pos[k][2]:
                cash += pos[k][0] * m.px(k, i) * (1 - cost(k))
                del pos[k]
        held = sum(u * m.px(k, i) for k, (u, _s, _x) in pos.items())
        equity = cash + held
        for e in [] if halted else by_day.get(i, []):
            atr = m.assets[e.asset].atr[i]
            if e.asset in pos or atr is None or atr <= 0:
                continue
            price = m.px(e.asset, i)
            dist = g.STOP_K * atr / price
            spend = min(e.weight, risk[e.asset] * e.risk_mult / dist) * equity
            spend = min(spend, equity - held, cash)
            if spend <= 0:
                continue
            cash -= spend
            held += spend
            units = spend * (1 - cost(e.asset)) / price
            pos[e.asset] = (units, price * (1 - dist), i + e.hold)
            stats["trades"] += 1
        values.append(cash + sum(u * m.px(k, i) for k, (u, _s, _x) in pos.items()))
    return values, stats


def allowed(m: g.Market, e: Entry) -> bool:
    if not m.eligible(e.asset, e.i):
        return False
    # the fill lands at 00:00 UTC of the next day: no gold on Saturday or Sunday
    return e.asset != "GOLD" or (m.cal[e.i] + timedelta(days=1)).weekday() < 5


def coins(m: g.Market, i: int) -> list[str]:
    return [k for k in g.CRYPTO if k in m.assets and m.eligible(k, i)]


def basket(m: g.Market, i: int, hold: int) -> list[Entry]:
    ks = coins(m, i)
    return [Entry(i, k, 1 / len(ks), 1.0, hold) for k in ks]


def fridays(m: g.Market, a: int, b: int) -> list[int]:
    return [i for i in range(a, b + 1) if m.cal[i].weekday() == g.DECISION_WEEKDAY]


def second_last_day(d: date) -> bool:
    return (d + timedelta(days=1)).month == d.month and (d + timedelta(days=2)).month != d.month


def build(m: g.Market, rule: str, a: int, b: int, rates: dict[int, bool]) -> list[Entry]:
    out: list[Entry] = []
    own = {k: own_closes(m, k) for k in m.assets}
    if rule == "R1":
        for i in fridays(m, a, b):
            out += [Entry(i, k, w, 1.0, 7) for k, w in g.r1(m, i).items()]
    elif rule == "S6":

        def score(k: str, i: int) -> float:
            seen = own[k][: m.assets[k].nbars[i]]
            return sum(m.px(k, i) > sum(seen[-n:]) / n for n in (50, 100, 200)) / 3

        for i in fridays(m, a, b):
            ks = coins(m, i)
            w = {k: score(k, i) for k in ks}
            out += [Entry(i, k, s / len(ks), s, 7) for k, s in w.items() if s > 0]
            left = 1 - sum(w.values()) / len(ks) if ks else 1.0
            gs = score("GOLD", i) if m.eligible("GOLD", i) else 0.0
            if left * gs > 1e-12:
                out.append(Entry(i, "GOLD", left * gs, gs, 7))
    elif rule == "S11":
        busy: dict[str, int] = {}
        for i in range(a, b + 1):
            for k in (*g.CRYPTO, "GOLD"):
                if k not in m.assets or m.assets[k].fresh[i] is None or busy.get(k, -1) > i:
                    continue
                e = Entry(i, k, 0.25, 1.0, 5)
                if not allowed(m, e):
                    continue
                seen = own[k][: m.assets[k].nbars[i]][-31:]
                rets = [y / x - 1 for x, y in itertools.pairwise(seen)]
                mu = sum(rets) / 30
                sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / 29)
                if seen[-1] / seen[-4] - 1 < -2 * sd * math.sqrt(3):
                    out.append(e)
                    busy[k] = i + 5
    elif rule == "S12a":
        for i in range(a, b + 1):
            if second_last_day(m.cal[i]):
                out += basket(m, i, 4)
    elif rule == "S12b":
        for i in range(a, b + 1):
            if m.cal[i].weekday() == 6:
                out += basket(m, i, 1)
    elif rule == "S16":
        out = [Entry(i, "GOLD", 1.0, 1.0, 7) for i in fridays(m, a, b) if rates.get(i)]
    return [e for e in out if allowed(m, e)]


def nulls(m: g.Market, rule: str, entries: list[Entry], a: int, b: int) -> list[list[Entry]]:
    rng, n = random.Random(SEED), b - a + 1

    def moved(k: int, span: int) -> list[Entry]:
        new = [e._replace(i=a + (e.i - a + k) % span) for e in entries]
        return [e for e in sorted(new) if e.i <= b and allowed(m, e)]

    if rule in ("S6", "S16", "R1"):
        weeks = len(fridays(m, a, b))
        return [moved(7 * w, 7 * weeks) for w in range(5, weeks - 4)]
    if rule == "S11":
        return [moved(rng.randrange(30, n - 29), n) for _ in range(DRAWS)]
    out = []
    for _ in range(DRAWS):
        plan: list[Entry] = []
        i = a
        while i <= b:
            if rule == "S12b":
                j, step = i + rng.randrange(7), 7
            else:
                first = m.cal[i].replace(day=1)
                step = ((first + timedelta(days=32)).replace(day=1) - m.cal[i]).days
                j = i + rng.randrange(step)
            if j <= b:
                plan += basket(m, j, 1 if rule == "S12b" else 4)
            i += step
        out.append(plan)
    return out


def rate_signal(root: Path, m: g.Market) -> dict[int, bool]:
    """True where the 10-year yield and the dollar index are both below 60 observations ago."""
    now = datetime.now(UTC)
    load_context(root, now)  # checks rights and checksums before the yields are read
    files = list(
        (root / "data/silver/us_treasury/us-treasury-par-yield-2020-2024").rglob("*.parquet")
    )
    assert len(files) == 1
    yields = [
        (r["known_at"], float(r["10y"]))
        for r in pl.read_parquet(files[0]).sort("known_at").iter_rows(named=True)
        if r["10y"] is not None
    ]
    yields = [(datetime.fromisoformat(k) if isinstance(k, str) else k, y) for k, y in yields]
    dollar = g.build_asset(
        load_silver(root, g.GOLD_DS, now).filter(pl.col("instrument") == "UDXUSD"), m.cal, False
    )
    own = [c for c, f in zip(dollar.close, dollar.fresh, strict=True) if f and c is not None]
    out: dict[int, bool] = {}
    for i, d in enumerate(m.cal):
        end = datetime.combine(d + timedelta(days=1), datetime.min.time(), UTC)
        seen = [y for k, y in yields if k <= end]
        usd = own[: dollar.nbars[i]]
        if len(seen) > 60 and len(usd) > 60:
            out[i] = seen[-1] < seen[-61] and usd[-1] < usd[-61]
    return out


_M: g.Market


def _init(m: g.Market) -> None:
    global _M
    _M = m


def _sharpe(job: tuple[list[Entry], int, int]) -> float:
    e, a, b = job
    return g.metrics(simulate(_M, e, a, b)[0], _M.cal[a : b + 1])["sharpe"]


def window(m: g.Market, w: tuple[str, date, date]) -> tuple[int, int]:
    return m.cal.index(w[1]), m.cal.index(w[2])


def main() -> None:
    root, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    markets = {w: g.load_market(root, w) for w in ("binance", "kraken")}
    if "--check" in sys.argv:  # mechanics only: must reproduce the D-0079 simulator exactly
        for name, m in markets.items():
            a, b = m.cal.index(g.WINDOWS[name][2]), len(m.cal) - 1
            dec = set(fridays(m, a, b))
            old = g.run_bot(m, lambda i, m=m: g.r1(m, i), a, b, dec)
            full = dict.fromkeys(RISK, 0.01)
            new, _ = simulate(m, build(m, "R1", a, b, {}), a, b, risk=full, daily_loss=None)
            worst = max(abs(x - y) for x, y in zip(old, new, strict=True))
            print(name, "largest difference from the D-0079 simulator:", worst)
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    m, early = markets["binance"], markets["kraken"]
    rates = rate_signal(root, m)
    result: dict[str, dict] = {}
    with Pool(8, initializer=_init, initargs=(m,)) as pool:
        for rule in RULES:
            a, b = window(m, S16_WINDOW if rule == "S16" else MAIN)
            days = m.cal[a : b + 1]
            entries = build(m, rule, a, b, rates)
            values, stats = simulate(m, entries, a, b)
            res = g.metrics(values, days)
            double = g.metrics(simulate(m, entries, a, b, costx=2.0)[0], days)
            rand = pool.map(_sharpe, [(e, a, b) for e in nulls(m, rule, entries, a, b)], 8)
            p = (1 + sum(s >= res["sharpe"] for s in rand)) / (1 + len(rand))
            dec = set(range(a, b + 1))

            def hold(asset: str, m=m, a=a, b=b, days=days, dec=dec) -> dict:
                plan = lambda i: {asset: 1.0} if i == a else None  # noqa: E731
                return g.metrics(g.run_full(m, plan, a, b, dec), days)

            def mix(i: int, a: int = a, m: g.Market = m) -> dict[str, float] | None:
                first = i == a or m.cal[i].day == 1
                return {"BTC": 0.5, "GOLD": 0.5} if first else None

            btc, gold = hold("BTC"), hold("GOLD")
            fifty = g.metrics(g.run_full(m, mix, a, b, dec), days)
            bar = gold["sharpe"] if rule == "S16" else max(btc["sharpe"], fifty["sharpe"])
            dd = gold["max_dd"] if rule == "S16" else 0.6 * btc["max_dd"]
            before = None
            if rule != "S16":
                ea, eb = window(early, EARLY)
                ev, est = simulate(early, build(early, rule, ea, eb, {}), ea, eb)
                before = g.metrics(ev, early.cal[ea : eb + 1]) | {"stats": est}
            checks = {
                "1_cagr": res["cagr"] > 0,
                "2_beats_holding": res["sharpe"] > bar,
                "3_random_p": p <= ALPHA,
                "4_drawdown": res["max_dd"] <= dd,
                "5_earlier_years": before is not None and before["cagr"] > 0,
                "6_double_costs": double["cagr"] > 0,
            }
            result[rule] = {
                "main": res | {"stats": stats},
                "benchmark_sharpe": bar,
                "drawdown_limit": dd,
                "random": {"n": len(rand), "median": sorted(rand)[len(rand) // 2], "p": p},
                "early": before,
                "double_cost_cagr": double["cagr"],
                "checks": checks,
                "verdict": "pass" if all(checks.values()) else "fail",
            }
    (out_dir / "batch.json").write_text(json.dumps(result, indent=1, default=str))
    for rule, r in result.items():
        x, e = r["main"], r["early"]
        print(
            f"{rule:5}{r['verdict']:5} cagr {x['cagr']:+.1%} sharpe {x['sharpe']:.2f} "
            f"(bar {r['benchmark_sharpe']:.2f}) dd {x['max_dd']:.0%} {x['stats']} "
            f"p {r['random']['p']:.3f} (n {r['random']['n']}, median {r['random']['median']:.2f}) "
            f"early {'n/a' if e is None else format(e['cagr'], '+.1%')} "
            f"2x cost {r['double_cost_cagr']:+.1%} "
            f"failed {[k for k, v in r['checks'].items() if not v]}"
        )


if __name__ == "__main__":
    main()
