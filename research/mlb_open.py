"""Test 31: baseball opening moneylines from box scores. Rules in docs/RESEARCH.md. usage: mlb_open.py check|choose|final|modern
Box scores: obtained free of charge from and copyrighted by Retrosheet, www.retrosheet.org."""
import io
import json
import sys
import zipfile
from collections import defaultdict, deque
from datetime import date
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from nba_ten import fit

ROOT = Path(__file__).resolve().parent.parent
CACHE, OUT, N = ROOT / ".cache", Path(__file__).with_suffix(".json"), NormalDist()
TUNE, SCORE, CUTS = range(2012, 2017), range(2017, 2022), (0.0, 0.01, 0.02, 0.03)
TEAM = {"Angels": "ANA", "Astros": "HOU", "Athletics": "OAK", "Blue Jays": "TOR", "Braves": "ATL", "Brewers": "MIL", "CUB": "CHN", "Cubs": "CHN", "Cardinals": "SLN", "Diamondbacks": "ARI", "Dodgers": "LAN", "LOS": "LAN", "Indians": "CLE", "Guardians": "CLE",
        "KAN": "KCA", "Royals": "KCA", "Mariners": "SEA", "Marlins": "MIA", "Mets": "NYN", "Nationals": "WAS", "Orioles": "BAL", "Phillies": "PHI", "Pirates": "PIT", "Rangers": "TEX", "Red Sox": "BOS", "Reds": "CIN", "Rockies": "COL", "SDG": "SDN", "Padres": "SDN",
        "SFO": "SFN", "SFG": "SFN", "Giants": "SFN", "TAM": "TBA", "Rays": "TBA", "Tigers": "DET", "Twins": "MIN", "White Sox": "CHA", "Yankees": "NYA"}
