"""Test 24: shot quality on top of the closing line. Rules in docs/RESEARCH.md. usage: nhl_shots.py build|choose|check|final"""
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd
from scipy.optimize import minimize

import nhl_clean as c
import nhl_goalies as n

OUT, TABLE = Path(__file__).with_suffix(".json"), n.CACHE / "shots.pkl"
MEASURES = ("sog", "att5", "xg5", "xg", "att5_close", "xg5_close", "xg_close")
SPEEDS = (0.03, 0.06, 0.1)
TUNE, SCORE = (2023, 2024, 2025), (2020, 2021, 2022, 2026, 2027)


def build():
    """Home minus away, per game, for each measure."""
    out = []
    for y in range(2019, 2028):
        d = pd.read_parquet(n.CACHE / f"pbp_{y}.parquet", columns=["game_id", "event_type", "period_type", "event_team_type", "home_score", "away_score", "home_skaters", "away_skaters", "empty_net", "xg"])
        d = d[(d.period_type != "SHOOTOUT") & d.event_type.isin(["SHOT", "GOAL", "MISSED_SHOT"]) & d.event_team_type.isin(["home", "away"])]
        s = np.where(d.event_team_type == "home", 1.0, -1.0)
        goal = d.event_type == "GOAL"
        lead = d.home_score.astype(float) - d.away_score.astype(float) - np.where(goal, s, 0)  # the score when the shot was taken
        five, near = (d.home_skaters == 5) & (d.away_skaters == 5), lead.abs() <= 1
        xg = d.xg.fillna(0).astype(float) * ~d.empty_net.fillna(False).astype(bool)
        t = pd.DataFrame({"game": d.game_id, "sog": s * d.event_type.isin(["SHOT", "GOAL"]), "att5": s * five, "xg5": s * five * xg, "xg": s * xg,
                          "att5_close": s * (five & near), "xg5_close": s * (five & near) * xg, "xg_close": s * near * xg, "shots": 1.0, "total_xg": xg})
        out.append(t.groupby("game").sum())
    pd.concat(out).to_pickle(TABLE)
    print(pd.concat(out).describe().round(2).to_string())


def games():
    """All seasons in one table: closing chance and prices from sane books only, and the day's rest."""
    p = json.loads(n.OUT.read_text())["cfg"]
    a, box, quotes = c.load()
    a = a.assign(tired=n.inputs(a, box, **p).tired)
    b, box = n.load(2027)
    raw = {r["id"]: r for r in map(json.loads, open(n.ROOT / ".cache" / "espn_nhl.jsonl"))}
    for i in b.id:
        quotes[i] = c.sane(raw[i]["books"])
    b["close"] = [float(median(n.norm.ppf((1 / h) / (1 / h + 1 / w)) for h, w in quotes[i]) * n.SD) if quotes[i] else np.nan for i in b.id]
    b = b.assign(tired=n.inputs(b, box, **p).tired)
    g = pd.concat([a, b]).sort_values(["day", "id"]).reset_index(drop=True)
    return g.assign(v=g.close / n.SD, win=(g.y > 0) * 1.0), quotes, raw


def form(g, measure, k):
    """Each team's running, opponent-adjusted difference before each game: home less away."""
    t = pd.read_pickle(TABLE)[measure]
    hfa = float(t.loc[[i for i in g.game[g.season == 2019].dropna() if i in t.index]].mean())
    x, r, out, season, i = g.game.map(t).to_numpy(), defaultdict(float), np.zeros(len(g)), None, 0
    D, S, H, A, N = (g[q].to_numpy() for q in ("day", "season", "home_team", "away_team", "neutral"))
    while i < len(g):
        j = i
        while j < len(g) and D[j] == D[i]:
            j += 1
        if S[i] != season:
            season, r = S[i], defaultdict(float, {q: v * 0.5 for q, v in r.items()})
        for m in range(i, j):
            out[m] = r[H[m]] - r[A[m]]
        for m in range(i, j):
            if x[m] == x[m]:
                miss = x[m] - (0 if N[m] else hfa) - out[m]
                r[H[m]] += k * miss
                r[A[m]] -= k * miss
        i = j
    return pd.Series(out, index=g.index)


def fit(v, X, win):
    f = lambda b: n.loss(n.norm.cdf(v + X @ b), win).sum()
    return minimize(f, np.zeros(X.shape[1]), method="BFGS").x


