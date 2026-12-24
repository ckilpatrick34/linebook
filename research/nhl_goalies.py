"""Test 21: goalies and shots in the NHL line. Rules in docs/RESEARCH.md. usage: nhl_goalies.py choose|final"""
import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kilbook import daily, ratings  # noqa: E402

OUT, CACHE, SD = Path(__file__).with_suffix(".json"), ROOT / ".cache" / "nhl", 2.5


def load(last):
    """ESPN's games and odds, joined to the league's own box scores by teams and date."""
    rows = []
    for x in map(json.loads, open(ROOT / ".cache" / "espn_nhl.jsonl")):
        if x["stype"] in (2, 3) and x["home_score"] is not None and x["season"] <= last:
            rows.append((x["id"], x["date"], x["season"], x["neutral"], x["home_id"], x["away_id"], x["home_name"], x["away_name"], x["home_sp"], x["away_sp"], x["home_score"] - x["away_score"], daily.consensus(x["books"], "nhl", "margin") if x["books"] else np.nan))
    g = pd.DataFrame(rows, columns="id date season neutral home_team away_team hn an home_listed away_listed y close".split()).drop_duplicates("id").astype({"close": float})
    t = pd.to_datetime(g.date, utc=True, format="ISO8601").dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    g["day"], g["dome"], g["home_qb"], g["away_qb"] = (t - pd.Timestamp("2018-01-01")).dt.days, 0, None, None
    g["week"] = g.day // 7
    g = g.sort_values(["day", "id"]).reset_index(drop=True)
    years = [y for y in range(2019, last + 1)]
    s = pd.concat([pd.read_parquet(CACHE / f"sched_{y}.parquet", columns=["game_id", "home_team_name", "home_team_abbr", "away_team_abbr"]) for y in years]).drop_duplicates("game_id").set_index("game_id")
    b = pd.concat([pd.read_parquet(CACHE / f"goalie_{y}.parquet") for y in years]).drop_duplicates(["game_id", "player_id"])
    b["day"] = (pd.to_datetime(b.game_date) - pd.Timestamp("2018-01-01")).dt.days
    box = {}
    for (gid, ha), d in b.groupby(["game_id", "home_away"]):
        w = d[d.starter.fillna(False).astype(bool)]
        if len(w) == 1:
            box[gid, ha] = (int(w.player_id.iloc[0]), [(int(r.player_id), float(r.shots_against or 0), float(r.saves or 0)) for r in d.itertuples() if (r.shots_against or 0) > 0], int(d.day.iloc[0]))
    where = defaultdict(list)
    for (gid, ha) in box:
        if ha == "home" and (gid, "away") in box and gid in s.index:
            where[s.home_team_abbr[gid], s.away_team_abbr[gid]].append(gid)
    # The league's file gives full team names up to 2025 and only cities after that; its abbreviations never change.
    known = pd.concat([pd.read_parquet(CACHE / f"sched_{y}.parquet", columns=["home_team_name", "home_team_abbr"]) for y in range(2019, 2026)]).drop_duplicates()
    full = {n: {a for f, a in known.itertuples(index=False) if f.endswith(n) or n in f or ("Utah" in f and ("Utah" in n or n == "Mammoth"))} for n in set(g.hn) | set(g.an)}
    def find(r):
        c = [(abs(box[i, "home"][2] - r.day), i) for a in full[r.hn] for b_ in full[r.an] for i in where.get((a, b_), [])]
        return min(c)[1] if c and min(c)[0] <= 1 else None
    g["game"] = [find(r) for r in g.itertuples()]
    return g, box


def base(g):
    """A: the live filter, pricing each day before learning from it."""
    p = json.loads((ROOT / "kilbook" / "config.json").read_text())["nhl"]["margin"]["params"]
    x = g[g.close.notna()]
    d = x.assign(gameday=x.day, result=x.y, spread_line=x.close, total=np.nan, total_line=np.nan, epa_margin=np.nan, epa_total=np.nan)
    return pd.Series(ratings.run(d, "margin", p)[0], index=x.index).reindex(g.index)


def inputs(g, box, shrink=1000, half=60, mem=0.1, k=0.04, swap=0.0, seed=0):
    """Before each game: tonight's goalies against those the ratings learned from (in goals), shot difference and rest."""
    rng, lam = np.random.default_rng(seed), 0.5 ** (1 / half)
    sv, sh, ref, used, shot, day = {}, {}, {}, defaultdict(Counter), defaultdict(float), {}
    avg, hfa, X = 0.905, 2.0, np.full((len(g), 3), np.nan)
    val = lambda p: 29 * sv.get(p, 0.0) / (sh.get(p, 0.0) + shrink)
    R, i, season = g[["day", "season", "home_team", "away_team", "game", "neutral"]].to_records(index=False), 0, None
    while i < len(R):
        j = i
        while j < len(R) and R[j].day == R[i].day:
            j += 1
        if R[i].season != season:
            season, used = R[i].season, defaultdict(Counter)
            shot = defaultdict(float, {t: v * 0.5 for t, v in shot.items()})
        ok = [r for r in range(i, j) if R[r].game is not None and R[r].game == R[r].game]
        for r in range(i, j):
            h, a = R[r].home_team, R[r].away_team
            d = [0.0, 0.0]
            if r in ok:
                for s, (t, ha) in enumerate(((h, "home"), (a, "away"))):
                    q = box[R[r].game, ha][0]
                    other = [p for p, _ in used[t].most_common(3) if p != q]
                    if rng.random() < swap and other:
                        q = other[0]
                    d[s] = val(q) - ref.get(t, val(q))
            rest = [min(R[r].day - day.get(t, -9), 4) for t in (h, a)]
            X[r] = d[0] - d[1], shot[h] - shot[a], float(rest[0] == 1) - float(rest[1] == 1)
        for r in ok:
            h, a = R[r].home_team, R[r].away_team
            H, A = box[R[r].game, "home"], box[R[r].game, "away"]
            for t, (q, ps, _) in ((h, H), (a, A)):
                ref[t] = ref.get(t, val(q)) + mem * (val(q) - ref.get(t, val(q)))
                used[t][q] += 1
            for q, ps, _ in (H, A):
                for p, n, m in ps:
                    sv[p], sh[p] = sv.get(p, 0) * lam + m - avg * n, sh.get(p, 0) * lam + n
            diff = sum(n for _, n, _ in A[1]) - sum(n for _, n, _ in H[1])  # shots the home team took less those it faced
            miss = diff - (0 if R[r].neutral else hfa) - (shot[h] - shot[a])
            shot[h] += k * miss
            shot[a] -= k * miss
        for r in range(i, j):
            day[R[r].home_team] = day[R[r].away_team] = R[r].day
        i = j
    return pd.DataFrame(X, columns=["goalie", "shots", "tired"], index=g.index)


