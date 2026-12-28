"""Test 32: NFL opening spreads. Rules in docs/RESEARCH.md. usage: nfl_open.py check|choose|final"""
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from nba_ten import PAY, fit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kilbook import data  # noqa: E402

OUT, N, SD = Path(__file__).with_suffix(".json"), NormalDist(), 13.2
TUNE, SCORE, CUTS, SPEED = range(2012, 2017), range(2017, 2022), (0.5, 0.75, 1.0, 1.5), (0.08, 0.2)
TEAM = {"Bears": "CHI", "Bengals": "CIN", "Bills": "BUF", "Broncos": "DEN", "Browns": "CLE", "Buccaneers": "TB", "Tampa": "TB", "Cardinals": "ARI", "Chargers": "LAC", "SanDiego": "LAC", "Chiefs": "KC", "KCChiefs": "KC", "Kansas": "KC", "Colts": "IND", "Commanders": "WAS",
        "Cowboys": "DAL", "Dolphins": "MIA", "Eagles": "PHI", "Falcons": "ATL", "Fortyniners": "SF", "Giants": "NYG", "Jaguars": "JAX", "Jets": "NYJ", "Lions": "DET", "Oakland": "LV", "Raiders": "LV", "Packers": "GB", "Panthers": "CAR", "Patriots": "NE",
        "Rams": "LA", "St.Louis": "LA", "LosAngeles": "LA", "Ravens": "BAL", "Saints": "NO", "Seahawks": "SEA", "Steelers": "PIT", "Texans": "HOU", "Titans": "TEN", "Vikings": "MIN"}
FORM = ("margin", "air", "ground", "picks", "market")


