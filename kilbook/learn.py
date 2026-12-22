"""The learner: watches prices and learns which cheap ones are really cheap. Several versions of it compete on paper; the worst is replaced by a
changed copy of the best, and a version must earn the right to post picks. Rules: docs/RESEARCH.md, section 9 and its amendments."""
import json
import math
import random
from datetime import datetime, timedelta, timezone
from statistics import NormalDist

import numpy as np

LOW, HIGH, STEP = -.01, .10, .005  # edges watched, and how far a price must move to be written down again
ROWS, GAMES, EVERY = 200, 100, 150  # finished prices and games needed before predicting; judge at every 150th finished paper bet
FRESH, RECENT, LATE = timedelta(minutes=60), timedelta(minutes=45), timedelta(minutes=25)  # LATE: too close to the start to be graded on a later price
INPUTS = ("edge", "kal", "drift", "hours", "main", "league", "market", "book")
FOUNDERS = [  # penalty; days for an old price to lose half its weight (0: never); predicted worth that makes a paper bet
    {"id": 1, "inputs": ["edge", "kal", "hours", "main", "league", "market", "book"], "penalty": 25, "half": 0, "bet": 1.0},
    {"id": 2, "inputs": list(INPUTS), "penalty": 25, "half": 0, "bet": 1.0},
    {"id": 3, "inputs": ["edge", "kal"], "penalty": 25, "half": 0, "bet": 1.0},
    {"id": 4, "inputs": ["kal", "drift", "book"], "penalty": 25, "half": 0, "bet": .5},
    {"id": 5, "inputs": list(INPUTS), "penalty": 100, "half": 14, "bet": .5},
    {"id": 6, "inputs": ["edge", "kal", "drift", "hours"], "penalty": 10, "half": 30, "bet": 2.0},
]
POSTERS = [  # the same idea for offers we post ourselves (post.py)
    {"id": 1, "inputs": ["edge", "kal", "drift", "hours", "league", "market"], "penalty": 25, "half": 0, "bet": 1.0},
    {"id": 2, "inputs": ["edge", "kal"], "penalty": 25, "half": 0, "bet": 1.0},
    {"id": 3, "inputs": ["kal", "drift", "hours"], "penalty": 25, "half": 0, "bet": .5},
    {"id": 4, "inputs": ["edge", "drift"], "penalty": 25, "half": 0, "bet": .5},
    {"id": 5, "inputs": ["edge", "kal", "drift", "hours", "league", "market"], "penalty": 100, "half": 14, "bet": .5},
    {"id": 6, "inputs": ["edge", "kal", "hours", "market"], "penalty": 10, "half": 30, "bet": 2.0},
]
WEEK, NEW, JUDGED, IDLE = timedelta(days=7), 300, 75, (timedelta(days=14), 20)
stamp = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
when = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))


def features(r, inputs=INPUTS):
    kal, drift = r.get("kal"), r.get("drift")
    f = {"edge": {"edge": r["edge"] * 100}, "kal": {"kal": (kal or 0) * 100, "has_kal": float(kal is not None)}, "drift": {"drift": drift or 0.0, "has_drift": float(drift is not None)},
         "hours": {"hours": math.log1p(max(r["hours"], 0))}, "main": {"main": float(r["main"])}, "league": {f"lg:{r['league']}": 1.0}, "market": {f"mk:{r['market']}": 1.0}, "book": {f"bk:{r['book']}": 1.0}}
    return {"one": 1.0, **{k: v for i in inputs for k, v in f[i].items()}}


def fit(rows, version=FOUNDERS[0]):
    """Weights by feature name, or None until there is enough to learn from."""
    rows = [r for r in rows if r["value"] is not None]
    if len(rows) < ROWS or len({(r["league"], r["game"]) for r in rows}) < GAMES:
        return None
    f = [features(r, version["inputs"]) for r in rows]
    names = sorted({k for x in f for k in x})
    x = np.array([[a.get(k, 0.0) for k in names] for a in f])
    y = np.array([r["value"] for r in rows])
    age = np.array([when(r["kickoff"]).timestamp() for r in rows])
    w = .5 ** ((age.max() - age) / 86400 / version["half"]) if version["half"] else np.ones(len(rows))
    pen = np.diag([0.0 if k in ("one", "edge", "kal") else version["penalty"] for k in names])
    # A tiny extra term keeps the sums solvable when a feature never varies.
    return dict(zip(names, np.linalg.solve((x.T * w) @ x + pen + 1e-6 * np.eye(len(names)), (x.T * w) @ y)))


def predict(w, r, inputs=INPUTS):
    return round(float(sum(w.get(k, 0.0) * v for k, v in features(r, inputs).items())), 2)


def first(rows, wants, rank):
    """The first qualifying price per game, in the order they were seen."""
    out = {}
    for r in sorted((r for r in rows if wants(r)), key=lambda r: (r["at"], -rank(r))):
        out.setdefault((r["league"], r["game"]), r)
    return sorted((r for r in out.values() if r["value"] is not None), key=lambda r: (r["kickoff"], r["league"], r["game"]))


def mean(v):
    return sum(v) / len(v) if v else None


