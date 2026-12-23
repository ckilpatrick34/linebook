"""Section 14: choose the winner model's settings on old seasons, then score it once on new ones.

python -m research.winner choose LEAGUE    python -m research.winner score LEAGUE    python -m research.winner snapshot LEAGUE
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

import numpy as np

from kilbook import college, daily, data
from kilbook.winners import SETTINGS, STATE, Winners, fit, snapshot

SPLIT = {"nba": ((2024, 2025), (2026, 2027)), "ncaab": ((2024, 2025), (2026, 2027)), "wcbb": ((2024, 2025), (2026, 2027)), "nhl": ((2024, 2025), (2026, 2027)),
         "mlb": ((2024, 2025), (2026, 2026)), "wnba": ((2024, 2025), (2026, 2026)), "nfl": ((2010, 2019), (2020, 2026)), "cfb": ((2012, 2019), (2020, 2026))}
CONFIG = json.loads((Path(__file__).resolve().parent.parent / "kilbook" / "config.json").read_text())
SPREAD = {"nfl": 13.5, "cfb": 16}  # to read a win chance off a football spread
nan = lambda v: None if v is None or v != v else v


def load(lg):
    """Finished games, with the closing market alongside for scoring only: fav = home win chance, ml = (home, away) prices."""
    out = []
    if lg in ("nfl", "cfb"):
        g = data.load() if lg == "nfl" else college.load()
        for r in g[g.result.notna()].to_dict("records"):
            s, ml = nan(r["spread_line"]), (nan(r.get("home_moneyline")), nan(r.get("away_moneyline")))
            out.append({"day": r["gameday"], "season": r["season"], "neutral": r["neutral"], "margin": r["result"], "epa_margin": nan(r["epa_margin"]),
                        **{k: r[k] for k in ("home_team", "away_team")}, "home_qb": nan(r["home_qb"]), "away_qb": nan(r["away_qb"]),
                        "fav": daily.fair(*ml) if all(ml) else None if s is None else daily.N.cdf(s / SPREAD[lg]), "ml": ml if all(ml) else None})
        return out
    for l in open(data.CACHE / f"espn_{lg}.jsonl"):
        r = json.loads(l)
        if r["stype"] not in (2, 3) or r["home_score"] is None:
            continue
        ml = [(b["hml"], b["aml"]) for b in sorted(r["books"], key=lambda b: b["book"] != "DraftKings") if b.get("hml") and b.get("aml")]
        day = datetime.strptime(r["date"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/New_York")).date().isoformat()
        out.append({"day": day, "season": r["season"], "neutral": r["neutral"], "margin": r["home_score"] - r["away_score"], "home_team": r["home_id"], "away_team": r["away_id"],
                    "home_qb": r["home_sp"] if lg == "mlb" else None, "away_qb": r["away_sp"] if lg == "mlb" else None,
                    "fav": median(daily.fair(*x) for x in ml) if ml else None, "ml": ml[0] if ml else None})
    return out


sig = lambda z: 1 / (1 + np.exp(-z))
loss = lambda p, y: float(-np.mean(y * np.log(np.clip(p, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-6, 1))))


def frame(rows, params, years):
    rows, X = Winners(params).run(rows)
    keep = [i for i, r in enumerate(rows) if years[0] <= r["season"] <= years[1] and r["margin"]]
    return [rows[i] for i in keep], X[keep], np.array([float(rows[i]["margin"] > 0) for i in keep])


def choose(lg):
    old, _ = SPLIT[lg]
    rows = [r for r in load(lg) if r["season"] <= old[1]]
    p = {**CONFIG.get(lg, CONFIG["ncaab"])["margin"]["params"]}
    p.pop("s_line"), p.pop("mean", None)
    sd = float(np.std([r["margin"] for r in rows]))
    p.update(s_score=sd, cap=2 * sd)
    def score(q):
        _, X, y = frame(rows, q, old)
        return loss(sig(X @ fit(X, y)), y)
    best = score(p)
    grid = [("s_score", (.6, .8, 1.3)), ("q_week", (.03, .1, .3, 3)), ("q_season", (.3, .6, 1.7)), ("rho", (.8, 1.2)), ("cap", (.6, 1.5))]
    if lg in ("nfl", "mlb"):
        grid.append(("qb_var", (.3, 3)))
    if lg == "nfl":
        grid.append(("s_epa", (.6, 1.5)))
    for k, steps in grid:
        for s in [{**p, k: min(p[k] * m, 1) if k == "rho" else p[k] * m} for m in steps]:
            if (v := score(s)) < best:
                best, p = v, s
    print(lg, "old-season log loss %.4f" % best, {k: round(v, 3) for k, v in p.items()}, flush=True)
    return {k: round(v, 4) for k, v in p.items()}


def score(lg, params):
    old, new = SPLIT[lg]
    rows = load(lg)
    _, Xo, yo = frame(rows, params, old)
    w = fit(Xo, yo)
    rows, X, y = frame(rows, params, new)
    p = sig(X @ w)
    right = (p > .5) == (y > .5)
    rng = np.random.default_rng(0)
    def ci(v):
        b = [v[rng.integers(len(v), size=len(v))].mean() for _ in range(2000)]
        return [round(100 * float(x), 1) for x in np.percentile(b, [2.5, 97.5])]
    m = np.array([r["fav"] is not None and r["fav"] != .5 for r in rows])
    f = np.array([r["fav"] or .5 for r in rows])
    fr = (f > .5) == (y > .5)
    out = {"league": lg, "seasons": list(new), "games": len(y), "right": round(100 * right.mean(), 1), "range": ci(right * 1.0), "home": round(100 * y.mean(), 1), "over_home": ci(right * 1.0 - y), "loss": round(loss(p, y), 4),
           "vs": {"games": int(m.sum()), "us": round(100 * right[m].mean(), 1), "favorite": round(100 * fr[m].mean(), 1), "gap": ci((right * 1.0 - fr)[m]), "our_loss": round(loss(p[m], y[m]), 4), "their_loss": round(loss(f[m], y[m]), 4)}}
    c = np.maximum(p, 1 - p)
    out["calibration"] = [{"said": round(100 * c[k].mean(), 1), "won": round(100 * right[k].mean(), 1), "games": int(k.sum())} for a, b in ((.5, .6), (.6, .7), (.7, .8), (.8, 1.01)) if (k := (c >= a) & (c < b)).sum() >= 20]
    for name, need in (("every", 0), ("value", 1.05)):
        u = []
        for r, q, h in zip(rows, p, y):
            if r["ml"]:
                pays = [1 + (100 / -x if x < 0 else x / 100) for x in r["ml"]]
                for side, ch, won in ((0, q, h), (1, 1 - q, 1 - h)):
                    if (ch > .5 if not need else ch * pays[side] > need):
                        u.append(pays[side] * won - 1)
        out[name] = {"bets": len(u), "roi": round(100 * float(np.mean(u)), 1), "range": ci(np.array(u))} if u else None
    return out


if __name__ == "__main__":
    lg = sys.argv[2]
    part = data.CACHE / f"winner_{lg}.json"
    if sys.argv[1] == "choose":
        part.write_text(json.dumps(choose(lg)))
    elif sys.argv[1] == "snapshot":  # the live loop adds every result after this day
        through = daily.restore(STATE / f"{lg}_margin.npz", "margin", CONFIG[lg]["margin"]["params"])[1]["through"]
        w = Winners(json.loads(SETTINGS.read_text())[lg])
        w.run([r for r in load(lg) if r["day"] <= through])
        snapshot(w, STATE / f"{lg}_winner.npz")
        print(lg, through, len(w.y), "games")
    else:
        print(json.dumps(score(lg, json.loads(part.read_text()))), flush=True)
