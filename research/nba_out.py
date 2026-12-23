"""Test 19: an NBA spread that knows who is out. Rules in docs/RESEARCH.md. usage: nba_out.py choose|final"""
import itertools
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd

CACHE = Path(__file__).resolve().parent.parent / ".cache"
OUT = Path(__file__).with_suffix(".json")
W = {"points": 1, "field_goals_made": .4, "field_goals_attempted": -.7, "free_throws_attempted": -.4, "free_throws_made": .4, "offensive_rebounds": .7, "defensive_rebounds": .3,
     "steals": 1, "assists": .7, "blocks": .7, "fouls": -.4, "turnovers": -1}  # Hollinger's game score, the usual public weights


def load(last):
    g = pd.read_pickle(CACHE / "deep_nba_0.pkl")
    g = g[g.season <= last].sort_values(["day", "id"]).reset_index(drop=True)
    b = pd.concat([pd.read_parquet(p, columns=["game_id", "team_id", "athlete_id", "minutes", "starter", *W]) for p in sorted(CACHE.glob("pb_nba_*.parquet"))])
    b = b[b.minutes.fillna(0) > 0]
    b = b.assign(v=sum(b[c].fillna(0).astype(float) * w for c, w in W.items()), id=b.game_id.astype(str), t=b.team_id.astype(str))
    box = defaultdict(list)
    for r in b[["id", "t", "athlete_id", "minutes", "starter", "v"]].itertuples(index=False):
        box[r.id, r.t].append((r.athlete_id, float(r.minutes), float(r.v), bool(r.starter)))
    return g, box


def strengths(g, box, hide=0.0, shrink=600, half=25, mem=0.15, roster=15, seed=0):
    """For each game and side: strength of who is available less the strength the rating has been learning from, minutes and starters missing, rest."""
    rng = np.random.default_rng(seed)
    val, mins, use, last, ref, day = {}, {}, {}, defaultdict(lambda: deque(maxlen=roster)), {}, {}
    lam, mean = 0.5 ** (1 / half), 0.30
    X = np.full((len(g), 8), np.nan)

    def strength(ps):
        w = np.array([use[p] for p in ps])
        if w.sum() < 100:
            return None
        for _ in range(4):  # share out 240 minutes, nobody over 40
            w = np.minimum(w * 240 / w.sum(), 40)
        return float(w @ np.array([(val[p] + mean * shrink) / (mins[p] + shrink) - mean for p in ps]))

    rows, i = g[["id", "day", "season", "home_team", "away_team"]].to_records(index=False), 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j].day == rows[i].day:
            j += 1
        tonight = {}
        for r in range(i, j):
            for s, t in ((0, rows[r].home_team), (1, rows[r].away_team)):
                t = str(t)
                played = {p for p, *_ in box[rows[r].id, t]}
                pool = {p for ps in last[t] for p in ps}
                if not played or len(last[t]) < 3:
                    continue
                out = {p for p in pool - played if use[p] >= 8 and rng.random() >= hide}
                now = strength(sorted(pool - out))
                tonight[t] = strength(sorted(pool & played))
                if now is None or t not in ref:
                    continue
                X[r, s], X[r, 2 + s] = now - ref[t], sum(use[p] for p in out)
                X[r, 4 + s], X[r, 6 + s] = sum(use[p] >= 26 for p in out), min(rows[r].day - day.get(t, -9), 7)
        for r in range(i, j):
            for t in (str(rows[r].home_team), str(rows[r].away_team)):
                ps = box[rows[r].id, t]
                if not ps:
                    continue
                if (s := tonight.get(t)) is not None:
                    ref[t] = s if t not in ref else ref[t] + mem * (s - ref[t])
                for p, m, v, _ in ps:
                    val[p], mins[p] = val.get(p, 0) * lam + v, mins.get(p, 0) * lam + m
                    use[p] = m if p not in use else use[p] + 0.2 * (m - use[p])
                last[t].append([p for p, *_ in ps])
                day[t] = rows[r].day
        i = j
    X = np.nan_to_num(X)
    return pd.DataFrame({"d": X[:, 0] - X[:, 1], "h": X[:, 0], "a": X[:, 1], "mh": X[:, 2], "ma": X[:, 3], "sh": X[:, 4], "sa": X[:, 5], "rh": X[:, 6], "ra": X[:, 7]}, index=g.index)


def slope(d, y):
    return float((d * y).sum() / (d * d).sum())


