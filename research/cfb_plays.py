"""Test 18: what play-by-play adds to our college football line. Rules in docs/RESEARCH.md."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kilbook import college, ratings  # noqa: E402

CACHE = college.CACHE / "cfbpbp"
COLS = ["game_id", "pos_team_id", "pass", "rush", "sack", "passer_player_name", "EPA", "EPA_success", "garbage_time",
        "scrimmage_play", "is_turnover", "EPA_sp"]


def boxes():
    """One row per game and team with the ball: how well its offence, passing, running and kicking did, and who threw."""
    out = []
    for p in sorted(CACHE.glob("play_*.parquet")):
        d = pd.read_parquet(p, columns=COLS)
        d = d.assign(pos_team_id=d.pos_team_id.astype("Int64").astype(str), EPA=d.EPA.clip(-7, 7).astype(float))
        s = d[(d["pass"].astype(bool) | d["rush"].astype(bool)) & ~d.garbage_time.astype(bool)]
        k = ["game_id", "pos_team_id"]
        ps, ru, turn = s["pass"].astype(bool), s["rush"].astype(bool), s.is_turnover.astype(bool)
        a = pd.DataFrame({"n": s.groupby(k).size(), "epa": s.groupby(k).EPA.sum(), "good": s.EPA_success.astype(float).groupby([s[c] for c in k]).sum(),
                          "np": ps.groupby([s[c] for c in k]).sum(), "ep": s[ps].groupby(k).EPA.sum(), "nr": ru.groupby([s[c] for c in k]).sum(), "er": s[ru].groupby(k).EPA.sum(),
                          "clean": s[~turn].groupby(k).EPA.sum(), "turns": turn.groupby([s[c] for c in k]).sum(), "sp": d.groupby(k).EPA_sp.sum()})
        t = d[d["pass"].astype(bool) & d.passer_player_name.notna() & (d.passer_player_name != "")]
        q = t.groupby(k + ["passer_player_name"]).EPA.agg(["size", "sum"]).reset_index().sort_values("size", ascending=False).drop_duplicates(k).set_index(k)
        a["qb"], a["qn"], a["qe"] = q.passer_player_name, q["size"], q["sum"]
        out.append(a.reset_index().rename(columns={"pos_team_id": "team"}))
    return pd.concat(out, ignore_index=True)


def table():
    """Every FBS game with both teams' boxes beside the score and the closing line."""
    g, b = college.load(), boxes()
    b["game_id"] = b.game_id.astype("int64")
    b = b[b.n >= 15].drop_duplicates(["game_id", "team"])
    for s in ("home", "away"):
        g = g.merge(b.add_prefix(f"{s}_").rename(columns={f"{s}_game_id": "game_id", f"{s}_team": "k"}), left_on=["game_id", f"{s}_team"], right_on=["game_id", "k"], how="left", suffixes=("", "_b")).drop(columns="k")
    g["home_qb"], g["away_qb"] = g.pop("home_qb_b"), g.pop("away_qb_b")
    return g.sort_values(["gameday", "game_id"]).reset_index(drop=True)


KIND = {"margin": ("result", "spread_line"), "total": ("total", "total_line")}


def signals(g):
    """Each game's efficiency as points, and the passer we would have expected. The point values are fitted on 2006-2020."""
    g = g.copy()
    both = g.home_n.notna() & g.away_n.notna()
    X = {}
    for kind, sign in (("margin", -1), ("total", 1)):
        X[kind] = pd.DataFrame({c: g[f"home_{c}"] + sign * g[f"away_{c}"] for c in ("clean", "sp", "turns", "n")})
        fit = both & (g.season <= 2020) & g[KIND[kind][0]].notna()
        A = np.column_stack([np.ones(fit.sum()), X[kind][fit]])
        w = np.linalg.lstsq(A, g.loc[fit, KIND[kind][0]], rcond=None)[0]
        w[0] = w[0] if kind == "total" else 0.0
        if kind == "margin":  # plays run and turnovers say little about the next game: they enter through the tuned share below
            g.attrs["margin_w"] = w
        g[f"epa_{kind}"] = w[0] + X[kind] @ w[1:]
        g[f"luck_{kind}"] = X[kind].turns * w[3]
    last = {}
    for s in ("home", "away"):
        g[f"{s}_guess"] = None
    rec = {s: g.columns.get_loc(f"{s}_guess") for s in ("home", "away")}
    days = g.gameday.to_numpy()
    H, A, hq, aq, season = g.home_team.to_numpy(), g.away_team.to_numpy(), g.home_qb.to_numpy(), g.away_qb.to_numpy(), g.season.to_numpy()
    guess = {"home": np.full(len(g), None, object), "away": np.full(len(g), None, object)}
    i = 0
    while i < len(g):
        j = i
        while j < len(g) and days[j] == days[i]:
            j += 1
        for k in range(i, j):
            guess["home"][k], guess["away"][k] = last.get(H[k]), last.get(A[k])
        for k in range(i, j):
            for t, q in ((H[k], hq[k]), (A[k], aq[k])):
                if isinstance(q, str):
                    last[t] = q
        i = j
    for s in guess:
        g[f"{s}_guess"] = guess[s]
    return g


