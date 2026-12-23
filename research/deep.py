"""Section 15: a transformer and boosted trees on player box scores, tested against the opening and closing line.

python -m research.deep predict LEAGUE LAG    (LAG 1: know results up to two days before, as when lines open; LAG 0: up to the day before)
python -m research.deep judge
"""
import json
import sys
from collections import deque

import numpy as np
import pandas as pd
from scipy.stats import norm

from kilbook import daily
from kilbook.data import CACHE
from kilbook.ratings import Filter

BOX = {"nba": "nba", "ncaab": "mens_college_basketball", "wcbb": "womens_college_basketball"}
FOLDS = [((2023,), (2024,)), ((2023, 2024), (2025,)), ((2023, 2024, 2025), (2026, 2027))]
G, P, GF, PF, SEEDS = 10, 10, 19, 12, 3  # games and players read per team, numbers per game and player


def games(lg):
    rows = []
    for x in map(json.loads, open(CACHE / f"espn_{lg}.jsonl")):
        if x["stype"] not in (2, 3) or x["home_score"] is None:
            continue
        r = {"id": x["id"], "date": x["date"], "season": x["season"], "neutral": x["neutral"], "home_team": str(x["home_id"]), "away_team": str(x["away_id"]), "home_qb": None, "away_qb": None,
             "margin": x["home_score"] - x["away_score"], "total": x["home_score"] + x["away_score"]}
        for k in ("margin", "total"):
            r[f"{k}_mid"] = daily.consensus(x["books"], lg, k) if x["books"] else None  # the closing line, middle of all books
            for w, opening in (("open", True), ("close", False)):
                q = daily.prime(x["books"], lg, k, opening)
                r[f"{k}_{w}"], r[f"{k}_{w}_up"], r[f"{k}_{w}_down"] = q[1] if q else (None,) * 3
        rows.append(r)
    g = pd.DataFrame(rows).drop_duplicates("id")
    t = pd.to_datetime(g.date, utc=True, format="ISO8601").dt.tz_convert("America/New_York").dt.tz_localize(None)
    g["day"] = (t.dt.normalize() - pd.Timestamp("2022-01-01")).dt.days
    g["week"], g["dome"] = g.day // 7, 0
    num = [c for c in g if c.startswith(("margin", "total"))]
    g[num] = g[num].astype(float)
    for i, k in enumerate(("margin", "total")):
        g.loc[(g[f"{k}_mid"] - g[f"{k}_open"]).abs() > daily.SD[lg][i], f"{k}_open"] = np.nan  # broken quotes
    return g.sort_values(["day", "id"]).reset_index(drop=True)


STAT = {"field_goals_made": "fgm", "field_goals_attempted": "fga", "three_point_field_goals_made": "tpm", "three_point_field_goals_attempted": "tpa", "free_throws_made": "ftm", "free_throws_attempted": "fta",
        "offensive_rebounds": "orb", "defensive_rebounds": "drb", "assists": "ast", "steals": "stl", "blocks": "blk", "turnovers": "tov", "fouls": "pf", "points": "pts"}


def boxes(lg):
    """{game id: {team id: (team totals, [(player, minutes, started, stats)])}}"""
    out, cols = {}, list(STAT)
    for y in range(2023, 2028):
        d = pd.read_parquet(CACHE / f"pb_{BOX[lg]}_{y}.parquet", columns=["game_id", "team_id", "athlete_id", "minutes", "starter", *cols])
        d = d[d.minutes.fillna(0) > 0].fillna({c: 0 for c in cols})
        v, m = d[cols].to_numpy(float), d.minutes.to_numpy(float)
        for i, (g, t, a, s) in enumerate(zip(d.game_id.astype(str), d.team_id.astype(int).astype(str), d.athlete_id, d.starter.astype(bool))):
            out.setdefault(g, {}).setdefault(t, []).append((a, m[i], s, v[i]))
    return {g: {t: (np.sum([x[3] for x in ps], 0), ps) for t, ps in ts.items()} for g, ts in out.items()}