SAME = {"FLO": "MIA", "ATH": "OAK"}
dec = lambda o: 1 + (o / 100 if o > 0 else 100 / -o)
ordinal = lambda t: date(t // 10000, t // 100 % 100, t % 100).toordinal()


def pair(h, a, top=1.07):
    if all(isinstance(v, (int, float)) and abs(v) >= 100 for v in (h, a)) and 1.0 < 1 / dec(h) + 1 / dec(a) <= top:
        return dec(h), dec(a)


z = lambda p: N.inv_cdf((1 / p[0]) / (1 / p[0] + 1 / p[1]))


def lines():
    """The archive with its one-team shift undone: a game is this row's "away" team at home to the last row's "home" team."""
    r, out = json.loads((CACHE / "sbr" / "mlb.json").read_text()), []
    for v, h in zip(r, r[1:]):
        if v["season"] == h["season"]:
            out.append({"season": h["season"], "day": ordinal(int(h["date"])), "home": TEAM.get(str(h["away_team"])), "away": TEAM.get(str(v["home_team"])), "hs": h["away_final"], "aw": v["home_final"],
                        "open": pair(h["away_open_ml"], v["home_open_ml"]), "close": pair(h["away_close_ml"], v["home_close_ml"])})
    return pd.DataFrame(out)


def retro(years):
    """(games with both teams' batting, pitching lines) for every counted game."""
    T, P = [], []
    for y in years:
        f = zipfile.ZipFile(CACHE / "retro" / f"{y}.zip")
        read = lambda n: pd.read_csv(io.BytesIO(f.read(f"{y}{n}.csv")), low_memory=False)
        t, p = read("teamstats"), read("pitching")
        for d in (t, p):
            d["season"] = y
        T.append(t[(t.stattype == "value") & ~t.gametype.isin(["allstar", "exhibition"])])
        P.append(p[(p.stattype == "value") & ~p.gametype.isin(["allstar", "exhibition"])])
    T, P = pd.concat(T), pd.concat(P)
    for d in (T, P):
        d["team"], d["day"] = d.team.replace(SAME), d.date.map(lambda v: ordinal(int(v)))
    return T, P


FORM = ("runs", "earned", "hit")


def features(years):
    """One row per game with what was known the day before. real_* columns know who really started and are only for the unjudged version."""
    T, P = retro(years)
    f = lambda c: T[c].fillna(0).astype(float)
    T["lw"] = 0.47 * (f("b_h") - f("b_d") - f("b_t") - f("b_hr")) + 0.78 * f("b_d") + 1.09 * f("b_t") + 1.40 * f("b_hr") + 0.33 * (f("b_w") + f("b_hbp"))
    T["lw"] = T.lw - 0.25 * (f("b_ab") - f("b_h"))
    H, A = T[T.vishome == "h"].set_index("gid"), T[T.vishome == "v"].set_index("gid")
    g = pd.DataFrame({"season": H.season, "day": H.day, "number": H.number, "home": H.team, "away": A.team.reindex(H.index), "hs": H.b_r.astype(float), "aw": A.b_r.reindex(H.index).astype(float), "hl": H.lw, "al": A.lw.reindex(H.index)}).dropna().reset_index()
    g = g.sort_values(["day", "number", "gid"]).reset_index(drop=True)
    P = P.assign(**{c: P[c].fillna(0).astype(float) for c in ("p_bfp", "p_k", "p_w", "p_hr", "p_hbp")})
    staff = defaultdict(list)
    for x in P.sort_values(["gid", "p_seq"]).itertuples():
        staff[x.gid, x.team].append((x.id, float(x.p_bfp), x.p_k, x.p_w + x.p_hbp, x.p_hr, x.p_seq == 1))
    base, arm, pen, tired, starts, last = np.array([.20, .085, .028]), {}, {}, defaultdict(deque), defaultdict(lambda: deque(maxlen=7)), {}
    r, mean, season, rows = defaultdict(float), {"runs": 0.15, "earned": 0.15, "hit": 0.0}, None, []

    def skill(s, shrink):
        n = s[0] if s is not None else 0.0
        v = ((s[1:] if s is not None else 0.0) + shrink * base) / (n + shrink)
        return [*(100 * v), 100 * (13 * v[2] + 3 * v[1] - 2 * v[0])]

    for day, d in g.groupby("day", sort=True):
        if d.season.iloc[0] != season:
            season = d.season.iloc[0]
            r = defaultdict(float, {k: v * 0.5 for k, v in r.items()})
            starts.clear()
        for x in d.itertuples():
            s = {}
            for side, t in (("h", x.home), ("a", x.away)):
                turn = {}
                for who, when in starts[t]:
                    turn[who] = when
                due = max(((day - when, who) for who, when in turn.items() if day - when >= 5), default=(None, None))
                real = next((q[0] for q in staff[x.gid, t] if q[5]), None)
                while tired[t] and tired[t][0][0] < day - 3:
                    tired[t].popleft()
                s[side] = [*skill(arm.get(due[1]), 250), min(due[0] or 5, 10), *skill(pen.get(t), 300), sum(q for _, q in tired[t]), min(day - last.get(t, day - 4), 4), *(r[m, k, t] for m in FORM for k in (0.02, 0.07)), *skill(arm.get(real), 250)]
            rows.append([x.gid, *np.subtract(s["h"], s["a"]), float(len(starts[x.home]) >= 5)])
        for x in d.itertuples():
            for m, y in (("runs", np.clip(x.hs - x.aw, -8, 8)), ("earned", np.clip(x.hl - x.al, -8, 8)), ("hit", None)):
                for k in (0.02, 0.07):
                    if m == "hit":  # batting alone, against whoever pitched
                        for t, v in ((x.home, x.hl), (x.away, x.al)):
                            r[m, k, t] += k * (v - r[m, k, t])
                    else:
                        e = k * (y - mean[m] - r[m, k, x.home] + r[m, k, x.away])
                        r[m, k, x.home] += e
                        r[m, k, x.away] -= e
                if m != "hit":
                    mean[m] += 0.002 * (y - mean[m])
            for t in (x.home, x.away):
                relief = np.zeros(4)
                for who, bf, so, bb, hr, first in staff[x.gid, t]:
                    v = np.array([bf, so, bb, hr])
                    arm[who] = arm.get(who, np.zeros(4)) * 0.98 + v
                    if first:
                        starts[t].append((who, day))
                    else:
                        relief += v
                    base += 0.00002 * (v[1:] - bf * base)
                pen[t] = pen.get(t, np.zeros(4)) * 0.97 + relief
                tired[t].append((day, relief[0]))
                last[t] = day
    cols = ["sp_k", "sp_bb", "sp_hr", "sp_all", "sp_rest", "rp_k", "rp_bb", "rp_hr", "rp_all", "rp_used", "off_days", *(f"{m}_{k}" for m in FORM for k in (0.02, 0.07)), "real_k", "real_bb", "real_hr", "real_all"]
    return g.merge(pd.DataFrame(rows, columns=["gid", *cols, "settled"]), on="gid"), cols


def table(years=range(2010, 2022)):
    g, cols = features(years)
    q = lines()
    return join(q, g, cols), cols


def join(q, g, cols):
    """Match by day and teams; doubleheaders by the score; games whose listed home team batted first (2020) turned round."""
    turned = g.assign(home=g.away, away=g.home, hs=g.aw, aw=g.hs, **{c: -g[c] for c in cols})
    both = defaultdict(list)
    for k, d in enumerate((g, turned)):
        for x in d.reset_index(drop=True)[["day", "home", "away", "hs", "aw"]].itertuples():
            both[x.day, x.home, x.away].append((k, x.Index, x.hs, x.aw))
    pick, used = [], set()
    for x in q[["day", "home", "away", "hs", "aw"]].itertuples(index=False):
        c = [(not (float(x.hs) == v[2] and float(x.aw) == v[3]), v[0], v[1]) for v in both[x.day, x.home, x.away] if v[1] not in used]
        best = min(c, default=None)
        pick.append(best)
        if best:
            used.add(best[2])
    all_ = [d.reset_index(drop=True) for d in (g, turned)]
    rows = pd.DataFrame([dict.fromkeys(["gid", *cols, "settled"]) if b is None else all_[b[1]].loc[b[2], ["gid", *cols, "settled"]].to_dict() for b in pick], index=q.index)
    return pd.concat([q, rows], axis=1).assign(same=[np.nan if b is None else float(not b[0]) for b in pick])


def check():
    j, cols = table()
    s = pd.DataFrame({"rows": j.groupby("season").size(), "open_ok": j.open.notna().groupby(j.season).mean(), "close_ok": j.close.notna().groupby(j.season).mean(), "matched": j.gid.notna().groupby(j.season).mean(), "same_score": j.same.astype(float).groupby(j.season).mean()})
    k = j[j.open.notna() & j.close.notna()]
    s["move"] = (k.close.map(z) - k.open.map(z)).abs().groupby(k.season).mean()
    print(s.round(3).to_string())
    return j, cols, s


KNOWN = lambda cols: [c for c in cols if not c.startswith("real_")]


def ready(j, cols, real=False):
    """Games to use, their inputs, opening and closing chances in probit units."""
    v = j[j.gid.notna() & (j.same == 1) & j.open.notna() & j.close.notna()].reset_index(drop=True)
    use = [c for c in cols if not c.startswith("sp_")] if real else KNOWN(cols)
    o, c = v.open.map(z), v.close.map(z)
    return v, v[[*use, "settled"]].astype(float).assign(o=o), o, c


def bets(v, o, c, move, cut):
    """(return, worth at the closing chance) for sides worth over cut at the opening price if the model's closing chance is right."""
    out, at = [], []
    for i, (p, q, f) in enumerate(zip(v.open, o + move, c)):
        e = (N.cdf(q) * p[0] - 1, N.cdf(-q) * p[1] - 1)
        k = int(e[1] > e[0])
        if e[k] > cut:
            won = (v.hs[i] > v.aw[i]) == (k == 0)
            out.append((p[k] - 1 if won else -1.0, N.cdf(f if k == 0 else -f) * p[k] - 1))
            at.append(i)
    return np.array(out).reshape(-1, 2), np.array(at, int)


def choose():
    j, cols = table()
    v, X, o, c = ready(j[j.season.isin(TUNE)], cols)
    best = None
    for kind in ("ridge", "trees"):
        p = np.zeros(len(v))
        for s in TUNE:
            te = (v.season == s).to_numpy()
            p[te] = fit(kind, X[~te], (c - o)[~te], X[te])
        print(kind, "predicted against real move: correlation", round(np.corrcoef(p, c - o)[0, 1], 3))
        for cut in CUTS:
            u, _ = bets(v, o, c, p, cut)
            if len(u):
                print(f"  T={cut:.0%}: {len(u)} bets, worth {100 * u[:, 1].mean():+.2f}%, return {100 * u[:, 0].mean():+.1f}%")
            if len(u) >= 100 * len(TUNE) and (best is None or u[:, 1].mean() > best[0]):
                best = (float(u[:, 1].mean()), kind, cut)
    OUT.write_text(json.dumps(best and {"kind": best[1], "cut": best[2], "tuning_worth": round(best[0], 4)}, indent=1) + "\n")
    print(OUT.read_text())


def show(name, v, u, at):
    sp = lambda x: f"{100 * x.mean():+.2f}% ({100 * (x.mean() - 1.96 * x.std() / len(x) ** .5):+.2f} to {100 * (x.mean() + 1.96 * x.std() / len(x) ** .5):+.2f})"
    y = v.season.to_numpy()[at]
    print(f"{name}: {len(u)} bets, return {sp(u[:, 0])}, worth {sp(u[:, 1])} |", {int(a): f"{100 * u[y == a, 0].mean():+.1f}% worth {100 * u[y == a, 1].mean():+.1f}% on {(y == a).sum()}" for a in sorted(set(y))})


def final():
    j, cols, s = check()
    t = s.loc[2012:].astype(float)
    assert (t[["open_ok", "close_ok", "matched"]] >= 0.97).all().all() and (t.same_score >= 0.99).all()
    p = json.loads(OUT.read_text())
    for name, real in (("JUDGED, expected starter", False), ("not judged, real starter", True)):
        v, X, o, c = ready(j[j.season >= 2012], cols, real)
        tr, te = v.season.isin(TUNE), v.season.isin(SCORE)
        w = v[te].reset_index(drop=True)
        u, at = bets(w, o[te].to_numpy(), c[te].to_numpy(), fit(p["kind"], X[tr], (c - o)[tr], X[te]), p["cut"])
        if len(u):
            show(name, w, u, at)


if __name__ == "__main__":
    {"check": check, "choose": choose, "final": final}[sys.argv[1]]()