def choose():
    g, _, _ = games()
    ok, best = g.close.notna() & (g.y != 0) & g.season.isin(TUNE), None
    for m in MEASURES:
        for k in SPEEDS:
            f = form(g, m, k)
            sd = f[ok].std()
            X, l = np.column_stack([f / sd, g.tired]), 0.0
            for s in TUNE:
                tr, te = ok & g.season.isin(TUNE) & (g.season != s), ok & (g.season == s)
                b = fit(g.v[tr].to_numpy(), X[tr], g.win[tr].to_numpy())
                l += n.loss(n.norm.cdf(g.v[te].to_numpy() + X[te] @ b), g.win[te].to_numpy()).sum()
            l /= ok.sum()
            w = fit(g.v[ok].to_numpy(), X[ok], g.win[ok].to_numpy())
            print(f"{m:11} {k} held-out loss {l:.5f} weights {w.round(4)}", flush=True)
            if best is None or l < best[0]:
                best = (l, m, k, [float(w[0] / sd), float(w[1])])
    print("closing line alone", round(n.loss(n.norm.cdf(g.v[ok]), g.win[ok]).mean(), 5))
    OUT.write_text(json.dumps({"measure": best[1], "speed": best[2], "w": best[3]}, indent=1) + "\n")
    print(OUT.read_text())


def check():
    g, quotes, _ = games()
    t = pd.read_pickle(TABLE)
    s = g.groupby("season").agg(games=("id", "size"), plays=("game", lambda v: v.isin(t.index).mean()), priced=("close", lambda v: v.notna().mean()))
    s["books"] = g.id.map(lambda i: len(quotes[i])).groupby(g.season).median()
    s["xg"] = g.game.map(t.total_xg).groupby(g.season).mean()
    print(s.round(3).to_string())
    assert (s.plays >= 0.98).all()


def final():
    check()
    p = json.loads(OUT.read_text())
    g, quotes, raw = games()
    f = form(g, p["measure"], p["speed"])
    q = pd.Series(n.norm.cdf(g.v + p["w"][0] * f + p["w"][1] * g.tired), g.index)
    ok, V = g.close.notna() & (g.y != 0) & g.season.isin(SCORE), pd.Series(n.norm.cdf(g.v), g.index)
    for name, m in [("all", ok), *((str(y), ok & (g.season == y)) for y in SCORE)]:
        d = n.loss(np.asarray(q[m]), g.win[m]) - n.loss(np.asarray(V[m]), g.win[m])
        e = 1.96 * d.std() / len(d) ** .5
        print(f"{name:5} n={m.sum()} Vegas {n.loss(np.asarray(V[m]), g.win[m]).mean():.4f} new {n.loss(np.asarray(q[m]), g.win[m]).mean():.4f} | new-Vegas {d.mean():+.5f} ({d.mean() - e:+.5f} to {d.mean() + e:+.5f})")
    def bet(name, price):
        u = []
        for i in g.index[ok]:
            hw = price(i)
            if hw:
                e = (q[i] * hw[0] - 1, (1 - q[i]) * hw[1] - 1)
                k = int(e[1] > e[0])
                if e[k] > 0.01:
                    u.append((hw[k] - 1 if (g.y[i] > 0) == (k == 0) else -1, (V[i] if k == 0 else 1 - V[i]) * hw[k] - 1, g.season[i]))
        u = np.array(u)
        if len(u) < 2:
            return print(name, len(u), "bets")
        e = 1.96 * u[:, 0].std() / len(u) ** .5
        print(f"{name}: {len(u)} bets, return {100 * u[:, 0].mean():+.1f}% ({100 * (u[:, 0].mean() - e):+.1f} to {100 * (u[:, 0].mean() + e):+.1f}), worth at the close {100 * u[:, 1].mean():+.1f}% |", {int(y): f"{100 * u[u[:, 2] == y, 0].mean():+.1f}% on {int((u[:, 2] == y).sum())}" for y in sorted(set(u[:, 2]))})
    bet("JUDGED middle closing price", lambda i: tuple(median(x) for x in zip(*quotes[g.id[i]])))
    bet("best closing price, 3+ books", lambda i: tuple(max(x) for x in zip(*quotes[g.id[i]])) if len(quotes[g.id[i]]) >= 3 else None)
    def opening(i):
        o = [(c.dec(b["o_hml"]), c.dec(b["o_aml"])) for b in raw.get(g.id[i], {"books": []})["books"] if b.get("o_hml") and b.get("o_aml")]
        o = [(h, w) for h, w in o if 1.005 <= 1 / h + 1 / w <= 1.08]
        return o[0] if o and g.season[i] >= 2026 else None
    bet("opening price, 2026 and 2027", opening)


if __name__ == "__main__":
    {"build": build, "choose": choose, "check": check, "final": final}[sys.argv[1]]()
