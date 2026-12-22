"""Test 4 in docs/RESEARCH.md, soccer.  usage: soccer.py [score]   Settings are frozen to research/soccer_*.json before new games are scored."""
import json, pickle, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import brentq, least_squares
from scipy.special import gammaln
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
from kilbook.ratings import Filter
from evaluate import record
LEAGUES = "epl champ league1 laliga bundesliga seriea ligue1 eredivisie portugal turkey mls ligamx brazil".split()
SPLIT = "2025-07-01"
SD = {"margin": 1.7, "total": 1.65}
K = np.arange(13); LF = gammaln(K + 1)
dec = lambda a: np.where(np.asarray(a) > 0, np.asarray(a) / 100, 100 / np.abs(np.asarray(a, float))) + 1


def chances(lh, la):
    """Score table for expected goals lh, la (arrays): game x home goals x away goals."""
    lh, la = np.atleast_1d(lh)[:, None], np.atleast_1d(la)[:, None]
    h, a = np.exp(K * np.log(lh) - lh - LF), np.exp(K * np.log(la) - la - LF)
    t = h[:, :, None] * a[:, None, :]
    return t / t.sum((1, 2), keepdims=True)


D, S = K[:, None] - K[None, :], K[:, None] + K[None, :]
result = lambda t: ((t * (D > 0)).sum((1, 2)), (t * (D < 0)).sum((1, 2)))
sides = lambda t, line: ((t * (S > np.asarray(line)[:, None, None])).sum((1, 2)), (t * (S < np.asarray(line)[:, None, None])).sum((1, 2)))  # over, under


def fair(prices):
    """Chances behind a full set of prices, removing the cut by the power method (longshots carry more of it)."""
    q = 1 / dec(prices)
    return q ** brentq(lambda k: (q ** k).sum() - 1, .3, 4)


def closing(books):
    """Expected home and away goals that best explain the middle of every book's closing prices."""
    r, o = [], []
    for b in books:
        if all(b.get(k) for k in ("hml", "aml", "dml")): r.append(fair([b["hml"], b["dml"], b["aml"]]))
        if b.get("op") and b.get("up") and b.get("total", 0) % 1 == .5: o.append((b["total"], fair([b["op"], b["up"]])[0]))
    if not r or not o: return np.nan, np.nan
    ph, _, pa = np.median(r, 0); line = max({l for l, _ in o}, key=[l for l, _ in o].count); po = np.median([p for l, p in o if l == line])
    def miss(x):
        t = chances(*np.exp(x)); h, a = result(t); return [h[0] - ph, a[0] - pa, sides(t, [line])[0][0] - po]
    return tuple(np.exp(least_squares(miss, np.log([1.5, 1.2]), bounds=(-3, 2)).x))


def one(x):
    lh, la = closing(x["books"])
    open_ = {}
    for b in sorted(x["books"], key=lambda b: (b["book"] != "DraftKings", b["book"].upper() != "ESPN BET")):
        if "ml" not in open_ and b.get("o_hml") and b.get("o_aml") and .5 < sum(1 / dec([b["o_hml"], b["o_aml"]])) < 1.05: open_["ml"] = (b["o_hml"], b["o_aml"])
        if "tot" not in open_ and b.get("o_op") and b.get("o_up") and b.get("o_total", 0) >= .5 and b["o_total"] % .5 == 0 and 1 < sum(1 / dec([b["o_op"], b["o_up"]])) < 1.2: open_["tot"] = (b["o_total"], b["o_op"], b["o_up"])
    return x["id"], x["date"], x["season"], x["neutral"], x["home_id"], x["away_id"], x["home_score"], x["away_score"], lh, la, *open_.get("ml", (np.nan,) * 2), *open_.get("tot", (np.nan,) * 3)


def load():
    cache = ROOT / ".cache/soccer.pkl"
    if cache.exists(): return pickle.loads(cache.read_bytes())
    out = []
    with ProcessPoolExecutor(4) as ex:
        for lg in LEAGUES:
            rows = {x["id"]: x for x in map(json.loads, open(ROOT / f".cache/espn_{lg}.jsonl"))}.values()
            rows = [x for x in rows if x["books"] and x["home_score"] is not None]
            g = pd.DataFrame(list(ex.map(one, rows, chunksize=50)), columns="id date season neutral home_team away_team hs as_ lh la oh oa line over under".split()); g["league"] = lg; out.append(g)
    g = pd.concat(out); t = pd.to_datetime(g.date, utc=True, format="ISO8601").dt.tz_localize(None).dt.normalize()
    g["when"], g["day"] = t, (t - pd.Timestamp("2022-01-01")).dt.days; g["week"], g["dome"], g["home_qb"], g["away_qb"] = g.day // 7, 0, None, None
    g = g.sort_values(["league", "day", "id"]).reset_index(drop=True); cache.write_bytes(pickle.dumps(g)); return g


def run(g, kind, p, lag=1):
    """Pregame expected goal difference (margin) or total, league by league. Results are learned a full day late."""
    out = np.full(len(g), np.nan); up = kind == "margin"
    for _, x in g.groupby("league", sort=False):
        f = Filter(kind, p); f.x[0], f.P[0, 0] = (.3, .02) if up else (p["mean"], .05)
        rows, at, j = list(zip(x.index, x.to_dict("records"))), None, 0
        def learn(r):
            f.update(r, r["season"], r["lh"] - r["la"] if up else r["lh"] + r["la"], p["s_line"]); f.update(r, r["season"], r["hs"] - r["as_"] if up else r["hs"] + r["as_"], p["s_score"])
        for i, (ix, r) in enumerate(rows):
            while j < i and (rows[j][1]["day"] < r["day"] - lag or rows[j][1]["season"] != r["season"]): learn(rows[j][1]); j += 1
            if at and at[0] != r["season"]: f.new_season(r["season"])
            if not at or at[1] != r["week"]: f.new_week()
            at = r["season"], r["week"]; out[ix] = f.predict(r, r["season"])[0]
    return out