IX = {n: i for i, n in enumerate(STAT.values())}
g_ = lambda v, n: v[IX[n]]
poss = lambda v: max(g_(v, "fga") - g_(v, "orb") + g_(v, "tov") + .44 * g_(v, "fta"), 20)
gamescore = lambda v: g_(v, "pts") + .4 * g_(v, "fgm") - .7 * g_(v, "fga") - .4 * (g_(v, "fta") - g_(v, "ftm")) + .7 * g_(v, "orb") + .3 * g_(v, "drb") + g_(v, "stl") + .7 * g_(v, "ast") + .7 * g_(v, "blk") - .4 * g_(v, "pf") - g_(v, "tov")


def rates(a, b):
    """Seven rates of team a against team b."""
    fga = max(g_(a, "fga"), 1)
    return [g_(a, "pts") / poss(a), (g_(a, "fgm") + .5 * g_(a, "tpm")) / fga, g_(a, "tov") / poss(a), g_(a, "orb") / max(g_(a, "orb") + g_(b, "drb"), 1), g_(a, "fta") / fga, g_(a, "tpa") / fga, g_(a, "ast") / max(g_(a, "fgm"), 1)]


class Team:
    def __init__(self):
        self.log, self.players, self.avg, self.n, self.days = deque(maxlen=G), {}, None, 0, deque(maxlen=10)


def kalman(g, kind, p, lag, lines):
    """Pregame predictions from results, and from old closing lines too if asked."""
    f, rows, out = Filter(kind, p), g.to_dict("records"), np.full(len(g), np.nan)
    season = week = None
    i = j = 0
    def learn(r):
        if lines and r[f"{kind}_mid"] == r[f"{kind}_mid"]:
            f.update(r, r["season"], r[f"{kind}_mid"], p["s_line"])
        f.update(r, r["season"], r[kind], p["s_score"])
    while i < len(rows):
        d, new = rows[i]["day"], rows[i]["season"] != season
        while j < i and (rows[j]["day"] < d - lag or new):
            learn(rows[j])
            j += 1
        if new:
            if season is not None:
                f.new_season(rows[i]["season"])
            season = rows[i]["season"]
        if rows[i]["week"] != week:
            f.new_week()
            week = rows[i]["week"]
        while i < len(rows) and rows[i]["day"] == d:
            out[i] = f.predict(rows[i], season)[0]
            i += 1
    return out


