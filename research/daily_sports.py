"""Test 3 in docs/RESEARCH.md.  usage: daily_sports.py LEAGUE margin|total [score]
Without "score" only old seasons are shown. Settings and flag are frozen to research/daily_{league}_{kind}.json first."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import norm
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
from kilbook.ratings import Filter
from evaluate import record
lg, kind = sys.argv[1], sys.argv[2]
# season label = year it ends (ESPN); sd = spread of results around the line
SPLIT = {"nba": ((2024, 2025), (2026, 2027)), "ncaab": ((2024, 2025), (2026, 2027)), "nhl": ((2024, 2025), (2026, 2027)), "wnba": ((2024, 2025), (2026,)), "mlb": ((2024, 2025), (2026,))}[lg]
SD = {"nba": (13, 18), "ncaab": (11, 17), "wnba": (12, 16), "nhl": (2.5, 2.3), "mlb": (4.3, 4.4)}[lg][kind == "total"]
ML = lg in ("nhl", "mlb") and kind == "margin"
MEAN = {"nba": 225, "ncaab": 143, "wnba": 163, "nhl": 6.1, "mlb": 8.7}[lg]
dec = lambda a: np.where(a > 0, a / 100, 100 / np.abs(a)) + 1


def implied(h, a):
    """Expected home margin behind a two-way moneyline."""
    ph, pa = 1 / dec(h), 1 / dec(a)
    return norm.ppf(ph / (ph + pa)) * SD


def load():
    rows = []
    for x in map(json.loads, open(ROOT / f".cache/espn_{lg}.jsonl")):
        if x["stype"] not in (2, 3) or not x["books"] or x["home_score"] is None: continue
        b = pd.DataFrame(x["books"]); med = lambda c: b[c].median() if c in b else np.nan
        if ML: close = float(implied(b.hml, b.aml).median()) if {"hml", "aml"} <= set(b) else np.nan
        else: close = -med("spread") if kind == "margin" else med("total")
        need = ("o_hml", "o_aml") if ML else ("o_spread", "o_hs", "o_as") if kind == "margin" else ("o_total", "o_op", "o_up")
        prime = sorted((k for k in x["books"] if all(k.get(c) for c in need)), key=lambda k: (k["book"] != "DraftKings", k["book"].upper() != "ESPN BET"))
        o, up, down = np.nan, np.nan, np.nan
        if prime:
            k = prime[0]
            if ML: o, up, down = float(implied(np.float64(k["o_hml"]), np.float64(k["o_aml"]))), k["o_hml"], k["o_aml"]
            elif kind == "margin": o, up, down = -k["o_spread"], k["o_hs"], k["o_as"]
            else: o, up, down = k["o_total"], k["o_op"], k["o_up"]
        rows.append((x["id"], x["date"], x["season"], x["neutral"], x["home_id"], x["away_id"], x["home_sp"] if lg == "mlb" else None, x["away_sp"] if lg == "mlb" else None,
                     x["home_score"] - x["away_score"] if kind == "margin" else x["home_score"] + x["away_score"], close, o, up, down))
    g = pd.DataFrame(rows, columns="id date season neutral home_team away_team home_qb away_qb y close open up down".split()).drop_duplicates("id")
    t = pd.to_datetime(g.date, utc=True, format="ISO8601").dt.tz_convert("America/New_York")
    g["day"] = (t.dt.tz_localize(None).dt.normalize() - pd.Timestamp("2022-01-01")).dt.days
    g["week"], g["dome"] = g.day // 7, 0
    g.loc[(g.close - g.open).abs() > SD, ["open"]] = np.nan  # broken quotes
    if not ML: g.loc[~(g.up.between(-160, 140) & g.down.between(-160, 140)), "open"] = np.nan  # alternate lines, not the main one
    if kind == "total": g.loc[g.close < .5 * MEAN, "close"] = np.nan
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


def score(x):
    c = x.clv.dropna(); r = record(x)
    return {**r, "clv": round(float(c.mean()), 3), "clv_lo": round(float(c.mean() - 1.96 * c.std() / np.sqrt(max(len(c), 1))), 3), "even": round(100 * float((1 / dec(np.where(x.p > x.open, x.up, x.down))).mean()), 1)}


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
        ok = {t: r for t, r in grid.items() if r["w"] + r["l"] + r["p"] >= 200 and r["units"] > 0}
        flag = max(ok, key=lambda t: ok[t]["units"]) if ok else None
        mae = lambda c: round(float((d[c] - d.y).abs().mean()), 3)
        path.write_text(json.dumps({"params": p, "flag": flag, "old": ok.get(flag), "old_games": len(d), "miss": {c: mae(c) for c in ("p", "open", "close")}}, indent=1) + "\n")
    c = json.loads(path.read_text()); print(lg, kind, "flag", c["flag"], "old", c["old"], c["miss"], c["old_games"])
    if "score" in sys.argv and c["flag"] is not None:
        d = G.assign(p=run(G, c["params"])); d = d[d.season.isin(SPLIT[1]) & d.open.notna() & d.close.notna() & d.y.notna()]
        c["new"], c["new_games"] = score(bets(d, c["flag"])), len(d); path.write_text(json.dumps(c, indent=1) + "\n")
        print("   NEW", len(d), c["new"])