def low(v, z):
    m = mean(v)
    return m - z * math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1) / len(v))


def bar(k, j):
    """How many standard errors above zero version k must be at its j-th check. Summed over every version and check, the chance of a fluke stays under 1%."""
    return NormalDist().inv_cdf(1 - .01 / (k * (k + 1) * j * (j + 1)))


def paper(closed, version):
    key, bet = str(version["id"]), version["bet"]
    pred = lambda r: (r.get("preds") or {}).get(key)
    return first(closed, lambda r: pred(r) is not None and pred(r) >= bet, pred)


def judge(closed, version):
    """How one version's paper bets are doing, and whether they have earned a place on the site."""
    bets, key = paper(closed, version), str(version["id"])
    v = [r["value"] for r in bets]
    checks = len(v) // EVERY
    out = {"id": version["id"], "bets": len(v), "value": round(mean(v), 2) if v else None, "next": (checks + 1) * EVERY, "live": False, "low": None}
    if checks:
        n = checks * EVERY
        began, until = min(r["at"] for r in closed if key in (r.get("preds") or {})), bets[n - 1]["kickoff"]
        old = [r["value"] for r in first([r for r in closed if r["at"] >= began and r["kickoff"] <= until], lambda r: r["edge"] >= .015, lambda r: r["edge"])]
        out["low"] = round(low(v[:n], bar(version["id"], checks)), 3)
        out["live"] = out["low"] > 0 and mean(v[:n]) > (mean(old) if old else 0)
    return out


def change(parent, rng, new_id):
    """A copy of a version with one or two things altered."""
    v = {**parent, "id": new_id, "from": parent["id"], "inputs": list(parent["inputs"])}
    for _ in range(rng.choice((1, 2))):
        what = rng.choice(("inputs", "inputs", "penalty", "half", "bet"))
        if what == "inputs":
            i = rng.choice(INPUTS)
            left = [x for x in v["inputs"] if x != i]
            v["inputs"] = (left or v["inputs"]) if i in v["inputs"] else [*v["inputs"], i]
        elif what == "penalty":
            v["penalty"] = round(min(max(v["penalty"] * rng.choice((.25, .5, 2, 4)), 1), 1000), 2)
        else:
            v[what] = rng.choice({"half": (0, 7, 14, 30, 60), "bet": (.5, 1.0, 1.5, 2.0)}[what])
    return v


def rehearse(closed, version):
    """Learn from the oldest 70% of finished prices and bet on the newest 30%. Only used to choose which change to try next."""
    rows = sorted((r for r in closed if r["value"] is not None), key=lambda r: r["kickoff"])
    cut = rows[int(len(rows) * .7)]["kickoff"]
    w = fit([r for r in rows if r["kickoff"] < cut], version)
    if not w:
        return -math.inf
    pred = lambda r: predict(w, r, version["inputs"])
    v = [r["value"] for r in first([r for r in rows if r["kickoff"] >= cut], lambda r: pred(r) >= version["bet"], pred)]
    return mean(v) if len(v) >= 20 else -math.inf


def evolve(state, closed, now):
    """Replace the weakest version, if it is time. Returns the new version or None."""
    done = sum(r["value"] is not None for r in closed)
    if now - when(state["changed"]) < WEEK or done - state["finished"] < NEW:
        return None
    score = {v["id"]: judge(closed, v) for v in state["versions"]}
    judged = [v for v in state["versions"] if score[v["id"]]["bets"] >= JUDGED]
    idle = [v for v in state["versions"] if now - when(v["born"]) > IDLE[0] and score[v["id"]]["bets"] < IDLE[1]]
    out = [v for v in sorted(judged, key=lambda v: score[v["id"]]["value"])[: len(judged) - 1] + idle if not score[v["id"]]["live"]]
    if not out:
        return None
    best = max(judged, key=lambda v: score[v["id"]]["value"], default=state["versions"][0])
    new_id = state["last"] + 1
    rng = random.Random(new_id)
    tries = [change(best, rng, new_id) for _ in range(20)]
    born = {**max(tries, key=lambda v: rehearse(closed, v)), "born": stamp(now)}
    state["versions"] = [v for v in state["versions"] if v["id"] != out[0]["id"]] + [born]
    state["retired"].append({**out[0], "died": stamp(now), **{k: score[out[0]["id"]][k] for k in ("bets", "value")}})
    state.update(last=new_id, changed=stamp(now), finished=done)
    return born


def move(before, lg, o, now):
    """How far Pinnacle's chance for this side moved since the last look, in points of chance; None without a recent one."""
    old = before.get(f"{lg}|{o['game']}|{o['market']}|{o['line']}")
    if not old or not timedelta(0) < now - when(old[1]) <= RECENT:
        return None
    return round(100 * (o["fair"] - (old[0] if o["side"] in ("home", "over") else 1 - old[0])), 2)


def worth(r, pay):
    """What a bet was worth at Pinnacle's last price, in percent. None unless that price was seen after the bet and close to the start."""
    ok = when(r["seen"]) > when(r["at"]) and when(r["kickoff"]) - when(r["seen"]) <= FRESH
    return round(100 * (r["last"] * pay - 1), 2) if ok else None


