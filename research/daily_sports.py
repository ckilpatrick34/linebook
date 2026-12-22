"""Test 3 in docs/RESEARCH.md.  usage: daily_sports.py LEAGUE margin|total [score]
Without "score" only old seasons are shown. Settings and flag are frozen to research/daily_{league}_{kind}.json first."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import norm
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
from kilbook import daily
from kilbook.ratings import Filter
from evaluate import record
lg, kind = sys.argv[1], sys.argv[2]
# season label = year it ends (ESPN); sd = spread of results around the line
SPLIT = {"nba": ((2024, 2025), (2026, 2027)), "ncaab": ((2024, 2025), (2026, 2027)), "nhl": ((2024, 2025), (2026, 2027)), "wnba": ((2024, 2025), (2026,)), "mlb": ((2024, 2025), (2026,)), "wcbb": ((2024, 2025), (2026, 2027)), "cbase": ((2024, 2025), (2026,))}[lg]
TEST4 = lg in ("wcbb", "cbase")  # flag chosen on value at the close, and closing totals carry their price
SD = daily.SD[lg][kind == "total"]
ML = lg in daily.MONEYLINE and kind == "margin"
MEAN = daily.MEAN[lg]


def priced(books):
    """Closing total nudged by its price: 6.5 with the over favoured counts as a bit more than 6.5."""
    v = [b["total"] + SD * norm.ppf(daily.fair(b["op"], b["up"])) for b in books if b.get("total", 0) > MEAN / 2 and b.get("op") and b.get("up") and -250 < b["op"] < 250 and -250 < b["up"] < 250]
    return float(np.median(v)) if v else np.nan


dec = lambda a: np.where(a > 0, a / 100, 100 / np.abs(a)) + 1


def load():
    rows = []
    for x in map(json.loads, open(ROOT / f".cache/espn_{lg}.jsonl")):
        if x["stype"] not in (2, 3) or not x["books"] or x["home_score"] is None: continue
        if lg == "cbase":  # ESPN stores college baseball's current moneylines with home and away swapped
            for b in x["books"]: b["hml"], b["aml"] = b.get("aml"), b.get("hml")
        close = daily.consensus(x["books"], lg, kind)
        o, up, down = (daily.prime(x["books"], lg, kind, True) or (0, (np.nan,) * 3))[1]
        rows.append((x["id"], x["date"], x["season"], x["neutral"], x["home_id"], x["away_id"], x["home_sp"] if lg == "mlb" else None, x["away_sp"] if lg == "mlb" else None,
                     x["home_score"] - x["away_score"] if kind == "margin" else x["home_score"] + x["away_score"], close, o, up, down, priced(x["books"]) if TEST4 and kind == "total" else close))
    g = pd.DataFrame(rows, columns="id date season neutral home_team away_team home_qb away_qb y close open up down worth".split()).drop_duplicates("id").astype({"close": float, "worth": float})
    t = pd.to_datetime(g.date, utc=True, format="ISO8601").dt.tz_convert("America/New_York")
    g["day"] = (t.dt.tz_localize(None).dt.normalize() - pd.Timestamp("2022-01-01")).dt.days
    g["week"], g["dome"] = g.day // 7, 0
    g.loc[(g.close - g.open).abs() > SD, ["open"]] = np.nan  # broken quotes
    return g.sort_values(["day", "id"]).reset_index(drop=True)


def run(g, p, lag=1):
    """Pregame predictions; results and lines are learned only `lag` full days after they happen."""
    f, rows, out = Filter(kind, p), g.to_dict("records"), np.full(len(g), np.nan)
    season = week = None; j = i = 0
    while i < len(rows):
        d = rows[i]["day"]
        while j < i and rows[j]["day"] < d - lag:
            r = rows[j]; f.update(r, r["season"], r["close"], p["s_line"]); f.update(r, r["season"], r["y"], p["s_score"]); j += 1
        if rows[i]["season"] != season:
            while j < i:
                r = rows[j]; f.update(r, r["season"], r["close"], p["s_line"]); f.update(r, r["season"], r["y"], p["s_score"]); j += 1
            if season is not None: f.new_season(rows[i]["season"])
            season = rows[i]["season"]
        if rows[i]["week"] != week: f.new_week(); week = rows[i]["week"]
        while i < len(rows) and rows[i]["day"] == d:
            out[i] = f.predict(rows[i], season)[0]; i += 1
    return out


def bets(d, t):
    gap = d.p - d.open; x = d[gap.abs() >= t].copy(); s = np.sign(gap[x.index]); up = s > 0
    r = (x.y if ML else x.y - x.open) * s
    x["units"] = np.where(r == 0, 0.0, np.where(r > 0, dec(np.where(up, x.up, x.down)) - 1, -1.0))
    x["clv"] = s * (x.close - x.open)
    return x


def value(x):
    """Profit per bet if the closing line is exactly right: needs no results, so luck cannot help it."""
    s = np.sign(x.p - x.open)
    win = norm.cdf(s * (x.worth.fillna(x.close) - (0 if ML else x.open)) / SD)
    v = win * dec(np.where(s > 0, x.up, x.down)) - 1
    return {"value": round(100 * float(v.mean()), 2), "value_lo": round(100 * float(v.mean() - 1.96 * v.std() / np.sqrt(max(len(v), 1))), 2)}


def score(x):
    c = x.clv.dropna(); r = record(x)
    return {**r, **value(x), "clv": round(float(c.mean()), 3), "clv_lo": round(float(c.mean() - 1.96 * c.std() / np.sqrt(max(len(c), 1))), 3), "even": round(100 * float((1 / dec(np.where(x.p > x.open, x.up, x.down))).mean()), 1)}


G = load()
DEV = G.season.isin(SPLIT[0])


def trial(p):
    out = run(G[G.season <= SPLIT[0][1]], p); m = DEV[:len(out)].values
    return float(np.nanmean(np.abs(out - G.y.values[:len(out)])[m]))


if __name__ == "__main__":
    path = ROOT / f"research/daily_{lg}_{kind}.json"
    if not path.exists():
        rng = np.random.default_rng(3); f = lambda a, b: float(np.exp(rng.uniform(np.log(a), np.log(b))))
        ps = [dict(s_line=f(.08, .8) * SD, s_score=f(.7, 3) * SD, s_epa=0.0, q_week=(f(.01, .12) * SD) ** 2, q_season=(f(.1, .6) * SD) ** 2, rho=rng.uniform(.4, .95),
                   qb_var=(f(.05, .3) * SD) ** 2, qb_mean=0.0, team_var=(.6 * SD) ** 2, mean=MEAN) for _ in range(40)]
        with ProcessPoolExecutor(3) as ex: e = list(ex.map(trial, ps))
        p = ps[int(np.argmin(e))]
        d = G.assign(p=run(G, p)); d = d[DEV & d.open.notna() & d.close.notna() & d.y.notna()]
        grid = {round(k * SD, 2): score(bets(d, k * SD)) for k in (.05, .08, .11, .14, .17, .2, .25, .3)}
        for t, r in grid.items(): print(f"  {t}: {r}")
        ok = {t: r for t, r in grid.items() if r["w"] + r["l"] + r["p"] >= 200 and r["units"] > 0 and (not TEST4 or r["value"] > 0)}
        flag = max(ok, key=lambda t: ok[t]["value"] * (ok[t]["w"] + ok[t]["l"] + ok[t]["p"]) if TEST4 else ok[t]["units"]) if ok else None
        mae = lambda c: round(float((d[c] - d.y).abs().mean()), 3)
        path.write_text(json.dumps({"params": p, "flag": flag, "old": ok.get(flag), "old_games": len(d), "miss": {c: mae(c) for c in ("p", "open", "close")}}, indent=1) + "\n")
    c = json.loads(path.read_text()); print(lg, kind, "flag", c["flag"], "old", c["old"], c["miss"], c["old_games"])
    if "score" in sys.argv and c["flag"] is not None:
        d = G.assign(p=run(G, c["params"])); d = d[d.season.isin(SPLIT[1]) & d.open.notna() & d.close.notna() & d.y.notna()]
        c["new"], c["new_games"] = score(bets(d, c["flag"])), len(d); path.write_text(json.dumps(c, indent=1) + "\n")
        print("   NEW", len(d), c["new"])
