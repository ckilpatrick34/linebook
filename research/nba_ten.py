"""Test 29: NBA opening lines on ten clean seasons. Rules in docs/RESEARCH.md. usage: nba_ten.py check|choose|final"""
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import NormalDist

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE, OUT, N = ROOT / ".cache", Path(__file__).with_suffix(".json"), NormalDist()
YEARS = range(2011, 2023)
TUNE, SCORE, CUTS = range(2012, 2018), range(2018, 2023), (0.5, 0.75, 1.0, 1.5, 2.0)
SD, PAY = {"spread": 12.0, "total": 18.0}, 100 / 110
NAME = {"LAClippers": "LAC", "LALakers": "LAL", "OklahomaCity": "OKC", "GoldenState": "GS", "NewYork": "NY", "NewOrleans": "NO", "SanAntonio": "SA"}  # the rest go by city
CITY = {"Atlanta": "ATL", "Boston": "BOS", "Brooklyn": "BKN", "Charlotte": "CHA", "Chicago": "CHI", "Cleveland": "CLE", "Dallas": "DAL", "Denver": "DEN", "Detroit": "DET", "Houston": "HOU", "Indiana": "IND", "Memphis": "MEM",
        "Miami": "MIA", "Milwaukee": "MIL", "Minnesota": "MIN", "NewJersey": "BKN", "Orlando": "ORL", "Philadelphia": "PHI", "Phoenix": "PHX", "Portland": "POR", "Sacramento": "SAC", "Toronto": "TOR", "Utah": "UTAH", "Washington": "WSH", **NAME}
NICK = {"Hawks": "ATL", "Celtics": "BOS", "Nets": "BKN", "Bobcats": "CHA", "Hornets": "CHA", "Bulls": "CHI", "Cavaliers": "CLE", "Mavericks": "DAL", "Nuggets": "DEN", "Pistons": "DET", "Warriors": "GS", "Rockets": "HOU",
        "Pacers": "IND", "Clippers": "LAC", "Lakers": "LAL", "Grizzlies": "MEM", "Heat": "MIA", "Bucks": "MIL", "Timberwolves": "MIN", "Pelicans": "NO", "Knicks": "NY", "Thunder": "OKC", "Magic": "ORL", "76ers": "PHI", "Seventysixers": "PHI", "Suns": "PHX",
        "Trail Blazers": "POR", "Blazers": "POR", "Trailblazers": "POR", "Kings": "SAC", "Spurs": "SA", "Raptors": "TOR", "Jazz": "UTAH", "Wizards": "WSH"}
FIX = {"NJ": "BKN", "GSW": "GS", "NYK": "NY", "NOP": "NO", "SAS": "SA", "UTA": "UTAH", "WAS": "WSH"}
who = lambda s: NICK.get(s) or CITY.get(s.replace(" ", ""))
num = lambda x: x if isinstance(x, (int, float)) else np.nan


