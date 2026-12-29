"""Who wins? A model that never sees a price: ratings from results alone, turned into a win chance (docs/RESEARCH.md, section 14)."""
import json
import math
from datetime import date
from pathlib import Path

import numpy as np

from . import daily
from .ledger import settle, when
from .ratings import Filter

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "kilbook" / "state"
SETTINGS = ROOT / "kilbook" / "winners.json"
EPOCH = date(2022, 1, 1)


def ordinal(day):
    return (date.fromisoformat(day) - EPOCH).days


def fit(X, y, ridge=1.0):
    """Logistic regression by Newton's method; the first column is the constant and is not shrunk."""
    w, R = np.zeros(X.shape[1]), ridge * np.eye(X.shape[1])
    R[0, 0] = 0
    for _ in range(25):
        p = 1 / (1 + np.exp(-X @ w))
        w += np.linalg.solve(X.T @ (X * (p * (1 - p))[:, None]) + R, X.T @ (y - p) - R @ w)
    return w


class Winners:
    """rows: dicts with day, season, home_team, away_team, home_qb, away_qb (starters, or None), neutral, margin, epa_margin (or None)."""

    def __init__(self, params):
        self.p, self.f = params, Filter("margin", params)
        self.season = self.week = self.first = None
        self.played, self.X, self.y = {}, [], []

    def advance(self, season, day):
        if self.season is not None and season != self.season:
            self.f.new_season(season)
            self.played = {}
        self.first = self.first or season
        week = ordinal(day) // 7
        if week != self.week:
            self.f.new_week()
        self.season, self.week = season, week

    def inputs(self, r):
        m, v = self.f.predict(r, r["season"])
        d = ordinal(r["day"])
        rest = [min(d - self.played.get(r[f"{s}_team"], d - 7), 7) for s in ("home", "away")]
        return [1.0, float(m / np.sqrt(v + self.p["s_score"] ** 2)), (rest[0] - rest[1]) / 7, float(rest[0] <= 1) - float(rest[1] <= 1)]

    def day(self, rows):
        """Learn from one day's finished games. Every game is predicted before any of them is learned from."""
        self.advance(rows[0]["season"], rows[0]["day"])
        xs = [self.inputs(r) for r in rows]
        for r, x in zip(rows, xs):
            if r["margin"] and r["season"] != self.first:  # ratings are still blank in the first season, and a tie has no winner
                self.X.append(x)
                self.y.append(float(r["margin"] > 0))
            cap = self.p["cap"]
            self.f.update(r, r["season"], max(-cap, min(cap, r["margin"])), self.p["s_score"])
            if self.p.get("s_epa") and r.get("epa_margin") is not None:
                self.f.update(r, r["season"], r["epa_margin"], self.p["s_epa"])
            self.played[r["home_team"]] = self.played[r["away_team"]] = ordinal(r["day"])
        return xs

    def run(self, rows):
        rows, out, i = sorted(rows, key=lambda r: r["day"]), [], 0
        while i < len(rows):
            j = next((k for k in range(i, len(rows)) if rows[k]["day"] != rows[i]["day"]), len(rows))
            out += self.day(rows[i:j])
            i = j
        return rows, np.array(out)

    def train(self):
        self.w = fit(np.array(self.X), np.array(self.y))
        return self

    def chance(self, r):
        """Home win chance, or None if a team is new to us."""
        if any(("t", r[f"{s}_team"]) not in self.f.ix for s in ("home", "away")):
            return None
        return float(1 / (1 + np.exp(-np.dot(self.inputs(r), self.w))))


def football(games, name):
    """The model for a football league, rebuilt from every finished game. games: the table ratings.run uses."""
    ok = lambda v: None if v is None or v != v else v
    rows = [{"day": r["gameday"], "season": r["season"], "margin": r["result"], **{k: ok(r[k]) for k in ("home_team", "away_team", "home_qb", "away_qb", "neutral", "epa_margin")}}
            for r in games[games.result.notna()].to_dict("records")]
    w = Winners(json.loads(SETTINGS.read_text())[name])
    w.run(rows)
    return w.train()


def snapshot(w, path):
    daily.save(path, w.f, season=w.season, week=w.week, played=w.played, X=np.round(w.X, 3).tolist(), y=w.y)