GRID = [dict(shrink=a, half=b, mem=c, roster=r) for a, b, c, r in itertools.product((300, 900), (15, 40), (0.08, 0.2, 0.5), (15,))]
TREES = [dict(num_leaves=n, min_data_in_leaf=m, rounds=r) for n in (4, 8) for m in (50, 150) for r in (50, 150)]


def tree(x, y, tr, te, c):
    import lightgbm as lgb
    p = dict(objective="regression", learning_rate=0.03, bagging_fraction=0.7, bagging_freq=1, feature_fraction=0.6, lambda_l2=10, verbose=-1, num_threads=2, seed=0, num_leaves=c["num_leaves"], min_data_in_leaf=c["min_data_in_leaf"])
    return lgb.train(p, lgb.Dataset(x[tr], y[tr]), c["rounds"]).predict(x[te])


def price(g, box, cfg, beta, kind, trees, fit, seasons, hide=0.0, seed=0):
    """The new line. Everything fitted comes from the `fit` seasons with all absences known."""
    x, full = strengths(g, box, hide, seed=seed, **cfg), strengths(g, box, **cfg)
    base = g.fused_margin
    out = base + beta * x.d
    if kind == "C":
        tr, te = g.season.isin(fit), g.season.isin(seasons)
        z, f = x.assign(base=base), full.assign(base=base)
        import lightgbm  # noqa: F401
        both = pd.concat([f[tr], z[te]], ignore_index=True)
        n = int(tr.sum())
        y = np.concatenate([(g.margin - base - beta * full.d)[tr], np.zeros(int(te.sum()))])
        out[te] += tree(both, y, np.arange(len(both)) < n, np.arange(len(both)) >= n, trees)
    return out


def choose():
    g, box = load(2025)
    dev, mid, y = g.season.isin([2023, 2024]), g.season == 2025, g.margin - g.fused_margin
    miss = lambda p, m: float((g.margin - p)[m].abs().mean())
    best = None
    for c in GRID:
        x = strengths(g, box, **c)
        b = slope(x.d[dev], y[dev])
        s = miss(g.fused_margin + b * x.d, dev)
        print(c, round(b, 3), round(s, 4), flush=True)
        if best is None or s < best[0]:
            best = (s, c, b)
    _, cfg, beta = best
    tr = min(TREES, key=lambda c: np.mean([miss(price(g, box, cfg, beta, "C", c, [f], [t]), g.season == t) for f, t in ((2023, 2024), (2024, 2023))]))
    B, C = price(g, box, cfg, beta, "B", None, None, None), price(g, box, cfg, beta, "C", tr, [2023, 2024], [2025])
    r = {n: [round(miss(p, dev), 3) if n != "C" else None, round(miss(p, mid), 3)] for n, p in (("A", g.fused_margin), ("B", B), ("C", C), ("Vegas", g.margin_close))}
    kind = "C" if r["C"][1] < r["B"][1] else "B"
    OUT.write_text(json.dumps({"kind": kind, "cfg": cfg, "beta": beta, "trees": tr, "misses_2023_2024_then_2025": r}, indent=1) + "\n")
    print(OUT.read_text())


def final():
    p = json.loads(OUT.read_text())
    g, box = load(2027)
    rows = [("known", 0.0)] + [("25% hidden", 0.25)]
    for name, hide in rows:
        new = price(g, box, p["cfg"], p["beta"], p["kind"], p["trees"], [2023, 2024, 2025], [2026, 2027], hide, seed=1)
        for n, m in (("2026-27", g.season >= 2026), ("2026", g.season == 2026), ("2027", g.season == 2027)):
            m = m & g.margin_close.notna()
            t, us, old, v = g.margin[m], new[m], g.fused_margin[m], g.margin_close[m]
            d = (t - us).abs() - (t - old).abs()
            w, e = np.sign(us - v) * np.sign(t - v), 1.96 * d.std() / len(d) ** .5
            print(f"{name:10} {n:7} n={m.sum()} A {(t - old).abs().mean():.3f} new {(t - us).abs().mean():.3f} Vegas {(t - v).abs().mean():.3f} | {d.mean():+.3f} ({d.mean() - e:+.3f} to {d.mean() + e:+.3f}) | side {(w > 0).sum()}-{(w < 0).sum()} | gap to Vegas {(us - v).abs().mean():.2f} was {(old - v).abs().mean():.2f}")


if __name__ == "__main__":
    {"choose": choose, "final": final}[sys.argv[1]]()
