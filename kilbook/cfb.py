"""Our college football spread: ratings that also learn from every play and every passer (docs/RESEARCH.md, section 18).

python -m kilbook.cfb          price the coming games into data/cfb_ours.json (needs requirements-deep.txt)
python -m kilbook.cfb freeze   rebuild the stored history from play-by-play, once a year
Our totals did not get better this way, so they still come from ratings.py. The settings are frozen in kilbook/cfb_plays.json.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import college, ratings
from .data import _get

ROOT = Path(__file__).resolve().parent.parent
URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_cfb_pbp/play_by_play_{}.parquet"
CACHE = college.CACHE / "cfbpbp"
HISTORY = ROOT / "kilbook" / "state" / "cfb_box.csv.gz"  # one row per game and team, seasons already over
OURS = ROOT / "data" / "cfb_ours.json"
PICK = json.loads((ROOT / "kilbook" / "cfb_plays.json").read_text())
COLS = ["game_id", "pos_team_id", "pass", "rush", "sack", "passer_player_name", "EPA", "EPA_success", "garbage_time",
        "scrimmage_play", "is_turnover", "EPA_sp"]


def _plays(year, refresh):
    CACHE.mkdir(parents=True, exist_ok=True)
    return _get(URL.format(year), CACHE / f"play_{year}.parquet", refresh)


def boxes(paths):
    """One row per game and team with the ball: how well its offence, passing, running and kicking did, and who threw."""
    out = []
    for p in paths:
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


def table(b):
    """Every FBS game with both teams' boxes beside the score and the closing line."""
    g = college.load()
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
        g[f"epa_{kind}"] = w[0] + X[kind] @ w[1:]
        g[f"luck_{kind}"] = X[kind].turns * w[3]
    last = {}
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


def run(g, kind, p, qbs=True, luck=0.0):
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


def trees(g, x, base, y, seasons, cfg):
    """The base number plus a correction learned only from earlier seasons."""
    import lightgbm as lgb  # its own interface: the one the test used needs scikit-learn, which the live job does not have
    out, ok = np.full(len(g), np.nan), (g.season >= 2008) & y.notna()
    for s in seasons:
        tr, te = ok & (g.season < s), g.season == s
        m = lgb.train(dict(objective="regression", learning_rate=0.03, bagging_fraction=0.7, bagging_freq=1, feature_fraction=0.5, lambda_l2=10, verbose=-1, num_threads=1, seed=0,
                           num_leaves=cfg["num_leaves"], min_data_in_leaf=cfg["min_child_samples"]), lgb.Dataset(x[tr], (y - base)[tr]), cfg["n_estimators"])
        out[te] = base[te] + m.predict(x[te])
    return out


def base(g):
    """The ratings alone, for spreads and totals."""
    return {k: run(g, k, PICK[k]["b"], PICK[k]["b"]["qbs"], PICK[k]["b"]["luck"]) for k in KIND}


def predict(g, season):
    """Our spread for every game of a season, positive when the home team is favoured."""
    g = signals(g)
    b = base(g)
    return trees(g, features(g, b["margin"], b["total"]), b["margin"], g.result, [season], PICK["margin"]["trees"])


def load():
    h = pd.read_csv(HISTORY, dtype={"team": str})
    last = college.date.today().year - (college.date.today().month < 8)
    new = boxes([_plays(y, y == last) for y in range(int(h.season.max()) + 1, last + 1)])
    return table(pd.concat([h.drop(columns="season"), new], ignore_index=True)), last


def ours(path=OURS, now=None):
    """{game id: our spread}, or nothing when the file is missing or over three days old: the plain ratings then price the game."""
    if not path.exists():
        return {}
    d = json.loads(path.read_text())
    old = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(d["made"])
    return d["games"] if old < timedelta(days=3) else {}


def main():
    now = datetime.now(timezone.utc)
    g = college.load(refresh=True)
    if not (g.result.isna() & g.kickoff.between(pd.Timestamp(now), pd.Timestamp(now + timedelta(days=30)))).any():
        return print("cfb: no games in the next 30 days")
    g, last = load()
    soon = g.result.isna() & (g.season == last) & g.kickoff.between(pd.Timestamp(now), pd.Timestamp(now + timedelta(days=30)))
    if soon.any():
        g["p"] = predict(g, last)
    games = {str(r.game_id): round(r.p, 1) + 0.0 for r in g[soon].itertuples() if r.p == r.p} if soon.any() else {}
    OURS.write_text(json.dumps({"made": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "games": games}, indent=0) + "\n")
    print(f"cfb: {len(games)} games priced from plays")


def freeze():
    over = range(college.FIRST_SEASON, college.date.today().year - (college.date.today().month < 8))
    b = pd.concat([boxes([_plays(y, False)]).assign(season=y) for y in over], ignore_index=True)
    b.to_csv(HISTORY, index=False, float_format="%.5f", compression={"method": "gzip", "mtime": 0})


if __name__ == "__main__":
    freeze() if sys.argv[1:] == ["freeze"] else main()