def run(g, kind, p, qbs=True, luck=0.0, stop=None):
    """The live filter, but pricing with the passer we would have guessed and learning from the one who played."""
    f = ratings.Filter(kind, p)
    y, line = KIND[kind]
    cols = ["gameday", "season", "week", "home_team", "away_team", "neutral", "dome", y, line, "home_qb", "away_qb", "home_guess", "away_guess"]
    d = g[cols].copy()
    d["sig"] = g[f"epa_{kind}"] - luck * g[f"luck_{kind}"]
    rows = d.to_dict("records")
    out, season, week, i = np.full(len(rows), np.nan), None, None, 0
    none = lambda q: q if qbs and isinstance(q, str) else None
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]["gameday"] == rows[i]["gameday"]:
            j += 1
        r = rows[i]
        if stop and r["season"] > stop:
            break
        if r["season"] != season:
            if season is not None:
                for k in [k for k in f.last if f.last[k] < r["season"] - 1]:
                    f.last[k] = 0  # gone for a year: dropped by new_season
                f.new_season(r["season"])
            season = r["season"]
        if r["week"] != week:
            f.new_week()
            week = r["week"]
        for k in range(i, j):
            q = rows[k]
            out[k] = f.predict({**q, "home_qb": none(q["home_guess"]), "away_qb": none(q["away_guess"])}, season)[0]
        for k in range(i, j):
            q = {**rows[k], "home_qb": none(rows[k]["home_qb"]), "away_qb": none(rows[k]["away_qb"])}
            if q[y] == q[y]:
                f.update(q, season, q[line], p["s_line"])
                f.update(q, season, q[y], p["s_score"])
                f.update(q, season, q["sig"], p["s_epa"])
        i = j
    return out


BOX = {"s_line": (2, 12), "s_score": (4, 40), "s_epa": (6, 40), "q_week": (0.02, 12), "q_season": (4, 60), "rho": (0.5, 0.95), "qb_var": (1, 60), "qb_mean": (-6, 3), "team_var": (60, 400)}


def tune(kind, trials=60, seed=0):
    """Settings for B on 2008-2020: start from today's, keep a random step when it lowers the average miss."""
    g = signals(pd.read_pickle(CACHE / "table.pkl"))
    g = g[g.season <= 2020].reset_index(drop=True)
    y, line = KIND[kind]
    ok = (g.season >= 2008) & g[y].notna()
    miss = lambda p: float(np.abs(g[y] - run(g, kind, {k: p[k] for k in BOX}, p["qbs"], p["luck"]))[ok].mean())
    now = json.loads((college.CACHE.parent / "kilbook" / "config.json").read_text())["cfb"][kind]["params"]
    base = float(np.abs(g[y] - run(g, kind, now | {"s_epa": 0.0}, False))[ok].mean())
    rng = np.random.default_rng(seed)
    p = {k: float(np.clip(now[k], *BOX[k])) if k != "s_epa" else 13.0 for k in BOX} | {"luck": 0.5, "qbs": seed % 2 == 0}
    if p["qbs"]:
        p["qb_var"], p["qb_mean"] = 10.0, -2.0
    if seed >= 10:  # second round, wider limits: carry on from the first round's best
        p = min((json.loads(f.read_text()) for f in CACHE.glob(f"b_{kind}_[0-9].json")), key=lambda r: r["b"])["p"]
    best = miss(p)
    for t in range(trials):
        q = dict(p)
        for k in rng.choice([*BOX, "luck"], rng.integers(1, 5), replace=False):
            if k == "luck":
                q[k] = float(np.clip(q[k] + rng.normal(0, 0.3), 0, 1))
            elif k in ("rho", "qb_mean"):
                q[k] = float(np.clip(q[k] + rng.normal(0, 0.05 if k == "rho" else 1.0), *BOX[k]))
            else:
                q[k] = float(np.clip(q[k] * np.exp(rng.normal(0, 0.35)), *BOX[k]))
        if (m := miss(q)) < best:
            p, best = q, m
    return {"kind": kind, "seed": seed, "a": base, "b": best, "p": p}


