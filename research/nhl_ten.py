"""Test 25: test 24's frozen bet on the seasons ending 2012-2019. Rules in docs/RESEARCH.md. usage: nhl_ten.py check|final"""
import json
import sys
from collections import defaultdict
from datetime import date

import numpy as np
import pandas as pd

import nhl_goalies as n
import nhl_shots as s

P = json.loads(s.OUT.read_text())
SBR = n.ROOT / ".cache" / "sbr" / "nhl.json"
TEAM = {"Arizonas": "ARI", "Coyotes": "ARI", "Phoenix": "ARI", "Avalanche": "COL", "Blackhawks": "CHI", "Blue Jackets": "CBJ", "Bruins": "BOS", "Canadiens": "MTL", "Canucks": "VAN", "Capitals": "WSH", "Devils": "NJD",
        "Ducks": "ANA", "Flames": "CGY", "Flyers": "PHI", "Golden Knights": "VGK", "Hurricanes": "CAR", "Islanders": "NYI", "NY Islanders": "NYI", "Jets": "WPG", "WinnipegJets": "WPG", "Kings": "LAK",
        "Lightning": "TBL", "Tampa": "TBL", "Tampa Bay": "TBL", "Maple Leafs": "TOR", "Oilers": "EDM", "Panthers": "FLA", "Penguins": "PIT", "Predators": "NSH", "Rangers": "NYR", "Red Wings": "DET",
        "Sabres": "BUF", "Senators": "OTT", "Sharks": "SJS", "St.Louis": "STL", "Stars": "DAL", "Wild": "MIN", "Kraken": "SEA", "SeattleKraken": "SEA"}
MOVED = {"ATL": "WPG", "PHX": "ARI"}  # one club, two names
dec = lambda o: 1 + (o / 100 if o > 0 else 100 / -o)


def pair(h, a):
    if h and a and min(abs(h), abs(a)) >= 100 and 1.005 <= 1 / dec(h) + 1 / dec(a) <= 1.08:
        return dec(h), dec(a)


