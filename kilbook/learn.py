"""The learner: watches prices, learns which cheap ones are really cheap, and earns or loses the right to bet. Rules: docs/RESEARCH.md, section 9."""
import json
import math
from datetime import timedelta

import numpy as np

LOW, HIGH, STEP = -.01, .10, .005  # edges watched, and how far a price must move to be written down again
ROWS, GAMES, PENALTY = 200, 100, 25.0  # finished prices and games needed before predicting; ridge penalty
BET, EVERY = 1.0, 150  # bet when predicted worth is +1% or more; judge at every 150th finished paper bet
FRESH = timedelta(minutes=60)
stamp = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")


def features(r):
    f = {"one": 1.0, "edge": r["edge"] * 100, "hours": math.log1p(max(r["hours"], 0)), "main": float(r["main"]), "kal": (r.get("kal") or 0) * 100, "has_kal": float(r.get("kal") is not None)}
    return {**f, f"lg:{r['league']}": 1.0, f"mk:{r['market']}": 1.0, f"bk:{r['book']}": 1.0}


def fit(rows):
    """Weights by feature name, or None until there is enough to learn from."""
    rows = [r for r in rows if r["value"] is not None]
    if len(rows) < ROWS or len({(r["league"], r["game"]) for r in rows}) < GAMES:
        return None
    names = sorted({k for r in rows for k in features(r)})
    x = np.array([[features(r).get(k, 0.0) for k in names] for r in rows])
    pen = np.diag([0.0 if k in ("one", "edge", "kal") else PENALTY for k in names])
    # A tiny extra term keeps the sums solvable when a feature never varies.
    return dict(zip(names, np.linalg.solve(x.T @ x + pen + 1e-6 * np.eye(len(names)), x.T @ np.array([r["value"] for r in rows]))))


def predict(w, r):
    return round(float(sum(w.get(k, 0.0) * v for k, v in features(r).items())), 2)


def first(rows, wants, rank):
    """The first qualifying price per game, in the order they were seen."""
    out = {}
    for r in sorted((r for r in rows if wants(r)), key=lambda r: (r["at"], -r[rank])):
        out.setdefault((r["league"], r["game"]), r)
    return [r for r in out.values() if r["value"] is not None]


def mean(v):
    return sum(v) / len(v) if v else None


def low(v, z):
    m = mean(v)
    return m - z * math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1) / len(v))


def verdict(closed):
    """How the paper bets are doing, and whether they have earned a place on the site."""
    began = min((r["at"] for r in closed if r.get("pred") is not None), default=None)
    seen = [r for r in closed if began and r["at"] >= began]
    bets = sorted(first(seen, lambda r: r.get("pred") is not None and r["pred"] >= BET, "pred"), key=lambda r: (r["kickoff"], r["league"], r["game"]))
    n = len(bets) // EVERY * EVERY
    live = False
    if n:
        until = bets[n - 1]["kickoff"]
        old = [r["value"] for r in first(seen, lambda r: r["edge"] >= .015, "edge") if r["kickoff"] <= until]
        judged = [r["value"] for r in bets[:n]]
        live = low(judged, 2.576) > 0 and mean(judged) > (mean(old) if old else 0)
    v = [r["value"] for r in bets]
    good = [r for r in closed if r["value"] is not None]
    return {"watched": len(good), "games": len({(r["league"], r["game"]) for r in good}), "dropped": len(closed) - len(good), "bets": len(v),
            "value": round(mean(v), 2) if v else None, "next": n + EVERY, "live": live}


class Learner:
    def __init__(self, folder):
        self.open_path, self.closed_path = folder / "watch.json", folder / "learned.jsonl"
        self.open = json.loads(self.open_path.read_text()) if self.open_path.exists() else {}
        self.closed = [json.loads(l) for l in self.closed_path.read_text().splitlines()] if self.closed_path.exists() else []
        self.weights, self.fresh = fit(self.closed), []

    def see(self, lg, games, found, ref, now):
        """Write down new prices, and refresh the fair chance of those already watched."""
        for r in self.open.values():
            if r["league"] == lg and r["game"] in games and (f := ref.get((r["game"], r["market"], r["line"]))):
                r["last"], r["seen"] = round(f[0] if r["side"] in ("home", "over") else f[1], 4), stamp(now)
        for o in sorted(found, key=lambda o: -o["edge"]):
            if not (LOW <= o["edge"] <= HIGH or (o.get("kal") or 0) >= .01 and -HIGH <= o["edge"] <= HIGH):
                continue
            key = f"{lg}-{o['game']}-{o['market']}-{o['side']}-{o['book']}-{math.floor(o['edge'] / STEP + 1e-9)}"
            if key in self.open:
                continue
            hours = (games[o["game"]]["start"] - now).total_seconds() / 3600
            r = {"league": lg, **o, "at": stamp(now), "kickoff": stamp(games[o["game"]]["start"]), "hours": round(hours, 2), "last": o["fair"], "seen": stamp(now)}
            r["pred"] = predict(self.weights, r) if self.weights else None
            self.open[key] = r
            self.fresh.append(r)

    def close(self, now, pays, when):
        """Settle prices whose game has started, and save."""
        done = [k for k, r in self.open.items() if when(r["kickoff"]) <= now]
        for k in done:
            r = self.open.pop(k)
            ok = when(r["kickoff"]) - when(r["seen"]) <= FRESH
            self.closed.append({**r, "value": round(100 * (r["last"] * pays(r["price"]) - 1), 2) if ok else None})
        self.open_path.write_text(json.dumps(self.open, indent=0) + "\n")
        self.closed_path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in self.closed))

    def bets(self):
        """Prices from this pass worth betting, best first, if the learner has earned it."""
        if not verdict(self.closed)["live"]:
            return []
        return sorted((r for r in self.fresh if r["pred"] is not None and r["pred"] >= BET), key=lambda r: -r["pred"])