RATE = {"ep": "np", "er": "nr", "good": "n", "clean": "n", "sp": None, "n": None, "turns": None}


def features(g, b_margin, b_total, k=0.12, keep=0.6):
    """What the trees see before each game: opponent-adjusted attack and defence on seven measures, and the setting."""
    stat = {}
    for c, per in RATE.items():
        for s in ("home", "away"):
            v = g[f"{s}_{c}"].astype(float)
            stat[c, s] = (v / g[f"{s}_{per}"].clip(lower=5) if per else v).to_numpy()
    mean = {c: np.nanmean(np.concatenate([stat[c, s][(g.season <= 2012).to_numpy()] for s in ("home", "away")])) for c in RATE}
    off, dfn, played, day, starts, prev = {}, {}, {}, {}, {}, {}
    H, A, D, S = g.home_team.to_numpy(), g.away_team.to_numpy(), pd.to_datetime(g.gameday).to_numpy(), g.season.to_numpy()
    qb = {"home": g.home_qb.to_numpy(), "away": g.away_qb.to_numpy()}
    rows, season, i = [None] * len(g), None, 0
    zero = lambda d, t: d.setdefault(t, np.zeros(len(RATE)))
    while i < len(g):
        j = i
        while j < len(g) and D[j] == D[i]:
            j += 1
        if S[i] != season:
            season = S[i]
            for d in (off, dfn):
                for t in d:
                    d[t] = d[t] * keep
            played, starts = {}, {q: n * 0.5 for q, n in starts.items()}
        for r in range(i, j):
            h, a = H[r], A[r]
            eh, ea = zero(off, h) + zero(dfn, a), zero(off, a) + zero(dfn, h)
            rest = [min((D[r] - day[t]) / np.timedelta64(1, "D"), 40) if t in day else 40 for t in (h, a)]
            st = [starts.get(prev.get(t, (None, None))[0], 0) for t in (h, a)]
            new = [float(t in prev and prev[t][0] != prev[t][1]) for t in (h, a)]  # last week's passer was not the one before
            rows[r] = [*(eh - ea), *(eh + ea), rest[0] - rest[1], min(rest), st[0] - st[1], min(st), new[0] - new[1], sum(new), min(played.get(h, 0), played.get(a, 0))]
        for r in range(i, j):
            h, a = H[r], A[r]
            if g.result.iat[r] == g.result.iat[r]:
                for s, t, o in (("home", h, a), ("away", a, h)):
                    x = np.array([stat[c, s][r] for c in RATE])
                    miss = x - np.array([mean[c] for c in RATE]) - off[t] - dfn[o]
                    miss = np.where(np.isnan(miss), 0, miss)
                    off[t] = off[t] + k * miss
                    dfn[o] = dfn[o] + k * miss
                    if isinstance(q := qb[s][r], str):
                        prev[t] = (q, prev.get(t, (q, q))[0])
                        starts[q] = starts.get(q, 0) + 1
                for t in (h, a):
                    played[t], day[t] = played.get(t, 0) + 1, D[r]
        i = j
    names = [f"d_{c}" for c in RATE] + [f"s_{c}" for c in RATE] + ["d_rest", "rest", "d_starts", "starts", "d_newqb", "newqb", "played"]
    x = pd.DataFrame(rows, columns=names, index=g.index, dtype=float)
    x["b_margin"], x["b_total"], x["week"], x["neutral"], x["bowl"] = b_margin, b_total, g.week.clip(upper=17), g.neutral, g.playoff
    return x


TREES = [dict(num_leaves=n, min_child_samples=m, n_estimators=t) for n in (4, 8) for m in (100, 300) for t in (100, 300)]


