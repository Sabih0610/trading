import sys

sys.path.insert(0, sys.argv[1])
import numpy as np
import scalp_sim as s

print("horizon  | typical move (median abs) | win rate needed at 0.20% round trip | at 0.28%")
for sym in s.SYMBOLS:
    c = s.load(sym)["close"].to_numpy()
    for name, k in (
        ("1 min", 1),
        ("5 min", 5),
        ("15 min", 15),
        ("1 hour", 60),
        ("4 hours", 240),
        ("1 day", 1440),
    ):
        r = np.abs(np.log(c[k:] / c[:-k]))
        m = float(np.median(r))
        cells = []
        for cost in (0.0020, 0.0028):
            need = 0.5 + cost / (2 * m)
            cells.append(">100% (impossible)" if need >= 1 else f"{need:.0%}")
        print(f"{sym} {name:8s} | {m:.3%} | {cells[0]} | {cells[1]}")
