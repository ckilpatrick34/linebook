"""Paper test: post our own price on Kalshi when Pinnacle says it is a good one, and pull it when that changes. Rules: docs/RESEARCH.md, section 11."""
import json
from collections import defaultdict
from datetime import datetime, timezone
from statistics import NormalDist

from .learn import LATE, POSTERS, Herd, history, low, mean, move, stamp, when, whole, worth

FEE, FREE = .0175, {("nhl", "spread"), ("nhl", "total")}  # posting fee, and the series Kalshi lists without one
LOW, HIGH, SCOUT, EVERY = .02, .10, -.05, 150
URL = "https://api.elections.kalshi.com/trade-api/v2/markets/candlesticks?market_tickers={}&start_ts={}&end_ts={}&period_interval=1"


def cost(price, lg, market):
    return price + (0 if (lg, market) in FREE else FEE * price * (1 - price))


def touched(candles, order, start, end):
    """'through' if someone traded at least a cent past our price while the order stood, 'at' if only at it, else None. Prices are for yes."""
    at = False
    for c in candles:
        p = {k.removesuffix("_dollars"): v for k, v in (c.get("price") or {}).items()}
        if not start < c["end_period_ts"] <= end or p.get("low") is None:
            continue
        # Buying yes at 40 is filled by sales at 39; buying no at 40 (selling yes at 60) by purchases at 61.
        gap = order["price"] - float(p["low"]) if order["yes"] else float(p["high"]) - (1 - order["price"])
        if gap >= .0099:
            return "through"
        at |= gap >= -.0001
    return "at" if at else None


class Poster:
    def __init__(self, folder, get, now=None, before=None):
        self.path, self.done_path, self.get = folder / "posts.json", folder / "posted.jsonl", get
        s = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.open, self.filled, self.count = s.get("open", {}), {k: whole(o) for k, o in s.get("filled", {}).items()}, s.get("count", {"posted": 0, "at": 0})
        self.done = history(self.done_path)
        self.before = before or {}
        self.herd = Herd(folder / "posters.json", POSTERS, self.done, now or datetime.now(timezone.utc), "posting")
        self.over = {r["key"] for r in self.done}
        self.off = self.report()["stopped"]  # no new offers; the learner's scouts and fills already held go on

    def check(self, now):
        """See which standing orders were taken since the last look, then pull the rest."""
        keys = list(self.open)
        oldest = min((when(o["at"]) for o in self.open.values()), default=now)
        size = max(1, min(100, int(9900 // ((now - oldest).total_seconds() / 60 + 2))))  # Kalshi sends at most 10,000 one-minute prices at a time
        for i in range(0, len(keys), size):
            part = [self.open[k] for k in keys[i:i + size]]
            first = min(int(when(o["at"]).timestamp()) for o in part)
            got = self.get(URL.format(",".join(o["ticker"] for o in part), first, int(now.timestamp())))
            candles = {m["market_ticker"]: m["candlesticks"] for m in got.get("markets", [])}
            for k in keys[i:i + size]:
                o = self.open[k]
                # Skip the minute it was posted in: a trade there may have come first.
                start = (int(when(o["at"]).timestamp()) // 60 + 1) * 60
                hit = touched(candles.get(o["ticker"], []), o, start, int(min(now, when(o["kickoff"])).timestamp()))
                if hit == "through":
                    self.filled[k] = {**o, "last": o["fair"], "seen": o["at"]}
                self.count["at"] += hit == "at" and not o.get("scout")
        self.open = {}

    def see(self, lg, games, posts, ref, now, chance):
        """Refresh the fair chance of what we hold, then post the best qualifying price for each game and market."""
        home = lambda s: s in ("home", "over")
        for o in self.filled.values():
            if o["league"] == lg and o["game"] in games and (f := chance(ref, lg, o["game"], o["market"], o["line"])) is not None:
                o["last"], o["seen"] = round(f if home(o["side"]) else 1 - f, 4), stamp(now)
        best, scouts = {}, {}
        for p in posts:
            f, start = ref.get((p["game"], p["market"], p["line"])), games[p["game"]]["start"]
            if not f or start - now < LATE:
                continue
            fair = f[0] if home(p["side"]) else f[1]
            pay = cost(p["price"], lg, p["market"])
            edge = fair / pay - 1
            if not .15 <= fair <= .85 or edge > HIGH:
                continue
            key = f"{lg}-{p['game']}-{p['market']}"
            r = {"league": lg, **p, "book": "Kalshi", "main": f[4], "fair": round(fair, 4), "edge": round(edge, 4), "kal": round(p.pop("mid") / pay - 1, 4), "at": stamp(now), "kickoff": stamp(start),
                 "hours": round((start - now).total_seconds() / 3600, 2)}
            r.pop("mid", None)
            if not self.off and edge >= LOW and key not in self.filled and key not in self.over and edge > best.get(key, {"edge": 0})["edge"]:
                best[key] = r
            key += f"-{p['side']}-scout"
            if edge >= SCOUT and key not in self.filled and key not in self.over and abs(fair - .5) < abs(scouts.get(key, {"fair": 9})["fair"] - .5):
                scouts[key] = {**r, "scout": True}
        for k, r in (best | scouts).items():
            r["drift"] = move(self.before, lg, r, now)
            self.open[k] = {**r, "preds": self.herd.preds(r)}
        self.count["posted"] += len(best)

    def close(self, now):
        for k in [k for k, o in self.filled.items() if when(o["kickoff"]) <= now]:
            o = self.filled.pop(k)
            self.done.append({"key": k, **o, "value": worth(o, 1 / cost(o["price"], o["league"], o["market"]))})
        self.herd.save()
        self.path.write_text(json.dumps({"open": self.open, "filled": self.filled, "count": self.count}, indent=0) + "\n")
        self.done_path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in self.done))

    def report(self):
        main = lambda rows: [r for r in rows if not r.get("scout")]
        by = defaultdict(list)
        for r in sorted(main(self.done), key=lambda r: (r["kickoff"], r["key"])):
            if r["value"] is not None:
                by[r["league"], r["game"]].append(r["value"])
        v = [mean(x) for x in by.values()]
        checks = len(v) // EVERY
        n = checks * EVERY
        return {"posted": self.count["posted"], "standing": len(main(self.open.values())), "scouts": len(self.open) - len(main(self.open.values())), "filled": len(main(self.done)) + len(main(self.filled.values())),
                "at_price": self.count["at"], "games": len(v), "value": round(mean(v), 2) if v else None, "next": n + EVERY,
                "passed": bool(checks) and low(v[:n], NormalDist().inv_cdf(1 - .01 / (checks * (checks + 1)))) > 0, "stopped": bool(checks) and -low([-x for x in v[:n]], 1.96) < 0, "learner": self.herd.report()}