def trees(g, x, base, y, seasons, cfg):
    """The base number plus a correction learned only from earlier seasons."""
    from lightgbm import LGBMRegressor
    out, ok = np.full(len(g), np.nan), (g.season >= 2008) & y.notna()
    for s in seasons:
        tr, te = ok & (g.season < s), g.season == s
        m = LGBMRegressor(learning_rate=0.03, subsample=0.7, subsample_freq=1, colsample_bytree=0.5, reg_lambda=10, verbose=-1, n_jobs=1, random_state=0, **cfg)
        out[te] = base[te] + m.fit(x[tr], (y - base)[tr]).predict(x[te])
    return out


def best(kind):
    rs = [json.loads(p.read_text()) for p in CACHE.glob(f"b_{kind}_*.json")]
    return min(rs, key=lambda r: r["b"])


def choose():
    """Pick the trees on 2013-2020, then B or C on 2021-2023. Nothing here opens a score from 2024 on."""
    g = signals(pd.read_pickle(CACHE / "table.pkl"))
    g = g[g.season <= 2023].reset_index(drop=True)
    base = {k: run(g, k, {c: best(k)["p"][c] for c in BOX}, best(k)["p"]["qbs"], best(k)["p"]["luck"]) for k in KIND}
    x, now, pick = features(g, base["margin"], base["total"]), json.loads((college.CACHE.parent / "kilbook" / "config.json").read_text())["cfb"], {}
    for k, (y, line) in KIND.items():
        a = ratings.run(g, k, now[k]["params"])[0]
        old = g.season.between(2013, 2020) & g[y].notna()
        score = lambda p, m: float(np.abs(g[y] - p)[m].mean())
        cfg = min(TREES, key=lambda c: score(trees(g, x, base[k], g[y], range(2013, 2021), c), old))
        c = trees(g, x, base[k], g[y], range(2013, 2024), cfg)
        mid = g.season.between(2021, 2023) & g[y].notna() & g[line].notna()
        r = {n: [round(score(p, m & g[line].notna()), 3) for m in (old, mid)] for n, p in (("A", a), ("B", base[k]), ("C", c), ("Vegas", g[line]))}
        pick[k] = {"choice": min("BC", key=lambda n: r[n][1]), "trees": cfg, "b": best(k)["p"], "misses_2013_2020_then_2021_2023": r}
        print(k, json.dumps(pick[k]))
    (Path(__file__).parent / "cfb_plays.json").write_text(json.dumps(pick, indent=1) + "\n")


def final():
    """The one look at 2024, 2025 and 2026."""
    pick = json.loads((Path(__file__).parent / "cfb_plays.json").read_text())
    g = signals(pd.read_pickle(CACHE / "table.pkl"))
    base = {k: run(g, k, {c: pick[k]["b"][c] for c in BOX}, pick[k]["b"]["qbs"], pick[k]["b"]["luck"]) for k in KIND}
    now, x = json.loads((college.CACHE.parent / "kilbook" / "config.json").read_text())["cfb"], features(g, base["margin"], base["total"])
    for k, (y, line) in KIND.items():
        a = ratings.run(g, k, now[k]["params"])[0]
        c = trees(g, x, base[k], g[y], range(2024, 2027), pick[k]["trees"])
        p = c if pick[k]["choice"] == "C" else base[k]
        ok = g.season.between(2024, 2026) & g[y].notna() & g[line].notna()
        for n, m in [("all", ok), *((str(s), ok & (g.season == s)) for s in (2024, 2025, 2026)), ("bowls", ok & (g.playoff == 1))]:
            t, us, old, v = g[y][m], p[m], a[m], g[line][m]
            d = np.abs(t - us) - np.abs(t - old)
            w = np.sign(us - v) * np.sign(t - v)
            print(f"{k:6} {n:5} n={m.sum()} A {np.abs(t - old).mean():.3f} new({pick[k]['choice']}) {np.abs(t - us).mean():.3f} Vegas {np.abs(t - v).mean():.3f} | new-A {d.mean():+.3f} ({d.mean() - 1.96 * d.std() / len(d) ** .5:+.3f} to {d.mean() + 1.96 * d.std() / len(d) ** .5:+.3f}) | side {(w > 0).sum()}-{(w < 0).sum()} | gap to Vegas {np.abs(us - v).mean():.2f} was {np.abs(old - v).mean():.2f}")


if __name__ == "__main__" and sys.argv[1] == "tune":
    r = tune(sys.argv[2], int(sys.argv[4]), int(sys.argv[3]))
    (CACHE / f"b_{r['kind']}_{r['seed']}.json").write_text(json.dumps(r))
    print(r)
elif __name__ == "__main__":
    {"choose": choose, "final": final}[sys.argv[1]]()