def load():
    out, sched = [], []
    for y in range(2011, 2020):  # expected goals per game, home minus away, exactly as in test 24
        d = pd.read_parquet(n.CACHE / f"pbp_{y}.parquet", columns=["game_id", "game_date", "event_type", "period_type", "event_team_type", "empty_net", "xg"])
        day = d.groupby("game_id").game_date.first()
        d = d[(d.period_type != "SHOOTOUT") & d.event_type.isin(["SHOT", "GOAL", "MISSED_SHOT"]) & d.event_team_type.isin(["home", "away"])]
        x = np.where(d.event_team_type == "home", 1.0, -1.0) * d.xg.fillna(0).astype(float) * ~d.empty_net.fillna(False).astype(bool)
        out.append(pd.DataFrame({"xg": x.groupby(d.game_id).sum()}))
        q = pd.read_parquet(n.CACHE / f"sched_{y}.parquet", columns=["game_id", "home_team_abbr", "away_team_abbr", "home_score", "away_score"]).drop_duplicates("game_id")
        sched.append(q.assign(day=q.game_id.map(day), season=y))
    xg, sched = pd.concat(out).xg, pd.concat(sched).dropna(subset=["day"])
    num = lambda v: pd.to_datetime(v).toordinal()
    where = defaultdict(list)
    for r in sched.itertuples():
        where[MOVED.get(r.home_team_abbr, r.home_team_abbr), MOVED.get(r.away_team_abbr, r.away_team_abbr)].append((num(r.day), r))
    rows, seen = [], set()
    for r in sched[sched.season == 2011].itertuples():
        rows.append((num(r.day), 2011, MOVED.get(r.home_team_abbr, r.home_team_abbr), MOVED.get(r.away_team_abbr, r.away_team_abbr), r.game_id, np.nan, None, None, None))
    for x in json.loads(SBR.read_text()):
        season = int(x["season"]) + 1
        h, a = TEAM.get(x["home_team"]), TEAM.get(x["away_team"])
        if not 2012 <= season <= 2019 or (x["date"], h, a) in seen:
            continue
        seen.add((x["date"], h, a))
        t = int(x["date"])
        day = date(t // 10000, t // 100 % 100, t % 100).toordinal()
        c = [(abs(d - day), r) for d, r in where.get((h, a), []) if abs(d - day) <= 1]
        r = min(c, key=lambda z: z[0])[1] if c else None
        y = int(x["home_final"]) - int(x["away_final"])
        rows.append((day, season, h, a, r.game_id if r else None, y, pair(x["home_open_ml"], x["away_open_ml"]), pair(x["home_close_ml"], x["away_close_ml"]), None if r is None else (r.home_score - r.away_score > 0) == (y > 0)))
    g = pd.DataFrame(rows, columns="day season home away game y open close agree".split()).sort_values(["day", "home"], kind="stable").reset_index(drop=True)
    return g, xg


def signal(g, xg):
    """Shot form (home less away) and rest, exactly as test 24 makes them."""
    old = pd.read_pickle(s.TABLE)["xg"]
    hfa = float(old[[i for i in old.index if 2018020000 < i < 2018040000]].mean())  # the home edge test 24 used
    x, r, last, f, t, i, season = g.game.map(xg).to_numpy(), defaultdict(float), {}, np.zeros(len(g)), np.zeros(len(g)), 0, None
    D, S, H, A = (g[c].to_numpy() for c in ("day", "season", "home", "away"))
    while i < len(g):
        j = i
        while j < len(g) and D[j] == D[i]:
            j += 1
        if S[i] != season:
            season, r = S[i], defaultdict(float, {q: v * 0.5 for q, v in r.items()})
        for m in range(i, j):
            f[m] = r[H[m]] - r[A[m]]
            t[m] = float(D[m] - last.get(H[m], -9) == 1) - float(D[m] - last.get(A[m], -9) == 1)
        for m in range(i, j):
            if x[m] == x[m]:
                miss = x[m] - hfa - f[m]
                r[H[m]] += P["speed"] * miss
                r[A[m]] -= P["speed"] * miss
            last[H[m]] = last[A[m]] = D[m]
        i = j
    return P["w"][0] * f + P["w"][1] * t


def check():
    g, xg = load()
    q = g.assign(plays=g.game.isin(xg.index), o=g.open.notna(), c=g.close.notna()).groupby("season").agg(games=("day", "size"), plays=("plays", "mean"), opening=("o", "mean"), closing=("c", "mean"), scores_agree=("agree", "mean"))
    q["box_used_twice"] = g.game.dropna().groupby(g.season).apply(lambda v: v.duplicated().sum())
    q["shift_sd"] = pd.Series(signal(g, xg), g.index).groupby(g.season).std()
    print(q.astype(float).round(3).to_string())
    q = q.loc[2012:].astype(float)
    assert (q[["plays", "opening", "closing"]] >= 0.98).all().all() and (q.scores_agree >= 0.98).all()
    return g, xg


def final():
    g, xg = check()
    move = signal(g, xg)
    fair = lambda p: np.nan if not p else n.norm.ppf((1 / p[0]) / (1 / p[0] + 1 / p[1]))
    vc, vo = g.close.map(fair), g.open.map(fair)
    win, ok = (g.y > 0) * 1.0, (g.season >= 2012) & vc.notna() & vo.notna() & (g.y != 0) & g.game.notna()
    span = lambda d: f"{d.mean():+.5f} ({d.mean() - 1.96 * d.std() / len(d) ** .5:+.5f} to {d.mean() + 1.96 * d.std() / len(d) ** .5:+.5f})"
    for name, v in (("1. closing chance", vc), ("   opening chance", vo)):
        d = n.loss(n.norm.cdf(v[ok] + move[ok]), win[ok]) - n.loss(n.norm.cdf(v[ok]), win[ok])
        print(f"{name}: n={ok.sum()} log loss {n.loss(n.norm.cdf(v[ok]), win[ok]).mean():.4f} -> {n.loss(n.norm.cdf(v[ok] + move[ok]), win[ok]).mean():.4f} | {span(d)} |", {int(y): round(float(d[g.season[ok] == y].mean()), 4) for y in range(2012, 2020)})
    for name, v, price in (("2. CLOSING PRICE", vc, g.close), ("3. OPENING PRICE", vo, g.open)):
        q, u = n.norm.cdf(v + move), []
        for i in g.index[ok]:
            e = (q[i] * price[i][0] - 1, (1 - q[i]) * price[i][1] - 1)
            k = int(e[1] > e[0])
            if e[k] > 0.01:
                f = n.norm.cdf(vc[i]) if k == 0 else 1 - n.norm.cdf(vc[i])
                u.append((price[i][k] - 1 if (g.y[i] > 0) == (k == 0) else -1, f * price[i][k] - 1, g.season[i]))
        u = np.array(u)
        r = lambda c: f"{100 * u[:, c].mean():+.1f}% ({100 * (u[:, c].mean() - 1.96 * u[:, c].std() / len(u) ** .5):+.1f} to {100 * (u[:, c].mean() + 1.96 * u[:, c].std() / len(u) ** .5):+.1f})"
        print(f"{name}: {len(u)} bets, return {r(0)}, worth at the close {r(1)} |", {int(y): f"{100 * u[u[:, 2] == y, 0].mean():+.1f}% on {int((u[:, 2] == y).sum())}" for y in range(2012, 2020)})


if __name__ == "__main__":
    {"check": check, "final": final}[sys.argv[1]]()
