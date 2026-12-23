"""Basketball, hockey and baseball: lines from ESPN's listed sportsbooks, and ratings that start from a saved
snapshot (kilbook/state) and replay every result we have recorded since (data/games_*.jsonl)."""
import json
from datetime import date
from pathlib import Path
from statistics import NormalDist, median

import numpy as np

from .ratings import Filter

ROOT = Path(__file__).resolve().parent.parent
N = NormalDist()
EPOCH = date(2022, 1, 1)
# Typical spread of results around the line, in points, goals or runs: (home margin, total). Then the average total.
SD = {"nba": (13, 18), "ncaab": (11, 17), "wnba": (12, 16), "nhl": (2.5, 2.3), "mlb": (4.3, 4.4), "wcbb": (13, 16), "cbase": (6, 6)}
MEAN = {"nba": 225, "ncaab": 143, "wnba": 163, "nhl": 6.1, "mlb": 8.7, "wcbb": 131, "cbase": 12.5}
MONEYLINE = {"nhl", "mlb", "cbase"}  # sides are bet on the moneyline, because the spread is always 1.5


def prob(american):
    return 100 / (american + 100) if american > 0 else -american / (100 - american)


def fair(h, a):
    """Home win chance behind a two-way moneyline, with the bookmaker's cut removed."""
    return prob(h) / (prob(h) + prob(a))


def quote(b, lg, kind, opening=False):
    """(line, price up, price down) from one book, or None. Up means home or over. Hockey and baseball
    moneylines are turned into the home margin they imply."""
    p = "o_" if opening else ""
    if kind == "total":
        v = [b.get(p + k) for k in ("total", "op", "up")]
    elif lg in MONEYLINE:
        h, a = b.get(p + "hml"), b.get(p + "aml")
        v = [N.inv_cdf(fair(h, a)) * SD[lg][0] if h and a else None, h, a]
    else:
        v = [b.get(p + k) for k in ("spread", "hs", "as")]
        v[0] = None if v[0] is None else -v[0] + 0.0
    if any(x is None or x == 0 and i for i, x in enumerate(v)):
        return None
    if (kind == "total" or lg not in MONEYLINE) and not all(-160 <= x <= 140 for x in v[1:]):
        return None  # an alternate line, not the main one
    return tuple(v)


def prime(books, lg, kind, opening=False):
    """The one book we bet at: DraftKings, else ESPN BET, else the first listed with a full quote."""
    for b in sorted(books, key=lambda b: (b["book"] != "DraftKings", b["book"].upper() != "ESPN BET")):
        if q := quote(b, lg, kind, opening):
            return b["book"], q


def consensus(books, lg, kind):
    """Middle of every book's current line (the closing line once a game has started)."""
    if kind == "total":
        v = [b["total"] for b in books if b.get("total", 0) > MEAN[lg] / 2]
    elif lg in MONEYLINE:
        v = [N.inv_cdf(fair(b["hml"], b["aml"])) * SD[lg][0] for b in books if b.get("hml") and b.get("aml")]
    else:
        v = [-b["spread"] for b in books if b.get("spread") is not None]
    return median(v) if v else None


def advance(f, r, season, week):
    """Age the ratings to the week and season of game r."""
    if season is not None and r["season"] != season:
        f.new_season(r["season"])
    if r["week"] != week:
        f.new_week()
    return r["season"], r["week"]


def learn(f, r, kind):
    for y, sd in ((r["lines"][kind], f.p["s_line"]), (r["home_score"] - r["away_score"] if kind == "margin" else r["home_score"] + r["away_score"], f.p["s_score"])):
        if y is not None:
            f.update(r, r["season"], y, sd)


def game_row(g, lg, books=()):
    """What the ratings need to know about a game."""
    sp = lg == "mlb"
    return {"id": g["id"], "day": g["day"], "season": g["season"], "week": (date.fromisoformat(g["day"]) - EPOCH).days // 7, "neutral": g["neutral"], "dome": 0,
            "home_team": str(g["home_id"]), "away_team": str(g["away_id"]), "home_qb": g.get("home_sp") if sp else None, "away_qb": g.get("away_sp") if sp else None,
            "home_score": g["home_score"], "away_score": g["away_score"], "lines": {k: consensus(books, lg, k) for k in ("margin", "total")}}