def resume(name, done, path=None):
    """The model for a sport that plays daily: a saved snapshot plus every result recorded since (daily.Daily.done)."""
    w = Winners(json.loads(SETTINGS.read_text())[name])
    w.f, m = daily.restore(path or STATE / f"{name}_winner.npz", "margin", w.p)
    w.first = -1
    w.season, w.week, w.played, w.X, w.y = m["season"], m["week"], m["played"], m["X"], m["y"]
    w.run([{**r, "margin": r["home_score"] - r["away_score"]} for r in done])
    return w.train()


def pick(row, w):
    """Retain the home probability for scoring alongside the rounded winner percent."""
    c = w.chance(row) if row else None
    if c is None or not math.isfinite(c) or not 0 < c < 1:
        return None
    return {"side": "home" if c >= .5 else "away", "chance": round(100 * max(c, 1 - c), 1),
            "home_probability": float(c)}


def vegas(g):
    """(home price, away price) on the moneyline at DraftKings, if posted."""
    p = {side: x for kind, _, side, x in g.get("dk", []) if kind == "moneyline"}
    return (p["home"], p["away"]) if len(p) == 2 else None


def to_lock(games, picks, locked, now, window, margin):
    """One ledger row per game about to start. The price and the favorite are written down for comparison; the model never sees them."""
    out = []
    for g in games:
        pid, x = f"{g['league']}-{g['id']}-winner", picks.get((g["league"], g["id"]))
        if x and pid not in locked and not g["tbd"] and margin < when(g["kickoff"]) - now <= window:
            source = g.get("winner_source")
            quote = dict(source or {"reason": "no_snapshot"})
            if source and when(source["received_at"]) > now:
                quote["reason"] = "late_receipt"
            ml = None if source and quote["reason"] else vegas(g)
            if ml and source:
                quote.update(home=ml[0], away=ml[1])
            elif source and not quote["reason"]:
                quote["reason"] = "invalid_price"
            # Legacy calls have only a rounded percentage. Never reconstruct their probability.
            precision = {"home_probability": x["home_probability"]} if "home_probability" in x else {}
            out.append({"type": "lock", "id": pid, "rule": "winner", "league": g["league"], "game": g["id"], "kickoff": g["kickoff"], "home": g["home_name"], "away": g["away_name"], "market": "moneyline",
                        "side": x["side"], "ours": x["chance"], **precision, "winner_display": quote,
                        "vegas": round(100 * daily.fair(*ml), 1) if ml else None, "price": ml[x["side"] == "away"] if ml else None, "flag": False, "early": False})
    return out


def grade(r, home, away):
    if r["price"] is None:
        won = (home > away) == (r["side"] == "home")
        return {"home": home, "away": away, "close": None, "result": "P" if home == away else "W" if won else "L", "units": None, "clv": None}
    return settle(r, home, away)


def summary(picks):
    """Record of the locked winners, by sport, next to the favorite on the same games."""
    def one(ps):
        s = [p for p in ps if p.get("result") in ("W", "L")]
        both = [p for p in s if p["vegas"] not in (None, 50)]
        units = [p["units"] for p in s if p["units"] is not None]
        pct = lambda n, d: round(100 * n / d, 1) if d else None
        return {"right": sum(p["result"] == "W" for p in s), "wrong": sum(p["result"] == "L" for p in s), "pending": sum("result" not in p for p in ps), "pct": pct(sum(p["result"] == "W" for p in s), len(s)),
                "expected": round(sum(p["ours"] for p in s) / len(s), 1) if s else None, "both": len(both), "us": pct(sum(p["result"] == "W" for p in both), len(both)),
                "favorite": pct(sum((p["home_score"] > p["away_score"]) == (p["vegas"] > 50) for p in both), len(both)), "units": round(sum(units), 2), "priced": len(units)}
    return {"all": one(picks), "leagues": {lg: one([p for p in picks if p["league"] == lg]) for lg in dict.fromkeys(p["league"] for p in picks)},
            "recent": [{k: p.get(k) for k in ("league", "kickoff", "home", "away", "side", "ours", "vegas", "home_score", "away_score", "result", "at", "hash")} for p in picks if "result" in p][:60]}