def table():
    g = data.load_games()
    g = g[g.season.between(2008, 2021) & g.result.notna()].copy()
    s = pd.concat([pd.read_csv(data.CACHE / f"st_{y}.csv", usecols=["season", "week", "team", "passing_epa", "rushing_epa", "passing_interceptions"]) for y in range(2008, 2022)])
    s["team"] = s.team.replace(data.MOVED)
    for side in ("home", "away"):
        g = g.merge(s.rename(columns={"team": f"{side}_team", "passing_epa": f"{side}_air", "rushing_epa": f"{side}_ground", "passing_interceptions": f"{side}_picks"}), on=["season", "week", f"{side}_team"], how="left")
    g["margin"], g["market"] = g.result.clip(-24, 24), g.spread_line
    for m in ("air", "ground", "picks"):
        g[m] = (g[f"home_{m}"] - g[f"away_{m}"]).fillna(0)
    g["day"] = g.gameday.map(lambda v: date.fromisoformat(v).toordinal())
    g = g.sort_values(["day", "game_id"]).reset_index(drop=True)
    r, mean, season, todo, rows = defaultdict(float), {m: 0.0 for m in FORM} | {"margin": 2.3, "market": 2.4}, None, [], []

    def learn(x):
        for m in FORM:
            y = getattr(x, m)
            for k in SPEED:
                e = k * (y - (0 if x.neutral else mean[m]) - r[m, k, x.home_team] + r[m, k, x.away_team])
                r[m, k, x.home_team] += e
                r[m, k, x.away_team] -= e
            mean[m] += 0.004 * (y - mean[m]) * (not x.neutral)

    for day, d in g.groupby("day", sort=True):
        while todo and todo[0].day <= day - 7:
            learn(todo.pop(0))
        if d.season.iloc[0] != season:
            season = d.season.iloc[0]
            for x in todo:
                learn(x)
            todo, r = [], defaultdict(float, {k: v * 0.65 for k, v in r.items()})
        for x in d.itertuples():
            rows.append({"game_id": x.game_id, **{f"{m}_{k}": r[m, k, x.home_team] - r[m, k, x.away_team] for m in FORM for k in SPEED}})
            todo.append(x)
    g = g.merge(pd.DataFrame(rows), on="game_id")
    q = []
    for x in json.loads((ROOT / ".cache" / "sbr" / "nfl.json").read_text()):
        t = int(x["date"])
        o, tot = x["home_open_spread"], x["open_over_under"]
        q.append({"season": x["season"], "day": date(t // 10000, t // 100 % 100, t % 100).toordinal(), "home_team": TEAM.get(str(x["home_team"])), "away_team": TEAM.get(str(x["away_team"])), "hs": int(x["home_final"]), "vs": int(x["away_final"]),
                  "o": -o if isinstance(o, (int, float)) and abs(o) <= 25 else np.nan, "ot": tot if isinstance(tot, (int, float)) and 30 < tot < 65 else np.nan})
    q = pd.DataFrame(q)
    j = pd.concat([q.assign(day=q.day + k, off=abs(k)) for k in (0, 1, -1)]).merge(g.drop(columns=["season"]), on=["day", "home_team", "away_team"])
    turned = pd.concat([q.assign(day=q.day + k, off=3, o=-q.o, home_team=q.away_team, away_team=q.home_team, hs=q.vs, vs=q.hs) for k in (0, 1, -1)]).merge(g[g.neutral == 1].drop(columns=["season"]), on=["day", "home_team", "away_team"])
    j = pd.concat([j, turned]).sort_values("off").drop_duplicates("game_id").sort_values(["day", "game_id"]).reset_index(drop=True)
    return j.assign(same=(j.hs == j.home_score) & (j.vs == j.away_score)), q


def check():
    j, q = table()
    n = q.groupby("season").size()
    s = pd.DataFrame({"archived": n, "matched": j.groupby("season").size() / n, "same_score": j.groupby("season").same.mean(), "opening": j.o.notna().groupby(j.season).mean(), "closing": j.spread_line.notna().groupby(j.season).mean(), "move": (j.spread_line - j.o).abs().groupby(j.season).mean(), "over_7": ((j.spread_line - j.o).abs() > 7).groupby(j.season).mean()})
    print(s.round(3).to_string())
    return j, s


def ready(j):
    v = j[j.same & j.o.notna() & j.spread_line.notna()].reset_index(drop=True)
    X = v[[f"{m}_{k}" for m in FORM for k in SPEED] + ["rest", "div_game", "neutral", "dome", "week", "o", "ot"]].astype(float)
    return v, X.assign(ot=X.ot.fillna(X.ot.median())), v.o, v.spread_line


def bets(v, move, cut):
    k = np.abs(move) >= cut
    side = np.sign(move[k])
    win, gain = side * (v.result - v.o)[k].to_numpy(), side * (v.spread_line - v.o)[k].to_numpy()
    return np.where(win > 0, PAY, np.where(win < 0, -1.0, 0.0)), np.array([N.cdf(x / SD) for x in gain]) * (1 + PAY) - 1, gain, k


def choose():
    j, _ = table()
    v, X, o, c = ready(j[j.season.isin(TUNE)])
    best = None
    for kind in ("ridge", "trees"):
        p = np.zeros(len(v))
        for s in TUNE:
            te = (v.season == s).to_numpy()
            p[te] = fit(kind, X[~te], (c - o)[~te], X[te])
        print(kind, "predicted against real move: correlation", round(np.corrcoef(p, c - o)[0, 1], 3))
        for cut in CUTS:
            r, w, gain, _ = bets(v, p, cut)
            if len(r):
                print(f"  T={cut}: {len(r)} bets, worth {100 * w.mean():+.2f}%, points gained {gain.mean():+.2f}, return {100 * r.mean():+.1f}%")
            if len(r) >= 30 * len(TUNE) and (best is None or w.mean() > best[0]):
                best = (float(w.mean()), kind, cut)
    OUT.write_text(json.dumps(best and {"kind": best[1], "cut": best[2], "tuning_worth": round(best[0], 4)}, indent=1) + "\n")
    print(OUT.read_text())


def final():
    j, s = check()
    p, t = json.loads(OUT.read_text()), s.loc[2012:].astype(float)
    assert p and p["tuning_worth"] > 0 and (t.matched >= 0.98).all() and (t.same_score >= 0.98).all()
    v, X, o, c = ready(j)
    tr, te = v.season.isin(TUNE), v.season.isin(SCORE)
    w0 = v[te].reset_index(drop=True)
    r, w, gain, k = bets(w0, fit(p["kind"], X[tr], (c - o)[tr], X[te]), p["cut"])
    sp = lambda x: f"{100 * x.mean():+.2f}% ({100 * (x.mean() - 1.96 * x.std() / len(x) ** .5):+.2f} to {100 * (x.mean() + 1.96 * x.std() / len(x) ** .5):+.2f})"
    y = w0.season.to_numpy()[k]
    print(f"{len(r)} bets, return {sp(r)}, worth {sp(w)}, points gained {gain.mean():+.2f} |", {int(a): f"{100 * r[y == a].mean():+.1f}% worth {100 * w[y == a].mean():+.1f}% on {(y == a).sum()}" for a in sorted(set(y))})


if __name__ == "__main__":
    {"check": check, "choose": choose, "final": final}[sys.argv[1]]()
