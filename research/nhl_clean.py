"""Test 23: test 21's frozen NHL chance on the seasons ending 2020-2022. Rules in docs/RESEARCH.md. usage: nhl_clean.py check|final"""
import json
import sys
from statistics import median

import numpy as np
import pandas as pd

import nhl_goalies as n
from kilbook import ratings

OLD = n.ROOT / ".cache" / "espn_nhl_old.jsonl"
dec = lambda o: 1 + (o / 100 if o > 0 else 100 / -o)


def sane(books):
    """[(price home, price away)] in decimals from books quoting the whole game, two ways."""
    p = [(dec(b["hml"]), dec(b["aml"])) for b in books if b.get("hml") and b.get("aml") and min(abs(b["hml"]), abs(b["aml"])) >= 100]
    return [(h, a) for h, a in p if 1.005 <= 1 / h + 1 / a <= 1.08]


def load():
    rows = [r for r in map(json.loads, open(OLD)) if r["stype"] in (2, 3) and r["home_score"] is not None and 2019 <= r["season"] <= 2022]
    rows = list({r["id"]: r for r in rows}.values())
    quotes = {r["id"]: sane(r["books"]) for r in rows}
    fair = lambda q: float(median(n.norm.ppf((1 / h) / (1 / h + 1 / a)) for h, a in q) * n.SD) if q else None
    real = n.daily.consensus
    n.daily.consensus = lambda books, lg, kind: np.nan if fair(sane(books)) is None else fair(sane(books))  # same reader, sane books only
    path = n.ROOT / ".cache" / "espn_nhl.jsonl"
    keep, tmp = path.read_bytes(), n.ROOT / ".cache" / "old"
    tmp.mkdir(exist_ok=True)
    (tmp / ".cache").mkdir(exist_ok=True)
    (tmp / ".cache" / "espn_nhl.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    root = n.ROOT
    n.ROOT = tmp
    try:
        g, box = n.load(2022)
    finally:
        n.ROOT, n.daily.consensus = root, real
    assert path.read_bytes() == keep
    return g, box, quotes


def base(g):
    """The rating used on the site today. 2019 has no prices, so it is warmed up on scores alone."""
    p = json.loads((n.ROOT / "kilbook" / "config.json").read_text())["nhl"]["margin"]["params"]
    d = g.assign(gameday=g.day, result=g.y, spread_line=g.close, total=np.nan, total_line=np.nan, epa_margin=np.nan, epa_total=np.nan)
    return pd.Series(ratings.run(d, "margin", p)[0], index=g.index)


def check():
    g, box, quotes = load()
    s = g.groupby("season").agg(games=("id", "size"), matched=("game", lambda v: v.notna().mean()), priced=("close", lambda v: v.notna().mean()), ties=("y", lambda v: (v == 0).sum()))
    s["books"] = g.id.map(lambda i: len(quotes[i])).groupby(g.season).median()
    print(s.round(3).to_string())
    x, a = n.inputs(g, box, **json.loads(n.OUT.read_text())["cfg"]), base(g)
    print(x.groupby(g.season).std().round(3).to_string())
    m = g.season >= 2020
    print("rating to closing line, correlation", round(a[m].corr(g.close[m]), 3), "| twice the same box score", int(g.game.dropna().duplicated().sum()))
    return s


def final():
    s = check().loc[2020:]
    assert (s.matched >= 0.98).all() and (s.priced >= 0.95).all()
    p = json.loads(n.OUT.read_text())
    g, box, quotes = load()
    a, win = base(g), (g.y > 0).astype(float)
    q = pd.Series(n.chance(p["kind"], a, n.inputs(g, box, **p["cfg"]), p["w"]), g.index)
    ok = (g.season >= 2020) & (g.y != 0) & g.close.notna()
    A, V = pd.Series(n.norm.cdf(a / n.SD), g.index), pd.Series(n.norm.cdf(g.close / n.SD), g.index)
    ci = lambda d: f"{d.mean():+.4f} ({d.mean() - 1.96 * d.std() / len(d) ** .5:+.4f} to {d.mean() + 1.96 * d.std() / len(d) ** .5:+.4f})"
    for name, m in [("all", ok), *((str(y), ok & (g.season == y)) for y in (2020, 2021, 2022))]:
        L = {k: n.loss(np.asarray(c[m]), win[m]) for k, c in (("A", A), ("new", q), ("V", V))}
        print(f"{name:5} n={m.sum()} A {L['A'].mean():.4f} new {L['new'].mean():.4f} Vegas {L['V'].mean():.4f} | new-A {ci(L['new'] - L['A'])} | new-Vegas {ci(L['new'] - L['V'])}")
    for how in ("middle price", "best price"):
        u = []
        for i in g.index[ok]:
            h, w = ((median(x) if how == "middle price" else max(x)) for x in zip(*quotes[g.id[i]]))
            e = (q[i] * h - 1, (1 - q[i]) * w - 1)
            k = int(e[1] > e[0])
            if e[k] > 0.02:
                price, f = (h, w)[k], V[i] if k == 0 else 1 - V[i]
                u.append((price - 1 if (g.y[i] > 0) == (k == 0) else -1, f * price - 1, g.season[i]))
        u = np.array(u)
        print(f"{how}: {len(u)} bets, return {100 * u[:, 0].mean():+.1f}% ({100 * (u[:, 0].mean() - 1.96 * u[:, 0].std() / len(u) ** .5):+.1f} to {100 * (u[:, 0].mean() + 1.96 * u[:, 0].std() / len(u) ** .5):+.1f}), worth at the close {100 * u[:, 1].mean():+.1f}% |",
              {y: f"{100 * u[u[:, 2] == y, 0].mean():+.1f}% on {int((u[:, 2] == y).sum())}" for y in (2020, 2021, 2022)})


if __name__ == "__main__":
    {"check": check, "final": final}[sys.argv[1]]()
