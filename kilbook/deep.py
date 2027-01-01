"""The deep model: a transformer and boosted trees that read every player's box scores (docs/RESEARCH.md, sections 15 and 17).

python -m kilbook.deep    predict the next two days of college basketball into data/deep.json (needs requirements-deep.txt)
"""
import json
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import daily, espn
from .data import CACHE
from .learn import low
from .ledger import settle, when
from .ratings import Filter

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "kilbook" / "state"
BOX = {"nba": "nba", "ncaab": "mens_college_basketball", "wcbb": "womens_college_basketball"}
URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_{}_player_boxscores/player_box_{}.parquet"
G, P, GF, PF = 10, 10, 19, 12  # games and players read per team, numbers per game and player


STAT = {"field_goals_made": "fgm", "field_goals_attempted": "fga", "three_point_field_goals_made": "tpm", "three_point_field_goals_attempted": "tpa", "free_throws_made": "ftm", "free_throws_attempted": "fta",
        "offensive_rebounds": "orb", "defensive_rebounds": "drb", "assists": "ast", "steals": "stl", "blocks": "blk", "turnovers": "tov", "fouls": "pf", "points": "pts"}


def boxes(lg, years=range(2023, 2028)):
    """{game id: {team id: (team totals, [(player, minutes, started, stats)])}}"""
    out, cols = {}, list(STAT)
    for y in years:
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
        if r[kind] != r[kind]:  # not played yet
            return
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


def build(g, box, K, lag):
    """Everything known before each game: table T, past games S (n, 2, G, GF), likely players Q (n, 2, P, PF).
    g: games in order of day, unplayed ones with an empty margin. K: {(margin or total, with old lines?): the Kalman ratings' predictions}."""
    rows, n = g.to_dict("records"), len(g)
    S, Q, T = np.zeros((n, 2, G, GF), np.float32), np.zeros((n, 2, P, PF), np.float32), []
    teams, career = {}, {}
    season, j = None, 0

    def learn(r, k):
        if r["margin"] != r["margin"]:
            return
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
    return pd.DataFrame(T), S, Q


def make_net(width):
    import torch
    from torch import nn
    D = 48

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.g, self.p, self.kind, self.place = nn.Linear(GF, D), nn.Linear(PF, D), nn.Embedding(4, D), nn.Embedding(max(G, P), D)
            self.cls = nn.Parameter(torch.zeros(1, 1, D))
            layer = nn.TransformerEncoderLayer(D, 4, 96, .2, batch_first=True, norm_first=True)
            self.body = nn.TransformerEncoder(layer, 2, enable_nested_tensor=False)
            self.head = nn.Sequential(nn.Linear(D + width, 96), nn.GELU(), nn.Dropout(.3), nn.Linear(96, 2))

        def forward(self, x, a, b, am, bm):
            tok = [self.cls.expand(len(x), -1, -1)]
            for h in (0, 1):
                tok += [self.g(a[:, h]) + self.kind.weight[h] + self.place.weight[:G], self.p(b[:, h]) + self.kind.weight[2 + h] + self.place.weight[:P]]
            mask = torch.cat([torch.zeros(len(x), 1, dtype=torch.bool), am[:, 0], bm[:, 0], am[:, 1], bm[:, 1]], 1)
            return self.head(torch.cat([self.body(torch.cat(tok, 1), src_key_padding_mask=mask)[:, 0], x], 1))

    return Net()


def scales(T, S, Q, Y):
    """How to put every input on the same footing, from the training games alone."""
    on = lambda A: A[A[..., -1] > 0]
    return {"mu": np.nanmean(T, 0), "sd": np.nanstd(T, 0) + 1e-6, "ym": Y.mean(0), "ys": Y.std(0), "s": (on(S).mean(0), on(S).std(0) + 1e-6), "q": (on(Q).mean(0), on(Q).std(0) + 1e-6)}


def tensors(z, T, S, Q):
    import torch
    def seq(A, m):
        B = np.clip((A - m[0]) / m[1], -5, 5)
        B[..., -1] = 0
        return (B * (A[..., -1:] > 0)).astype(np.float32)
    X = np.clip(np.nan_to_num((T - z["mu"]) / z["sd"]), -5, 5).astype(np.float32)
    return [torch.from_numpy(a) for a in (X, seq(S, z["s"]), seq(Q, z["q"]), S[..., -1] == 0, Q[..., -1] == 0)]


