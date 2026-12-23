"""Blockchain-activity test (idea 15), pre-2025 data only.

Rules and pass marks are fixed in reports/research/blockchain-activity.md. Run:

    python -I scripts/research/blockchain_activity.py <data root> <coin metrics json> <out dir>
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import date, timedelta
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import five_idea_batch as f
import rotation_gold as g

ALPHA = 0.05 / 7
RULES = ("C1", "C2")
Series = dict[str, dict[date, float]]  # "BTC:CapMVRVCur" -> day -> value


def load(path: Path) -> Series:
    out: Series = {}
    for row in json.loads(path.read_text(encoding="utf-8"))["data"]:
        day = date.fromisoformat(row["time"][:10])
        assert day < g.HOLDOUT, "2025+ data must not be used"
        for metric in ("AdrActCnt", "CapMVRVCur"):
            if row.get(metric) is not None:
                out.setdefault(f"{row['asset'].upper()}:{metric}", {})[day] = float(row[metric])
    return out


def past(s: dict[date, float], last: date, days: int) -> list[float]:
    """Values of the ``days`` calendar days ending at ``last``; missing days are left out."""
    return [s[d] for n in range(days) if (d := last - timedelta(days=n)) in s]


def signal(rule: str, data: Series, coin: str, decision: date) -> bool:
    last = decision - timedelta(days=1)  # Thursday's close uses values up to Wednesday
    if rule == "C1":
        s = data[f"{coin}:CapMVRVCur"]
        before = past(s, last - timedelta(days=1), 1460)
        return last in s and len(before) >= 730 and s[last] < statistics.median(before)
    s = data[f"{coin}:AdrActCnt"]
    new, old = past(s, last, 30), past(s, last - timedelta(days=90), 30)
    return len(new) == len(old) == 30 and sum(new) > sum(old)


def build(m: g.Market, rule: str, data: Series, a: int, b: int) -> list[f.Entry]:
    return [
        f.Entry(i, k, 0.5, 1.0, 7)
        for i in f.fridays(m, a, b)
        for k in ("BTC", "ETH")
        if m.eligible(k, i) and signal(rule, data, k, m.cal[i])
    ]


def main() -> None:
    root, data, out_dir = Path(sys.argv[1]), load(Path(sys.argv[2])), Path(sys.argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)
    m, early = g.load_market(root, "binance"), g.load_market(root, "kraken")
    a, b = f.window(m, f.MAIN)
    ea, eb = f.window(early, f.EARLY)
    days, every = m.cal[a : b + 1], set(range(a, b + 1))
    btc = g.metrics(g.run_full(m, lambda i: {"BTC": 1.0} if i == a else None, a, b, every), days)
    half = {"BTC": 0.5, "GOLD": 0.5}
    mix = g.metrics(
        g.run_full(m, lambda i: half if i == a or m.cal[i].day == 1 else None, a, b, every), days
    )
    bar = max(btc["sharpe"], mix["sharpe"])
    result = {}
    with Pool(8, initializer=f._init, initargs=(m,)) as pool:
        for rule in RULES:
            entries = build(m, rule, data, a, b)
            values, stats = f.simulate(m, entries, a, b)
            res = g.metrics(values, days)
            double = g.metrics(f.simulate(m, entries, a, b, costx=2.0)[0], days)
            shifted = f.nulls(m, "R1", entries, a, b)  # weekly circular shifts
            rand = pool.map(f._sharpe, [(e, a, b) for e in shifted], 8)
            p = (1 + sum(s >= res["sharpe"] for s in rand)) / (1 + len(rand))
            ev, est = f.simulate(early, build(early, rule, data, ea, eb), ea, eb)
            before = g.metrics(ev, early.cal[ea : eb + 1])
            checks = {
                "1_cagr": res["cagr"] > 0,
                "2_beats_holding": res["sharpe"] > bar,
                "3_random_p": p <= ALPHA,
                "4_drawdown": res["max_dd"] <= 0.6 * btc["max_dd"],
                "5_earlier_years": before["cagr"] > 0,
                "6_double_costs": double["cagr"] > 0,
            }
            result[rule] = {
                "main": res | {"stats": stats},
                "benchmark_sharpe": bar,
                "random": {"n": len(rand), "median": sorted(rand)[len(rand) // 2], "p": p},
                "early": before | {"stats": est},
                "double_cost_cagr": double["cagr"],
                "checks": checks,
                "verdict": "pass" if all(checks.values()) else "fail",
            }
            print(
                f"{rule} {result[rule]['verdict']}: cagr {res['cagr']:+.1%} "
                f"sharpe {res['sharpe']:.2f} (needs {bar:.2f}) dd {res['max_dd']:.0%} {stats} "
                f"p {p:.3f} (n {len(rand)}) early {before['cagr']:+.1%} {est} "
                f"2x cost {double['cagr']:+.1%} failed {[k for k, v in checks.items() if not v]}"
            )
    (out_dir / "result.json").write_text(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