def save(path, f, **meta):
    ks = sorted(f.ix, key=f.ix.get)
    np.savez_compressed(path, x=f.x, P=f.P.astype(np.float32), meta=json.dumps({"keys": ks, "last": [[k, v] for k, v in f.last.items()], **meta}))


def restore(path, kind, params):
    z = np.load(path)
    m = json.loads(str(z["meta"]))
    f = Filter(kind, params)
    key = lambda k: tuple(k) if isinstance(k, list) else k
    f.ix = {key(k): i for i, k in enumerate(m["keys"])}
    f.last = {key(k): v for k, v in m["last"]}
    f.x, f.P = z["x"].copy(), z["P"].astype(float)
    return f, m


class Daily:
    """One basketball, hockey or baseball league, rated through every result recorded so far."""

    def __init__(self, name, config, state=None, log=None):
        self.name, self.log = name, Path(log or ROOT / "data" / f"games_{name}.jsonl")
        self.markets = ("moneyline" if name in MONEYLINE else "spread", "total")
        self.f, self.at = {}, {}
        for k in ("margin", "total"):
            self.f[k], m = restore(Path(state or ROOT / "kilbook" / "state") / f"{name}_{k}.npz", k, config[k]["params"])
            self.at[k] = (m["season"], m["week"])
        moves = Path(state or ROOT / "kilbook" / "state") / f"{name}_moves.json"
        self.moves = json.loads(moves.read_text()) if moves.exists() else None
        self.names, self.start, self.games = m["names"], m["through"], m["games"]
        self.done = [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []
        for r in sorted(self.done, key=lambda r: (r["day"], r["id"])):
            self._learn(r)

    def _learn(self, r):
        for k, f in self.f.items():
            self.at[k] = advance(f, r, *self.at[k])
            learn(f, r, k)

    @property
    def through(self):
        return max([self.start] + [r["day"] for r in self.done])

    def add(self, finals, books):
        """Record finished games we have not seen, then learn from them. books(id) -> every sportsbook's numbers."""
        have = {r["id"] for r in self.done}
        new = sorted((g for g in finals if g["final"] and g["stype"] in (2, 3) and g["id"] not in have and g["day"] > self.start), key=lambda g: (g["day"], g["id"]))
        rows = [game_row(g, self.name, books(g["id"])) for g in new]
        for r in rows:
            self._learn(r)
            self.done.append(r)
        if rows:
            with open(self.log, "a") as f:
                f.write("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
        for g in new:
            self.names.update({str(g["home_id"]): g["home_name"], str(g["away_id"]): g["away_name"]})

    def row(self, g):
        return game_row(g, self.name)

    def price(self, g):
        """Our margin (or home win chance, in percent, for moneyline sports) and total. None if a team is new to us."""
        r = game_row(g, self.name)
        if any(("t", r[f"{s}_team"]) not in self.f["margin"].ix for s in ("home", "away")):
            return None
        m, t = (float(self.f[k].predict(r, r["season"])[0]) for k in ("margin", "total"))
        side = round(100 * N.cdf(m / SD[self.name][0]), 1) if self.name in MONEYLINE else round(m, 1) + 0.0
        return {self.markets[0]: side, "total": round(t, 1), "qbs": None}

    def line(self, books):
        """Current and opening numbers at the book we bet at, in the same layout as espn.odds."""
        out, ml = {}, self.name in MONEYLINE
        pct = lambda v: round(100 * N.cdf(v / SD[self.name][0]), 1)
        for m, k in zip(self.markets, ("margin", "total")):
            if not (q := prime(books, self.name, k)):
                continue
            book, (v, up, down) = q
            o = quote(next(b for b in books if b["book"] == book), self.name, k, True)
            f = pct if m == "moneyline" else float
            up_name, down_name = ("over", "under") if m == "total" else ("home", "away")
            out.setdefault("book", book)
            out.update({m: f(v), f"open_{m}": f(o[0]) if o else None, f"{up_name}_price": int(up), f"{down_name}_price": int(down)})
        return out or None

    def move(self, g, line):
        """How far each opening line should move by game time, and whether betting it now is worth it (research/moves.py)."""
        v = self.moves
        if not v or not line or any(line.get(k) is None for k in ("open_spread", "open_total", "home_price", "away_price", "over_price", "under_price")):
            return {}
        day = lambda d: (date.fromisoformat(d) - EPOCH).days
        season, start, teams = v["season"], v["start"], {k: list(x) for k, x in v["teams"].items()}
        for r in sorted(self.done, key=lambda r: r["day"]):
            if r["season"] != season:
                season, start, teams = r["season"], day(r["day"]), {}
            if r["day"] > v["through"] and r["lines"]["margin"] is not None:
                for t in (r["home_team"], r["away_team"]):
                    teams[t] = [day(r["day"]), teams.get(t, [0, 0])[1] + 1]
        r = game_row(g, self.name)
        if r["season"] != season:
            return {}
        rest = [min(day(g["day"]) - teams[t][0], 7) if t in teams else 7 for t in (r["home_team"], r["away_team"])]
        n = min(teams.get(t, [0, 0])[1] for t in (r["home_team"], r["away_team"]))
        m, t = (float(self.f[k].predict(r, r["season"])[0]) for k in ("margin", "total"))
        sp, tot = line["open_spread"], line["open_total"]
        gm, gt = m - sp, t - tot
        x = {"gm": gm, "gtot": gt, "sp": sp, "abs": abs(sp), "tot": tot, "pm": prob(line["home_price"]) - prob(line["away_price"]), "pt": prob(line["over_price"]) - prob(line["under_price"]),
             "rh": rest[0], "ra": rest[1], "n": n, "neutral": g["neutral"], "doy": day(g["day"]) - start,
             "gm_sp": gm * abs(sp), "gt_n": gt / (1 + n), "gm_n": gm / (1 + n), "fav": gm * ((sp > 0) - (sp < 0))}
        out = {}
        # An opener this far from our own number is more likely a typo than a gift.
        real = {"margin": abs(gm) <= 5 and not (m * sp < 0 and min(abs(m), abs(sp)) >= 3), "total": abs(gt) <= 9}
        for market, k, gap, up, down in (("spread", "margin", gm, "home", "away"), ("total", "total", gt, "over", "under")):
            z = v["models"][k]
            by = z["intercept"] + sum(c * (x[i] - a) / s for i, a, s, c in zip(v["inputs"], z["mean"], z["scale"], z["coef"]))
            pay = 1 / prob(line[f"{up if by > 0 else down}_price"])
            worth = N.cdf(abs(by) / z["sd"]) * pay - 1
            out[market] = {"by": round(by, 2), "bet": bool(real[k] and worth > .01 and by * gap > 0)}
        return out

    def close(self, books):
        """The closing line used for grading: the middle of every book."""
        m, t = (consensus(books, self.name, k) for k in ("margin", "total"))
        return {self.markets[0]: round(100 * N.cdf(m / SD[self.name][0]), 1) if m is not None and self.name in MONEYLINE else m, "total": t}

    @property
    def trained(self):
        return {"games": self.games + len(self.done), "through": self.through}

    def table(self):
        f = self.f["margin"]
        r = [{"team": self.names[k[1]], "rating": float(f.x[i])} for k, i in f.ix.items() if k[0] == "t" and k[1] in self.names]
        mid = sum(x["rating"] for x in r) / max(len(r), 1)
        return sorted(({**x, "rating": round(x["rating"] - mid, 2 if self.name in MONEYLINE else 1)} for x in r), key=lambda x: -x["rating"])[:30 if self.name != "ncaab" else 25]