def fit_net(T, S, Q, Y, seed):
    """Train one network on these games."""
    import torch
    from torch import nn
    torch.manual_seed(seed)
    torch.set_num_threads(1)
    z = scales(T, S, Q, Y)
    net, data, y = make_net(T.shape[1]), tensors(z, T, S, Q), torch.from_numpy(((Y - z["ym"]) / z["ys"]).astype(np.float32))
    epochs, size = 12, 256
    opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=.05)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, 2e-3, total_steps=epochs * (len(T) // size + 1))
    for _ in range(epochs):
        for k in torch.randperm(len(T)).split(size):
            opt.zero_grad()
            nn.functional.huber_loss(net(*(x[k] for x in data)), y[k], delta=1.5).backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            plan.step()
    return {"scales": z, "weights": net.state_dict()}


def use_net(m, T, S, Q):
    import torch
    net = make_net(T.shape[1])
    net.load_state_dict(m["weights"])
    net.eval()
    data = tensors(m["scales"], T, S, Q)
    with torch.no_grad():
        return np.concatenate([net(*(x[k] for x in data)).numpy() for k in torch.arange(len(T)).split(1024)]) * m["scales"]["ys"] + m["scales"]["ym"]


def fit_tree(T, Y, seed):
    """Two sets of boosted trees, margin and total, as text LightGBM can read back."""
    from lightgbm import LGBMRegressor
    make = lambda: LGBMRegressor(n_estimators=400, learning_rate=.03, num_leaves=12, min_child_samples=100, subsample=.7, subsample_freq=1, colsample_bytree=.5, reg_lambda=10, verbose=-1, n_jobs=1, random_state=seed)
    return [make().fit(T, Y[:, k]).booster_.model_to_string() for k in (0, 1)]


def use_tree(m, T):
    from lightgbm import Booster
    return np.stack([Booster(model_str=x).predict(T) for x in m], 1)


# --- live: a daily job predicts, the loop bets (docs/RESEARCH.md, section 17) ---
CELLS = {"ncaab": ("spread", "total"), "wcbb": ("spread",)}
KIND, MODELS = {"spread": "margin", "total": "total"}, ("net", "tree", "old", "fused")
MORE = .02  # a price has to be worth this much more than it costs
FIRST, EVERY = 2023, 100


def download(lg, season):
    for y in range(FIRST, season + 1):
        p = CACHE / f"pb_{BOX[lg]}_{y}.parquet"
        if y == season or not p.exists():
            CACHE.mkdir(exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(URL.format(BOX[lg], y), headers={"User-Agent": "kilbook"}), timeout=120) as r:
                p.write_bytes(r.read())


def schedule(lg, today):
    """Every game since 2023: saved results, those since from ESPN, and the next two days without scores."""
    old = pd.read_csv(STATE / f"deep_{lg}.csv.gz", dtype={"id": str, "home_team": str, "away_team": str})
    start = date.fromisoformat(old.date.max()[:10]) - timedelta(days=1)
    with ThreadPoolExecutor(4) as ex:
        new = [g for day in ex.map(lambda i: espn.scoreboard(lg, start + timedelta(days=i)), range((today - start).days + 3)) for g in day]
    rows = [{"id": g["id"], "date": g["kickoff"], "season": g["season"], "neutral": g["neutral"], "home_team": str(g["home_id"]), "away_team": str(g["away_id"]),
             "margin": g["home_score"] - g["away_score"] if g["final"] else np.nan, "total": g["home_score"] + g["away_score"] if g["final"] else np.nan}
            for g in new if g["stype"] in (2, 3) and (g["final"] or g["state"] == "pre" and g["status"] not in ("STATUS_CANCELED", "STATUS_POSTPONED"))]
    g = pd.concat([old, pd.DataFrame(rows)], ignore_index=True).drop_duplicates("id", keep="first")
    t = pd.to_datetime(g.date, utc=True, format="ISO8601").dt.tz_convert("America/New_York").dt.tz_localize(None)
    g["day"] = (t.dt.normalize() - pd.Timestamp("2022-01-01")).dt.days
    g["week"], g["dome"], g["home_qb"], g["away_qb"] = g.day // 7, 0, None, None
    return g.sort_values(["day", "id"]).reset_index(drop=True)


def predict(lg, today):
    """{game id: {margin: each model's number, total: ...}} for games today and the next two days."""
    import torch
    g = schedule(lg, today)
    download(lg, int(g.season.max()))
    box = boxes(lg, range(FIRST, int(g.season.max()) + 1))
    par = json.loads((ROOT / "kilbook" / "config.json").read_text())[lg]
    league = daily.Daily(lg, par)  # the live ratings, which also learn from old closing lines
    want = np.flatnonzero(g.margin.isna())
    K = {(k, False): kalman(g, k, par[k]["params"], 1, False) for k in ("margin", "total")}
    rows = g.to_dict("records")
    for k in ("margin", "total"):
        K[k, True] = np.full(len(g), np.nan)
        for i in want:
            K[k, True][i] = league.f[k].predict(rows[i], rows[i]["season"])[0]
    T, S, Q = build(g, box, K, 1)
    T, S, Q = T.to_numpy(float)[want], S[want], Q[want]
    late = g[g.margin.notna() & (g.season == g.season.max()) & (g.day < (today - date(2022, 1, 1)).days - 1)]
    print(lg, len(want), "games to predict;", int((~late.id.isin(box.keys())).sum()), "of", len(late), "past games this season without a box score")
    m = torch.load(STATE / f"deep_{lg}.pt", weights_only=False)
    out = {"net": np.mean([use_net(x, T, S, Q) for x in m["net"]], 0), "tree": np.mean([use_tree(x, T) for x in m["tree"]], 0)}
    out |= {n: np.stack([K[k, l][want] for k in ("margin", "total")], 1) for n, l in (("old", False), ("fused", True))}
    known = [min(s[:, -1].sum() for s in S[i]) >= 1 for i in range(len(want))]  # both teams have played this season
    return {g.id[j]: {k: [round(float(out[n][i, c]), 2) for n in MODELS] for c, k in enumerate(("margin", "total"))} for i, j in enumerate(want) if known[i]}


def lean(z, x, line):
    """How far the result should land from this line, by the frozen regression."""
    return float(sum((v - line - m) / s * w for v, m, s, w in zip(x, z["mu"], z["sd"], z["w"])) + z["b"])


def posted(g, market):
    """(line, home or over price, away or under price) at DraftKings now, from the home side, or None."""
    q = {side: (line, p) for kind, line, side, p in g.get("dk", []) if kind == market}
    if len(q) != 2:
        return None
    a, b = q["over" if market == "total" else "home"], q["under" if market == "total" else "away"]
    return (a[0] if market == "total" else -a[0] + 0.0, a[1], b[1]) if a[0] == b[0] and all(-160 <= p <= 140 for p in (a[1], b[1])) else None


def aim(z, x, q, sd):
    """Section 33: how far the line itself should move by the start, and whether that makes this price worth over 2%."""
    by = lean(z, x, q[0])
    return {"by": round(by, 2), "bet": bool(daily.N.cdf(abs(by) / sd) / daily.prob(q[1] if by > 0 else q[2]) - 1 > MORE)}


def look(games, made, seen, now, margin, log=None):
    """Lock rows for lines posted since the last look. seen: {game and market: was there a line?}, updated in place. log: gets every new line, for the silent test of section 33."""
    out, frozen, moves = [], json.loads((STATE / "deep_stack.json").read_text()), {} if log is None else json.loads((STATE / "deep_move.json").read_text())
    for g in games:
        for market in CELLS.get(g["league"], ()):
            key, q = f"{g['league']}-{g['id']}-{market}", posted(g, market)
            before, seen[key] = seen.get(key), bool(q) or bool(seen.get(key))
            x = made.get(g["league"], {}).get(g["id"])
            if before is not False or not q or not x or when(g["kickoff"]) - now <= margin:
                continue  # only a line that was missing at our last look is new
            z, k = frozen[g["league"]][KIND[market]], KIND[market]
            if log is not None:
                log.append({"id": key, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "league": g["league"], "game": g["id"], "kickoff": g["kickoff"], "market": market, "line": q[0], "up": q[1], "down": q[2], "x": x[k]} | (aim(moves[g["league"]][k], x[k], q, daily.SD[g["league"]][market == "total"]) if g["league"] in moves else {}))
            by = lean(z, x[k], q[0])
            price, up = q[1] if by > 0 else q[2], by > 0
            worth = daily.N.cdf(abs(by) / z["spread"]) / daily.prob(price) - 1
            if worth > MORE:
                out.append({"type": "lock", "id": f"{key}-deep", "rule": "deep", "league": g["league"], "game": g["id"], "kickoff": g["kickoff"], "home": g["home_name"], "away": g["away_name"], "market": market,
                            "side": ("over" if up else "under") if market == "total" else "home" if up else "away", "ours": round(q[0] + by, 1), "vegas": q[0], "gap": round(by, 1), "price": price, "flag": True, "early": True,
                            "book": "DraftKings", "edge": round(worth, 4)})
    live = {f"{g['league']}-{g['id']}" for g in games}
    for key in [k for k in seen if k.rsplit("-", 1)[0] not in live]:
        del seen[key]
    return out


def grade(r, home, away, close):
    """Settled at our number, plus what the bet was worth if the closing line is exactly right, in percent."""
    x = settle(r, home, away, close)
    s = 1 if r["side"] in ("home", "over") else -1
    x["value"] = None if close is None else round(100 * (daily.N.cdf(s * (close - r["vegas"]) / daily.SD[r["league"]][r["market"] == "total"]) / daily.prob(r["price"]) - 1), 2)
    return x


def verdict(picks):
    """The live test's own judge: checked at every 100th graded bet."""
    v = [p["value"] for p in sorted(picks, key=lambda p: (p["kickoff"], p["id"])) if p.get("value") is not None]
    j = len(v) // EVERY
    v = v[:j * EVERY]
    return {"next": (j + 1) * EVERY, "passed": bool(j) and low(v, daily.N.inv_cdf(1 - .01 / (j * (j + 1)))) > 0, "stopped": bool(j) and -low([-x for x in v], 1.96) < 0}


def main():
    today = datetime.now(ZoneInfo("America/New_York")).date()
    path = ROOT / "data" / "deep.json"
    path.write_text(json.dumps({"made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **{lg: predict(lg, today) for lg in CELLS}}, separators=(",", ":")).replace("},", "},\n") + "\n")


if __name__ == "__main__":
    main()