def goals(m, t):
    t = np.maximum(t, abs(m) + .3); return (t + m) / 2, (t - m) / 2


def bets(d, market):
    """Best side of each game at the opening price: our edge, what the close says it is worth, and what it paid."""
    ours, close = chances(*goals(d.m.values, d.t.values)), chances(d.lh.values, d.la.values)
    if market == "result":
        prices, w = dec(d[["oh", "oa"]].values), (d.hs - d.as_).values
        p, c, push, won = np.c_[result(ours)], np.c_[result(close)], np.zeros((len(d), 2)), np.c_[w > 0, w < 0]
        ok = (np.abs(c - 1 / prices) < .25).all(1)
    else:
        prices, w = dec(d[["over", "under"]].values), (d.hs + d.as_ - d.line).values
        p, c = np.c_[sides(ours, d.line.values)], np.c_[sides(close, d.line.values)]; push, pc = (1 - p.sum(1))[:, None], (1 - c.sum(1))[:, None]
        won, ok = np.c_[w > 0, w < 0], (np.abs(c + pc / 2 - 1 / prices) < .25).all(1)
        p, c = p + push / prices, c + pc / prices  # a push returns the stake
    edge, value = p * prices - 1, c * prices - 1; s = edge.argmax(1); i = np.arange(len(d))
    units = np.where((w == 0) & (market == "total"), 0., np.where(won[i, s], prices[i, s] - 1, -1.))
    return d.assign(edge=edge[i, s], value=value[i, s], units=units, y=0, line_=0)[ok]


def score(x):
    n, u, v = len(x), x.units, x.value
    r = {"w": int((u > 0).sum()), "l": int((u < 0).sum()), "p": int((u == 0).sum()), "units": round(float(u.sum()), 1), "roi": round(100 * float(u.mean()), 1), "value": round(100 * float(v.mean()), 2)}
    return {**r, "roi_se": round(100 * float(u.std() / n ** .5), 1), "value_lo": round(100 * float(v.mean() - 1.96 * v.std() / n ** .5), 2)}


def trial(a):
    kind, p, g = a; o = run(g, kind, p); y = g.hs - g.as_ if kind == "margin" else g.hs + g.as_
    return float(np.nanmean(((o - y) ** 2)[g.when >= "2023-07-01"]))


if __name__ == "__main__":
    G = load(); old = G[G.when < SPLIT].reset_index(drop=True); print(len(G), "games;", G.groupby("league").size().to_dict()); print("with openers", G.oh.notna().sum(), G.line.notna().sum(), "with close", G.lh.notna().sum())
    path = ROOT / "research/soccer_params.json"
    if not path.exists():
        rng = np.random.default_rng(3); f = lambda a, b: float(np.exp(rng.uniform(np.log(a), np.log(b)))); best = {}
        for kind in SD:
            sd = SD[kind]; ps = [dict(s_line=f(.08, .8) * sd, s_score=f(.7, 3) * sd, s_epa=0.0, q_week=(f(.01, .12) * sd) ** 2, q_season=(f(.1, .6) * sd) ** 2, rho=rng.uniform(.4, .95), qb_var=1., qb_mean=0., team_var=(.6 * sd) ** 2, mean=2.7) for _ in range(40)]
            with ProcessPoolExecutor(4) as ex: e = list(ex.map(trial, [(kind, p, old) for p in ps]))
            best[kind] = ps[int(np.argmin(e))]; y = old.hs - old.as_ if kind == "margin" else old.hs + old.as_; q = old.when >= "2023-07-01"
            print(kind, "error ours", round(min(e), 3), "close", round(float((((old.lh - old.la if kind == "margin" else old.lh + old.la) - y) ** 2)[q].mean()), 3))
        path.write_text(json.dumps(best, indent=1) + "\n")
    P = json.loads(path.read_text()); G["m"], G["t"] = run(G, "margin", P["margin"]), run(G, "total", P["total"])
    for market, need in (("result", ["oh", "lh"]), ("total", ["line", "lh"])):
        out = ROOT / f"research/soccer_{market}.json"; x = bets(G.dropna(subset=need + ["m", "t"]).reset_index(drop=True), market); a, b = x[x.when < SPLIT], x[x.when >= SPLIT]
        if not out.exists():
            grid = {t: score(a[a.edge >= t]) for t in (.02, .04, .06, .08, .1, .15, .2, .3) if (a.edge >= t).sum() >= 200}
            for t, r in grid.items(): print("  ", market, t, r)
            ok = {t: r for t, r in grid.items() if r["value"] > 0 and r["roi"] > 0}
            flag = max(ok, key=lambda t: ok[t]["value"] * (ok[t]["w"] + ok[t]["l"] + ok[t]["p"])) if ok else None
            out.write_text(json.dumps({"flag": flag, "old": ok.get(flag)}, indent=1) + "\n")
        c = json.loads(out.read_text()); print(market, "flag", c["flag"], c["old"])
        if "score" in sys.argv and c["flag"] and "new" not in c:
            c["new"] = score(b[b.edge >= c["flag"]]); out.write_text(json.dumps(c, indent=1) + "\n"); print("   NEW", len(b), c["new"])