def lines():
    """The archive, one row a game. Its spreads are the home team's handicap; here positive means the home team is favored."""
    out = []
    for x in json.loads((CACHE / "sbr" / "nba.json").read_text()):
        t = int(x["date"])
        t += 10000 * (int(x["season"]) == 2019 and t < 20191015)  # the archive dates the 2020 bubble a year early
        out.append({"day": date(t // 10000, t // 100 % 100, t % 100).toordinal(), "season": int(x["season"]) + 1, "home": who(str(x["home_team"])), "away": who(str(x["away_team"])), "hs": int(x["home_final"]), "as": int(x["away_final"]),
                    "o_spread": -num(x["home_open_spread"]), "c_spread": -num(x["home_close_spread"]), "o_total": num(x["open_over_under"]), "c_total": num(x["close_over_under"]), "hml": num(x["home_close_ml"]), "aml": num(x["away_close_ml"])})
    d = pd.DataFrame(out).drop_duplicates(["day", "home", "away"])
    return d[d.season.isin([*TUNE, *SCORE])]


def boxes():
    """One row per team and game, with what the next line should know."""
    t = pd.concat([pd.read_parquet(CACHE / "nba" / f"team_box_{y}.parquet") for y in YEARS])
    t = t[t.season_type.isin([2, 3])].drop_duplicates(["game_id", "team_id"])
    ab = lambda c: t[c].replace(FIX)
    b = pd.DataFrame({"game": t.game_id, "season": t.season, "day": pd.to_datetime(t.game_date).map(lambda v: v.toordinal()), "home": t.team_home_away == "home", "team": ab("team_abbreviation"), "opp": ab("opponent_team_abbreviation"),
                      "pts": t.team_score.astype(float), "opp_pts": t.opponent_team_score.astype(float), "fgm": t.field_goals_made, "fga": t.field_goals_attempted, "tm": t.three_point_field_goals_made, "ta": t.three_point_field_goals_attempted,
                      "fm": t.free_throws_made, "fa": t.free_throws_attempted, "orb": t.offensive_rebounds, "tov": t.turnovers})
    num_ = ["fgm", "fga", "tm", "ta", "fm", "fa", "orb", "tov"]
    b[num_] = b[num_].astype(float)
    return b


def absent():
    """{(game, team): value of the regulars who did not play in it}. Value: a player's running points, boards, assists and so on per game, above a bench player's."""
    p = pd.concat([pd.read_parquet(CACHE / "nba" / f"player_box_{y}.parquet") for y in YEARS])
    p = p[p.season_type.isin([2, 3])].drop_duplicates(["game_id", "athlete_id"])
    f = lambda c: p[c].fillna(0).astype(float)
    p = pd.DataFrame({"game": p.game_id, "season": p.season, "day": pd.to_datetime(p.game_date).map(lambda v: v.toordinal()), "team": p.team_abbreviation.replace(FIX), "who": p.athlete_id, "min": f("minutes"),
                      "v": f("points") + 0.4 * f("field_goals_made") - 0.7 * f("field_goals_attempted") - 0.4 * (f("free_throws_attempted") - f("free_throws_made")) + 0.7 * f("offensive_rebounds") + 0.3 * f("defensive_rebounds")
                      + f("steals") + 0.7 * f("assists") + 0.7 * f("blocks") - 0.4 * f("fouls") - f("turnovers")}).sort_values(["day", "game"])
    val, mins, last, out = {}, {}, {}, {}
    for (day, game, team), d in p.groupby(["day", "game", "team"], sort=True):
        played = {w: (m, v) for w, m, v in zip(d.who, d["min"], d.v) if m > 0}
        season = d.season.iloc[0]
        out[game, team] = sum(max(val[w] - 4, 0) for w, (t, s, x) in last.items() if t == team and s == season and x >= day - 21 and w not in played and mins[w] >= 18)
        for w, (m, v) in played.items():
            val[w], mins[w], last[w] = val.get(w, v) + 0.12 * (v - val.get(w, v)), mins.get(w, m) + 0.12 * (m - mins.get(w, m)), (team, season, day)
    return out


FORMS = ("margin", "calm", "points", "calm_points", "pace", "efg", "tov", "orb", "ftr")


def table(everything=False):
    """Every archived game joined to its box score, with each team's form before it."""
    b, gone = boxes(), absent()
    avg = b.groupby("season")[["tm", "ta", "fm", "fa"]].sum()
    p3, pf = b.season.map(avg.tm / avg.ta), b.season.map(avg.fm / avg.fa)
    b["calm"] = b.pts + 3 * (p3 * b.ta - b.tm) + (pf * b.fa - b.fm)
    b["poss"] = b.fga - b.orb + b.tov + 0.44 * b.fa
    b["efg"], b["tr"], b["fr"] = (b.fgm + 0.5 * b.tm) / b.fga, b.tov / b.poss, b.fa / b.fga
    H, A = b[b.home].set_index("game"), b[~b.home].set_index("game")
    A = A.reindex(H.index)
    g = pd.DataFrame({"season": H.season, "day": H.day, "home": H.team, "away": A.team, "hs": H.pts, "as": A.pts, "margin": H.pts - A.pts, "calm": H.calm - A.calm, "points": H.pts + A.pts, "calm_points": H.calm + A.calm, "pace": (H.poss + A.poss) / 2,
                      "efg": 100 * (H.efg - A.efg), "tov": 100 * (A.tr - H.tr), "orb": H.orb - A.orb, "ftr": 100 * (H.fr - A.fr)}).dropna(subset=["away"]).reset_index().sort_values(["day", "game"]).reset_index(drop=True)
    past, seen, r, rows, mean, season = {}, defaultdict(list), defaultdict(float), [], {}, None
    for day, d in g.groupby("day", sort=True):
        if d.season.iloc[0] != season:
            season = d.season.iloc[0]
            r = defaultdict(float, {k: v * 0.6 for k, v in r.items()})
            seen = defaultdict(list)
        for x in d.itertuples():
            f = {}
            for m in FORMS:
                s = 1 if m in ("points", "calm_points", "pace") else -1
                for k in (0.05, 0.15):
                    f[f"{m}_{k}"] = r[m, k, x.home] + s * r[m, k, x.away]
            rest = [min(day - seen[t][-1], 5) if seen[t] else 5 for t in (x.home, x.away)]
            week = [sum(q > day - 7 for q in seen[t]) for t in (x.home, x.away)]
            miss = [past.get((t, season), 0.0) for t in (x.home, x.away)]
            f |= {"b2b": (rest[0] == 1) - (rest[1] == 1), "b2b_sum": (rest[0] == 1) + (rest[1] == 1), "rest": rest[0] - rest[1], "week": week[0] - week[1], "week_sum": sum(week), "miss": miss[0] - miss[1], "miss_sum": sum(miss), "early": min(len(seen[x.home]), 20)}
            rows.append({"game": x.game, **f})
        for x in d.itertuples():
            for m in FORMS:
                y, s = getattr(x, m), 1 if m in ("points", "calm_points", "pace") else -1
                mean[m] = mean.get(m, y) + 0.005 * (y - mean.get(m, y))  # league average, or home edge
                for k in (0.05, 0.15):
                    e = k * (y - mean[m] - r[m, k, x.home] - s * r[m, k, x.away])
                    r[m, k, x.home] += e
                    r[m, k, x.away] += s * e
            for t in (x.home, x.away):
                seen[t].append(day)
                past[t, season] = gone.get((x.game, t), 0.0)
    g = g.merge(pd.DataFrame(rows), on="game")
    q = lines()
    j = pd.concat([q.assign(day=q.day + s, off=abs(s)) for s in (0, 1, -1)]).merge(g[["game", "day", "home", "away", "hs", "as"]], on=["day", "home", "away"], suffixes=("", "_box"))
    j = j.assign(same=(j.hs == j.hs_box) & (j["as"] == j["as_box"])).sort_values(["same", "off"], ascending=[False, True]).drop_duplicates("game")
    j = j[["game", "off", "same", "o_spread", "c_spread", "o_total", "c_total", "hml", "aml"]]
    ok = lambda o, c, lo, hi: j[o].between(lo, hi) & j[c].between(lo, hi)
    j = j.assign(ok_spread=ok("o_spread", "c_spread", -30, 30), ok_total=ok("o_total", "c_total", 150, 280))
    return (j.merge(g, on="game"), q, g) if everything else (j.merge(g, on="game"), q)


def check():
    d, q = table()
    n = q.groupby("season").size()
    s = pd.DataFrame({"archived": n, "matched": d.groupby("season").size() / n, "same_score": d.groupby("season").same.mean(), "spread_ok": d.groupby("season").ok_spread.mean(), "total_ok": d.groupby("season").ok_total.mean()})
    k = d[d.ok_spread & (d.c_spread.abs() >= 3) & d.hml.notna() & d.aml.notna() & (d.hml.abs() >= 100)]
    s["favorite_agrees"] = ((k.c_spread > 0) == (k.hml < k.aml)).groupby(k.season).mean()
    for m in ("spread", "total"):
        v = d[d[f"ok_{m}"]]
        s[f"{m}_move"] = (v[f"c_{m}"] - v[f"o_{m}"]).abs().groupby(v.season).mean()
        s[f"{m}_big"] = ((v[f"c_{m}"] - v[f"o_{m}"]).abs() > 8).groupby(v.season).mean()
    print(s.round(3).to_string())
    return d, s


def sides(d, m):
    """Rows and inputs for one market. Everything here is known when the line opens."""
    v = d[d[f"ok_{m}"]].reset_index(drop=True)
    form = [f"{f}_{k}" for f in FORMS for k in (0.05, 0.15)]
    keep = [c for c in form if c.startswith(("points", "calm_points", "pace")) == (m == "total")] + (["b2b", "rest", "week", "miss"] if m == "spread" else ["b2b_sum", "week_sum", "miss_sum"]) + ["early", "o_spread", "o_total"]
    if m == "total":
        v["o_spread"] = v.o_spread.abs()
    o, c, y = v[f"o_{m}"], v[f"c_{m}"], v.margin if m == "spread" else v.points
    return v, v[keep].astype(float), o, c, y


def fit(kind, X, y, Z):
    if kind == "ridge":
        a, b = X.mean(), X.std() + 1e-9
        A = np.column_stack([((X - a) / b).to_numpy(), np.ones(len(X))])
        w = np.linalg.solve(A.T @ A + 100 * np.eye(A.shape[1]), A.T @ y.to_numpy())
        return np.column_stack([((Z - a) / b).to_numpy(), np.ones(len(Z))]) @ w
    p = {"objective": "regression", "learning_rate": 0.03, "num_leaves": 8, "min_data_in_leaf": 100, "feature_fraction": 0.5, "bagging_fraction": 0.7, "bagging_freq": 1, "lambda_l2": 10, "verbose": -1, "seed": 0, "deterministic": True, "num_threads": 3}
    return lgb.train(p, lgb.Dataset(X, y), 200).predict(Z)


def bets(move, at, close, y, cut, m):
    """(return, worth at the closing line, points gained) per bet at the number `at`."""
    k = np.abs(move) >= cut
    side = np.sign(move[k])
    gain, win = side * (close - at)[k], side * (y - at)[k]
    worth = np.array([N.cdf(g / SD[m]) for g in gain]) * (1 + PAY) - 1
    return np.where(win > 0, PAY, np.where(win < 0, -1.0, 0.0)), worth, gain


def choose():
    d, _ = table()
    out = {}
    for m in ("spread", "total"):
        v, X, o, c, y = sides(d[d.season.isin(TUNE)], m)
        best = None
        for kind in ("ridge", "trees"):
            p = np.zeros(len(v))
            for s in TUNE:
                te = (v.season == s).to_numpy()
                p[te] = fit(kind, X[~te], (c - o)[~te], X[te])
            print(m, kind, "predicted against real move: correlation", round(np.corrcoef(p, c - o)[0, 1], 3))
            for cut in CUTS:
                r, w, g = bets(p, o.to_numpy(), c.to_numpy(), y.to_numpy(), cut, m)
                if len(r):
                    print(f"  {kind} T={cut}: {len(r)} bets, worth {100 * w.mean():+.2f}%, points gained {g.mean():+.2f}, return {100 * r.mean():+.1f}%")
                if len(r) >= 100 * len(TUNE) and (best is None or w.mean() > best[0]):
                    best = (w.mean(), kind, cut)
        out[m] = {"kind": best[1], "cut": best[2], "tuning_worth": round(float(best[0]), 4)} if best else None
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(OUT.read_text())


def final():
    d, s = check()
    s = s.astype(float)
    assert (s.matched >= 0.98).all() and (s.same_score >= 0.98).all() and (s[["spread_ok", "total_ok"]] >= 0.88).all().all()
    for m, p in json.loads(OUT.read_text()).items():
        if not p:
            continue
        v, X, o, c, y = sides(d, m)
        tr, te = v.season.isin(TUNE), v.season.isin(SCORE)
        sp = lambda x: f"{100 * x.mean():+.2f}% ({100 * (x.mean() - 2.24 * x.std() / len(x) ** .5):+.2f} to {100 * (x.mean() + 2.24 * x.std() / len(x) ** .5):+.2f})"
        for name, at, target in (("OPENING", o, c - o), ("closing, not judged", c, y - c)):
            Z = X if name == "OPENING" else X.assign(moved=c - o)
            q = fit(p["kind"], Z[tr], target[tr], Z[te])
            r, w, g = bets(q, at[te].to_numpy(), c[te].to_numpy(), y[te].to_numpy(), p["cut"], m)
            yr = v.season[te].to_numpy()[np.abs(q) >= p["cut"]]
            if len(r) > 1:
                print(f"{m} {name}: {p['kind']} T={p['cut']} {len(r)} bets, return {sp(r)}, worth {sp(w)}, points gained {g.mean():+.2f} |", {int(a): f"{100 * r[yr == a].mean():+.1f}% worth {100 * w[yr == a].mean():+.1f}% on {(yr == a).sum()}" for a in sorted(set(yr))})


if __name__ == "__main__":
    {"check": check, "choose": choose, "final": final}[sys.argv[1]]()