def build(lg, lag):
    """Everything known before each game: table T, past games S (n, 2, G, GF), likely players Q (n, 2, P, PF)."""
    g, box = games(lg), boxes(lg)
    cfg = json.loads(open("kilbook/config.json").read())
    par = {k: cfg[lg][k]["params"] if lg in cfg else json.loads(open(f"research/daily_{lg}_{k}.json").read())["params"] for k in ("margin", "total")}
    K = {(k, l): kalman(g, k, par[k], lag, l) for k in ("margin", "total") for l in (False, True)}
    rows, n = g.to_dict("records"), len(g)
    S, Q, T = np.zeros((n, 2, G, GF), np.float32), np.zeros((n, 2, P, PF), np.float32), []
    teams, career = {}, {}
    season, j = None, 0

    def learn(r, k):
        b = box.get(r["id"], {})
        h, a = b.get(r["home_team"]), b.get(r["away_team"])
        for side, me, it, (t, o) in ((1, h, a, (r["home_team"], r["away_team"])), (-1, a, h, (r["away_team"], r["home_team"]))):
            x = teams.setdefault(t, Team())
            x.n += 1
            x.days.append(r["day"])
            if not me or not it:
                continue
            v = rates(me[0], it[0]) + rates(it[0], me[0]) + [poss(me[0]) / 70, side * r["margin"] / 10, side * K["margin", False][k] / 10, float(side > 0 and not r["neutral"])]
            x.log.append((r["day"], v))
            x.avg = np.array(v) if x.avg is None else .9 * x.avg + .1 * np.array(v)
            played = {p[0]: p for p in me[1]}
            for pid in played.keys() | x.players.keys():
                q = x.players.setdefault(pid, {"m": 0.0, "w": 0.0, "start": 0.0, "missed": 0, "gp": 0})
                p = played.get(pid)
                q["m"], q["w"], q["start"] = .8 * q["m"] + .2 * (p[1] if p else 0), .8 * q["w"] + .2, .8 * q["start"] + .2 * (p[2] if p else 0)
                q["missed"] = 0 if p else q["missed"] + 1
                q["gp"] += bool(p)
                if p:
                    c = career.setdefault(pid, np.zeros(9))
                    c *= .95
                    c += [p[1], gamescore(p[3]), g_(p[3], "pts"), g_(p[3], "tpa"), g_(p[3], "ast"), g_(p[3], "orb") + g_(p[3], "drb"), g_(p[3], "tov"), g_(p[3], "stl") + g_(p[3], "blk"), g_(p[3], "fga") + .44 * g_(p[3], "fta") + g_(p[3], "tov")]

    base = np.array([60, 60 * .3, 60 * .33, 60 * .1, 60 * .06, 60 * .15, 60 * .06, 60 * .04, 60 * .4])  # an average player, worth 60 minutes of evidence
    i = 0
    while i < n:
        d, new = rows[i]["day"], rows[i]["season"] != season
        while j < i and (rows[j]["day"] < d - lag or new):
            learn(rows[j], j)
            j += 1
        if new:
            season, teams = rows[i]["season"], {}  # rosters start over; what each player has shown carries on, even to a new school
        while i < n and rows[i]["day"] == d:
            r, t = rows[i], {"neutral": rows[i]["neutral"], "month": (d % 365) / 365, "post": 0}
            for s, side in enumerate(("home", "away")):
                x = teams.get(r[f"{side}_team"]) or Team()
                for k, (day, v) in enumerate(reversed(x.log)):
                    S[i, s, k] = [*v, 1.0]
                exp = sorted(((q["m"] / q["w"], pid, q) for pid, q in x.players.items() if q["missed"] < 12), key=lambda z: -z[0])[:P]
                tot = sum(z[0] for z in exp) or 1
                val = []
                for k, (m, pid, q) in enumerate(exp):
                    c = career[pid] + base if pid in career else base
                    per = c[1:] / c[0]
                    val.append((m, per[0], q["missed"], career[pid][0] if pid in career else 0))
                    Q[i, s, k] = [m / 40, *(per * 2), q["start"] / q["w"], min(q["missed"], 5) / 5, 1.0]
                a = x.avg if x.avg is not None else np.full(GF - 1, np.nan)
                t |= {f"{side}_{k}": v for k, v in enumerate(a)}
                share = np.array([m * max(v, .01) for m, v, _, _ in val]) if val else np.array([np.nan])
                out = sum(m * v for m, v, gone, _ in val if gone)
                t |= {f"{side}_strength": sum(m * v for m, v, _, _ in val) / tot if val else np.nan, f"{side}_healthy": sum(m * v for m, v, gone, _ in val if not gone) / tot if val else np.nan, f"{side}_out": out / tot,
                      f"{side}_top1": share.max() / share.sum(), f"{side}_top3": np.sort(share)[-3:].sum() / share.sum(), f"{side}_seasoned": sum(m * c for m, _, _, c in val) / tot if val else np.nan,
                      f"{side}_rest": min(d - x.days[-1], 10) if x.days else 10, f"{side}_busy": sum(d - q <= 7 for q in x.days), f"{side}_n": x.n}
            t |= {"k_margin": K["margin", False][i], "k_total": K["total", False][i], "kl_margin": K["margin", True][i], "kl_total": K["total", True][i],
                  "d_strength": t["home_strength"] - t["away_strength"], "d_healthy": t["home_healthy"] - t["away_healthy"], "d_rest": t["home_rest"] - t["away_rest"]}
            T.append(t)
            i += 1
    return g, pd.DataFrame(T), S, Q