def loss(p, win):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(win * np.log(p) + (1 - win) * np.log(1 - p))


def fit(Z, win, l2=1.0):
    f = lambda w: loss(norm.cdf(Z @ w), win).sum() + l2 * (w[1:] ** 2).sum()
    return minimize(f, np.r_[1.0, np.zeros(Z.shape[1] - 1)], method="L-BFGS-B").x


def chance(kind, a, x, w):
    z = a / SD
    return norm.cdf(z + w[0] * x.goalie) if kind == "B" else norm.cdf(np.column_stack([z, x.goalie, x.shots, x.tired]) @ np.array(w))


def learn(kind, a, x, win):
    if kind == "B":
        grid = np.arange(-0.2, 1.21, 0.02)
        return [float(min(grid, key=lambda b: loss(norm.cdf(a / SD + b * x.goalie), win).sum()))]
    return [float(v) for v in fit(np.column_stack([a / SD, x.goalie, x.shots, x.tired]), win)]


GRID = [dict(shrink=s, half=h, mem=m, k=k) for s, h, m, k in itertools.product((600, 1500, 3000), (40, 100), (0.05, 0.15), (0.03, 0.08))]


def choose():
    g, box = load(2025)
    a, win = base(g), (g.y > 0).astype(float)
    ok = a.notna() & (g.y != 0)
    dev, mid = ok & g.season.isin([2023, 2024]), ok & (g.season == 2025)
    r, best = {"A": round(loss(norm.cdf(a[mid] / SD), win[mid]).mean(), 5)}, {}
    for kind in "BC":
        s = []
        for c in GRID:
            x = inputs(g, box, **c)
            w = learn(kind, a[dev], x[dev], win[dev])
            s.append((loss(chance(kind, a[dev], x[dev], w), win[dev]).mean(), c, w))
        best[kind] = min(s, key=lambda t: t[0])
        x = inputs(g, box, **best[kind][1])
        r[kind] = round(loss(chance(kind, a[mid], x[mid], best[kind][2]), win[mid]).mean(), 5)
        print(kind, "2023-24 A", round(loss(norm.cdf(a[dev] / SD), win[dev]).mean(), 5), "best", round(best[kind][0], 5), best[kind][1:])
    m = mid & g.close.notna()
    r["Vegas"] = round(loss(norm.cdf(g.close[m] / SD), win[m]).mean(), 5)
    kind = min("BC", key=lambda k: r[k])
    OUT.write_text(json.dumps({"kind": kind, "cfg": best[kind][1], "w": best[kind][2], "loss_2025": r}, indent=1) + "\n")
    print(OUT.read_text())


def final():
    p = json.loads(OUT.read_text())
    g, box = load(2027)
    a, win = base(g), (g.y > 0).astype(float)
    ok = a.notna() & (g.y != 0) & g.close.notna()
    share = g.game.notna()[ok].groupby(g.season).mean()
    assert (share[share.index >= 2023] > 0.98).all(), share.to_dict()
    for name, swap in (("starter known", 0.0), ("10% swapped", 0.1)):
        q = chance(p["kind"], a, inputs(g, box, **p["cfg"], swap=swap, seed=1), p["w"])
        for n, m in (("2026-27", g.season >= 2026), ("2026", g.season == 2026), ("2027", g.season == 2027)):
            m = m & ok
            A, N, V = (loss(np.asarray(c[m]), win[m]) for c in (pd.Series(norm.cdf(a / SD), g.index), pd.Series(q, g.index), pd.Series(norm.cdf(g.close / SD), g.index)))
            d = N - A
            e = 1.96 * d.std() / len(d) ** .5
            right = lambda c: 100 * ((np.asarray(c) > 0.5) == (win[m] > 0)).mean()
            print(f"{name:13} {n:7} n={m.sum()} A {A.mean():.4f} new {N.mean():.4f} Vegas {V.mean():.4f} | {d.mean():+.4f} ({d.mean() - e:+.4f} to {d.mean() + e:+.4f}) | winners {right(norm.cdf(a[m] / SD)):.1f}% -> {right(pd.Series(q, g.index)[m]):.1f}%, Vegas {right(norm.cdf(g.close[m] / SD)):.1f}%")


if __name__ == "__main__":
    {"choose": choose, "final": final}[sys.argv[1]]()
