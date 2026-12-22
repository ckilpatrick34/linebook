"""College: the frozen model settled at the opening line instead of the close. Writes data/openers.json.

Each week is priced from what was known before any of its games were played. Old seasons 2013-2019, new seasons
2021-2025 (no openers exist for 2020). The flag is the gap with the most total profit on old seasons. That rule was written after the
new seasons had been seen, so the live record is the real test."""
import json, sys
from pathlib import Path
from unittest.mock import patch
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
from kilbook import college, ratings
from evaluate import bets, record


def openers(g):
    """Reuse the closing-line parser on the opening columns."""
    real = pd.read_csv
    def swap(*a, **k):
        d = real(*a, **k)
        if "opening_lines" in d:
            d["lines"] = d.opening_lines
        return d
    with patch.object(pd, "read_csv", swap):
        return college._archive_lines(g)


G = college.load(); G = G[G.season <= 2025]
sp, to = openers(G)
G = G.assign(gameday=G.groupby(["season", "week"]).gameday.transform("min")).sort_values(["gameday", "game_id"]).reset_index(drop=True)
out = {}
for kind, op, y, close in (("margin", sp, "result", "spread_line"), ("total", to, "total", "total_line")):
    p = ratings.run(G, kind, json.load(open(ROOT / f"research/best_cfb_{kind}_fused.json")))[0]
    d = pd.DataFrame({"season": G.season, "p": p, "y": G[y], "line": G.game_id.map(op), "close": G[close], "up": -110., "down": -110.}).dropna()
    d = d[(d.line - d.close).abs() < 25]
    split = {"dev": d[d.season.between(2013, 2019)], "new": d[d.season.between(2021, 2025)]}
    def score(x):
        return {**record(x), "clv": round(float((np.sign(x.p - x.line) * (x.close - x.line)).mean()), 2)}
    grid = {t: {k: score(bets(s, "p", t)) for k, s in split.items()} for t in range(1, 8)}
    for t, r in grid.items(): print(kind, t, r)
    t = max(grid, key=lambda t: grid[t]["dev"]["units"])
    x = pd.concat([bets(s, "p", t) for s in split.values()])
    out[kind] = {"flag": t, **grid[t], "seasons": {str(s): record(v) for s, v in x.groupby("season")}}
    print("chosen", kind, t, out[kind]["seasons"])
(ROOT / "data/openers.json").write_text(json.dumps(out, indent=1) + "\n")