def network(T, S, Q, Y, train, test, seed):
    import torch
    from torch import nn
    torch.manual_seed(seed)
    torch.set_num_threads(1)
    mu, sd = np.nanmean(T[train], 0), np.nanstd(T[train], 0) + 1e-6
    X = np.clip(np.nan_to_num((T - mu) / sd), -5, 5).astype(np.float32)
    ym, ys = Y[train].mean(0), Y[train].std(0)
    def scale(A):
        on = A[train][A[train][..., -1] > 0]
        B = np.clip((A - on.mean(0)) / (on.std(0) + 1e-6), -5, 5)
        B[..., -1] = 0
        return (B * (A[..., -1:] > 0)).astype(np.float32)
    s, q, sm, qm = scale(S), scale(Q), S[..., -1] == 0, Q[..., -1] == 0
    D = 48

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.g, self.p, self.kind, self.place = nn.Linear(GF, D), nn.Linear(PF, D), nn.Embedding(4, D), nn.Embedding(max(G, P), D)
            self.cls = nn.Parameter(torch.zeros(1, 1, D))
            layer = nn.TransformerEncoderLayer(D, 4, 96, .2, batch_first=True, norm_first=True)
            self.body = nn.TransformerEncoder(layer, 2, enable_nested_tensor=False)
            self.head = nn.Sequential(nn.Linear(D + X.shape[1], 96), nn.GELU(), nn.Dropout(.3), nn.Linear(96, 2))

        def forward(self, x, a, b, am, bm):
            tok = [self.cls.expand(len(x), -1, -1)]
            for h in (0, 1):
                tok += [self.g(a[:, h]) + self.kind.weight[h] + self.place.weight[:G], self.p(b[:, h]) + self.kind.weight[2 + h] + self.place.weight[:P]]
            mask = torch.cat([torch.zeros(len(x), 1, dtype=torch.bool), am[:, 0], bm[:, 0], am[:, 1], bm[:, 1]], 1)
            return self.head(torch.cat([self.body(torch.cat(tok, 1), src_key_padding_mask=mask)[:, 0], x], 1))

    net, t = Net(), torch.from_numpy
    data, y = [t(X), t(s), t(q), t(sm), t(qm)], t(((Y - ym) / ys).astype(np.float32))
    epochs, size = 12, 256
    opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=.05)
    steps = epochs * (len(train) // size + 1)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, 2e-3, total_steps=steps)
    for _ in range(epochs):
        for part in torch.randperm(len(train)).split(size):
            k = t(train)[part]
            opt.zero_grad()
            nn.functional.huber_loss(net(*(x[k] for x in data)), y[k], delta=1.5).backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            plan.step()
    net.eval()
    with torch.no_grad():
        return np.concatenate([net(*(x[k] for x in data)).numpy() for k in t(test).split(1024)]) * ys + ym


def trees(T, Y, train, test, seed):
    from lightgbm import LGBMRegressor
    make = lambda: LGBMRegressor(n_estimators=400, learning_rate=.03, num_leaves=12, min_child_samples=100, subsample=.7, subsample_freq=1, colsample_bytree=.5, reg_lambda=10, verbose=-1, n_jobs=1, random_state=seed)
    return np.stack([make().fit(T[train], Y[train, k]).predict(T[test]) for k in (0, 1)], 1)


def predict(lg, lag):
    g, T, S, Q = build(lg, lag)
    cols, T = list(T), T.to_numpy(float)
    Y, out = g[["margin", "total"]].to_numpy(float), g.copy()
    for m in ("net", "tree"):
        out[f"{m}_margin"] = out[f"{m}_total"] = np.nan
    out["old_margin"], out["old_total"], out["fused_margin"], out["fused_total"] = (T[:, cols.index(c)] for c in ("k_margin", "k_total", "kl_margin", "kl_total"))
    print(lg, lag, T.shape, flush=True)
    for tr, te in FOLDS:
        train, test = np.flatnonzero(g.season.isin(tr)), np.flatnonzero(g.season.isin(te))
        for m, f in (("net", lambda s: network(T, S, Q, Y, train, test, s)), ("tree", lambda s: trees(T, Y, train, test, s))):
            p = np.mean([f(s) for s in range(SEEDS)], 0)
            out.loc[test, [f"{m}_margin", f"{m}_total"]] = p
        print(lg, lag, te, {f"{m}_{k}": round(float(np.sqrt(np.mean((out.loc[test, f"{m}_{k}"] - Y[test, i]) ** 2))), 3) for m in ("net", "tree", "old", "fused") for i, k in enumerate(("margin", "total"))}, flush=True)
    out.to_pickle(CACHE / f"deep_{lg}_{lag}.pkl")


dec = lambda a: np.where(a > 0, a / 100, 100 / np.abs(a)) + 1
MODELS = ("net", "tree", "old", "fused")


def judge():
    res = []
    for lg in BOX:
        for when, lag in (("open", 1), ("close", 0)):
            d = pd.read_pickle(CACHE / f"deep_{lg}_{lag}.pkl")
            for i, k in enumerate(("margin", "total")):
                L = f"{k}_{when}"
                x = d[d[[L, f"{L}_up", f"{L}_down", f"{k}_mid", f"net_{k}"]].notna().all(axis=1)].copy()
                X, r = np.stack([x[f"{m}_{k}"] - x[L] for m in MODELS], 1), (x[k] - x[L]).to_numpy()
                def blend(fit, use):
                    a, b, mu, sd = X[fit], r[fit], X[fit].mean(0), X[fit].std(0)
                    A = (a - mu) / sd
                    w = np.linalg.solve(A.T @ A + 100 * np.eye(len(MODELS)), A.T @ (b - b.mean()))
                    return (X[use] - mu) / sd @ w + b.mean(), float(np.std(b)), w
                def score(p, sd, use):
                    y = x[use]
                    up, u, dn, res_, L_ = p > 0, dec(y[f"{L}_up"]), dec(y[f"{L}_down"]), r[use], y[L]
                    pay = np.where(up, u, dn)
                    bet = norm.cdf(np.abs(p) / sd) * pay - 1 > .02
                    won = np.where(up, res_, -res_)
                    units = np.where(won == 0, 0, np.where(won > 0, pay - 1, -1.0))[bet]
                    s = np.where(up, 1, -1)
                    worth = (norm.cdf(s * (y[f"{k}_mid"] - L_) / daily.SD[lg][i]) * pay - 1)[bet]
                    e = lambda v: [round(100 * float(v.mean()), 2), round(100 * float(1.96 * v.std() / np.sqrt(len(v))), 2)] if len(v) > 1 else None
                    return {"games": int(use.sum()), "explained": round(100 * float(1 - np.sum((res_ - p) ** 2) / np.sum(res_ ** 2)), 2), "bets": int(bet.sum()), "roi": e(units), "worth": e(worth) if when == "open" else None}
                S_ = {y: (x.season == y).to_numpy() for y in (2024, 2025)}
                old, new = S_[2024] | S_[2025], (x.season >= 2026).to_numpy()
                (pa, sa, _), (pb, sb, _) = blend(S_[2024], S_[2025]), blend(S_[2025], S_[2024])
                a, b = score(pa, sa, S_[2025]), score(pb, sb, S_[2024])
                pn, sn, w = blend(old, new)
                res.append({"league": lg, "market": k, "line": when, "weights": dict(zip(MODELS, w.round(2).tolist())), "fit24_on25": a, "fit25_on24": b, "check": score(pn, sn, new)})
                print(json.dumps(res[-1]), flush=True)
    json.dump(res, open("research/deep.json", "w"), indent=1)


if __name__ == "__main__":
    judge() if sys.argv[1] == "judge" else predict(sys.argv[2], int(sys.argv[3]))
