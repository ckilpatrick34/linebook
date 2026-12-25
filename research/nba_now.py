"""Test 30: test 29's frozen NBA spread recipe on today's opening prices. Rules in docs/RESEARCH.md. usage: nba_now.py check|final"""
import json
import sys

import numpy as np
import pandas as pd

import nba_ten as t

sys.path.insert(0, str(t.ROOT))
from kilbook import daily  # noqa: E402

dec = lambda a: 1 + (a / 100 if a > 0 else 100 / -a)


def load():
    """Old games as in test 29, new ones with ESPN's opening prices."""
    t.YEARS = range(2011, 2028)
    keep = {}
    old, _, g = t.table(True)
    for x in map(json.loads, open(t.CACHE / "espn_nba.jsonl")):
        if x["season"] >= 2024 and x["stype"] in (2, 3) and x["home_score"] is not None:
            o, tot = daily.prime(x["books"], "nba", "spread", True), daily.prime(x["books"], "nba", "total", True)
            c = daily.consensus(x["books"], "nba", "spread")
            keep[int(x["id"])] = {"game": int(x["id"]), "s": x["season"], "o_spread": o and o[1][0], "h_price": o and dec(o[1][1]), "a_price": o and dec(o[1][2]), "o_total": tot and tot[1][0], "c_spread": c, "book": o and o[0], "m": x["home_score"] - x["away_score"]}
    e = pd.DataFrame(keep.values()).drop_duplicates("game")
    return old, e, e.merge(g, on="game", how="left")


def check():
    old, e, j = load()
    s = pd.DataFrame({"games": j.groupby("s").size(), "matched": j.groupby("s").season.count() / j.groupby("s").size(), "same_result": (j.m == j.margin).groupby(j.s).mean(),
                      "opening": j.o_spread.notna().groupby(j.s).mean(), "closing": j.c_spread.notna().groupby(j.s).mean(),
                      "cut": (1 / j.h_price + 1 / j.a_price).groupby(j.s).median(), "move": (j.c_spread - j.o_spread).abs().groupby(j.s).mean()})
    print(s.round(3).to_string())
    return old, j, s


def final():
    old, j, s = check()
    assert (s.matched >= 0.98).all() and (s.opening >= 0.90).all()
    p = json.loads(t.OUT.read_text())["spread"]
    j = j[j.season.notna() & j.o_spread.notna() & j.c_spread.notna()].assign(ok_spread=True, c_total=np.nan, o_total=lambda d: d.o_total.astype(float))
    v, X, o, c, _ = t.sides(old, "spread")
    w, Z, at, close, y = t.sides(j, "spread")
    q = t.fit(p["kind"], X, c - o, Z)
    print("predicted against real move: correlation", round(np.corrcoef(q, close - at)[0, 1], 3))
    k = np.abs(q) >= p["cut"]
    side = np.sign(q[k])
    pay = np.where(side > 0, w.h_price[k], w.a_price[k]).astype(float)
    win, gain = side * (y - at)[k].to_numpy(), side * (close - at)[k].to_numpy()
    r = np.where(win > 0, pay - 1, np.where(win < 0, -1.0, 0.0))
    worth = np.array([t.N.cdf(x / t.SD["spread"]) for x in gain]) * pay - 1
    sp = lambda x: f"{100 * x.mean():+.2f}% ({100 * (x.mean() - 1.96 * x.std() / len(x) ** .5):+.2f} to {100 * (x.mean() + 1.96 * x.std() / len(x) ** .5):+.2f})"
    yr = w.season[k].to_numpy()
    print(f"{len(r)} bets, {(win > 0).sum()}-{(win < 0).sum()}-{(win == 0).sum()}, return {sp(r)}, worth {sp(worth)}, points gained {gain.mean():+.2f} |", {int(a): f"{100 * r[yr == a].mean():+.1f}% worth {100 * worth[yr == a].mean():+.1f}% on {(yr == a).sum()}" for a in sorted(set(yr))})


if __name__ == "__main__":
    {"check": check, "final": final}[sys.argv[1]]()