def whole(r):
    """Rows written before a field existed get its neutral value."""
    return {"main": False, "book": "Kalshi", "hours": round((when(r["kickoff"]) - when(r["at"])).total_seconds() / 3600, 2), **r}


def history(path):
    """Finished rows. Early ones could be graded on the very price that picked them; those teach nothing and are blanked."""
    rows = [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
    return [{**whole(r), "value": r["value"] if r["seen"] > r["at"] else None} for r in rows]


class Herd:
    """Competing versions over one set of finished rows."""
    def __init__(self, path, founders, closed, now, name):
        self.path, self.closed = path, closed
        self.state = json.loads(path.read_text()) if path.exists() else {
            "changed": stamp(now), "finished": 0, "last": len(founders), "versions": [{**v, "born": stamp(now)} for v in founders], "retired": []}
        if born := evolve(self.state, closed, now):
            print(f"{name}: version {born['id']} replaces version {self.state['retired'][-1]['id']}")
        self.weights = {v["id"]: fit(closed, v) for v in self.state["versions"]}

    def preds(self, r):
        return {str(v["id"]): predict(w, r, v["inputs"]) for v in self.state["versions"] if (w := self.weights[v["id"]])}

    def leader(self):
        """The live version with the highest lower bound, or None."""
        live = [j for v in self.state["versions"] if (j := judge(self.closed, v))["live"]]
        return max(live, key=lambda j: j["low"])["id"] if live else None

    def save(self):
        self.path.write_text(json.dumps(self.state, indent=1) + "\n")

    def report(self):
        good = [r for r in self.closed if r["value"] is not None]
        return {"watched": len(good), "games": len({(r["league"], r["game"]) for r in good}), "dropped": len(self.closed) - len(good), "ready": any(self.weights.values()),
                "leader": self.leader(), "born": self.state["last"], "versions": [judge(self.closed, v) | {k: v[k] for k in ("inputs", "bet")} for v in self.state["versions"]]}


class Learner:
    def __init__(self, folder, now=None, cache=None):
        self.open_path, self.closed_path = folder / "watch.json", folder / "learned.jsonl"
        self.open = json.loads(self.open_path.read_text()) if self.open_path.exists() else {}
        self.closed = history(self.closed_path)
        self.herd = Herd(folder / "versions.json", FOUNDERS, self.closed, now or datetime.now(timezone.utc), "learner")
        self.cache_path = cache and cache / "last_look.json"  # Pinnacle's prices one look ago; scratch, not published
        self.before = json.loads(self.cache_path.read_text()) if cache and self.cache_path.exists() else {}
        self.after, self.fresh = {}, []

    def see(self, lg, games, found, ref, now, chance):
        """Write down new prices, and refresh the fair chance of those already watched."""
        for (g, m, line), f in ref.items():
            self.after[f"{lg}|{g}|{m}|{line}"] = [round(f[0], 4), stamp(now)]
        for r in self.open.values():
            if r["league"] == lg and r["game"] in games and (f := chance(ref, lg, r["game"], r["market"], r["line"])) is not None:
                r["last"], r["seen"] = round(f if r["side"] in ("home", "over") else 1 - f, 4), stamp(now)
        for o in sorted(found, key=lambda o: -o["edge"]):
            if not (LOW <= o["edge"] <= HIGH or (o.get("kal") or 0) >= .01 and -HIGH <= o["edge"] <= HIGH) or games[o["game"]]["start"] - now < LATE:
                continue
            key = f"{lg}-{o['game']}-{o['market']}-{o['side']}-{o['book']}-{math.floor(o['edge'] / STEP + 1e-9)}"
            if key in self.open:
                continue
            start = games[o["game"]]["start"]
            r = {"league": lg, **o, "drift": move(self.before, lg, o, now), "at": stamp(now), "kickoff": stamp(start), "hours": round((start - now).total_seconds() / 3600, 2), "last": o["fair"], "seen": stamp(now)}
            self.open[key] = r = {**r, "preds": self.herd.preds(r)}
            self.fresh.append(r)

    def close(self, now, pays):
        """Settle prices whose game has started, and save."""
        for k in [k for k, r in self.open.items() if when(r["kickoff"]) <= now]:
            r = self.open.pop(k)
            self.closed.append({**r, "value": worth(r, pays(r["price"]))})
        self.open_path.write_text(json.dumps(self.open, indent=0) + "\n")
        self.closed_path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in self.closed))
        self.herd.save()
        if self.cache_path:
            self.cache_path.parent.mkdir(exist_ok=True)
            self.cache_path.write_text(json.dumps(self.after))

    def bets(self):
        """Prices from this look worth betting by the leading version, best first."""
        lead = self.herd.leader()
        if lead is None:
            return []
        need = next(v["bet"] for v in self.herd.state["versions"] if v["id"] == lead)
        good = [{**r, "pred": p} for r in self.fresh if (p := r["preds"].get(str(lead))) is not None and p >= need]
        return sorted(good, key=lambda r: -r["pred"])

    def report(self):
        return self.herd.report() | {"watching": len(self.open)}
