"""Paper test: post our own price on Kalshi when Pinnacle says it is a good one, and pull it when that changes. Rules: docs/RESEARCH.md, section 11."""
import json
from collections import defaultdict
from statistics import NormalDist

from .learn import FRESH, low, mean, stamp, when

FEE, FREE = .0175, {("nhl", "spread"), ("nhl", "total")}  # posting fee, and the series Kalshi lists without one
LOW, HIGH, EVERY = .02, .10, 150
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
    def __init__(self, folder, get):
        self.path, self.done_path, self.get = folder / "posts.json", folder / "posted.jsonl", get
        s = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.open, self.filled, self.count = s.get("open", {}), s.get("filled", {}), s.get("count", {"posted": 0, "at": 0})
        self.done = [json.loads(l) for l in self.done_path.read_text().splitlines()] if self.done_path.exists() else []
        self.over = {r["key"] for r in self.done}

    def check(self, now):
        """See which standing orders were taken since the last look, then pull the rest."""
        keys = list(self.open)
        for i in range(0, len(keys), 100):
            part = [self.open[k] for k in keys[i:i + 100]]
            first = min(int(when(o["at"]).timestamp()) for o in part)
            got = self.get(URL.format(",".join(o["ticker"] for o in part), first, int(now.timestamp())))
            candles = {m["market_ticker"]: m["candlesticks"] for m in got.get("markets", [])}
            for k in keys[i:i + 100]:
                o = self.open[k]
                # Skip the minute it was posted in: a trade there may have come first.
                start = (int(when(o["at"]).timestamp()) // 60 + 1) * 60
                hit = touched(candles.get(o["ticker"], []), o, start, int(min(now, when(o["kickoff"])).timestamp()))
                if hit == "through":
                    self.filled[k] = {**o, "last": o["fair"], "seen": o["at"], "by": stamp(now)}
                self.count["at"] += hit == "at"
        self.open = {}

    def see(self, lg, games, posts, ref, now, chance):
        """Refresh the fair chance of what we hold, then post the best qualifying price for each game and market."""
        home = lambda s: s in ("home", "over")
        for o in self.filled.values():
            if o["league"] == lg and o["game"] in games and (f := chance(ref, lg, o["game"], o["market"], o["line"])) is not None:
                o["last"], o["seen"] = round(f if home(o["side"]) else 1 - f, 4), stamp(now)
        best = {}
        for p in posts:
            f = ref.get((p["game"], p["market"], p["line"]))
            key = f"{lg}-{p['game']}-{p['market']}"
            if not f or key in self.filled or key in self.over:
                continue
            fair = f[0] if home(p["side"]) else f[1]
            edge = fair / cost(p["price"], lg, p["market"]) - 1
            if .15 <= fair <= .85 and LOW <= edge <= HIGH and edge > best.get(key, {"edge": 0})["edge"]:
                best[key] = {"league": lg, **p, "fair": round(fair, 4), "edge": round(edge, 4), "at": stamp(now), "kickoff": stamp(games[p["game"]]["start"])}
        self.open |= best
        self.count["posted"] += len(best)

    def close(self, now):
        for k in [k for k, o in self.filled.items() if when(o["kickoff"]) <= now]:
            o = self.filled.pop(k)
            ok = when(o["kickoff"]) - when(o["seen"]) <= FRESH
            self.done.append({"key": k, **o, "value": round(100 * (o["last"] / cost(o["price"], o["league"], o["market"]) - 1), 2) if ok else None})
        self.path.write_text(json.dumps({"open": self.open, "filled": self.filled, "count": self.count}, indent=0) + "\n")
        self.done_path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in self.done))

    def report(self):
        by = defaultdict(list)
        for r in sorted(self.done, key=lambda r: (r["kickoff"], r["key"])):
            if r["value"] is not None:
                by[r["league"], r["game"]].append(r["value"])
        v = [mean(x) for x in by.values()]
        checks = len(v) // EVERY
        n = checks * EVERY
        return {"posted": self.count["posted"], "standing": len(self.open), "holding": len(self.filled), "filled": len(self.done) + len(self.filled), "at_price": self.count["at"], "games": len(v),
                "value": round(mean(v), 2) if v else None, "next": n + EVERY, "passed": bool(checks) and low(v[:n], NormalDist().inv_cdf(1 - .01 / (checks * (checks + 1)))) > 0,
                "stopped": bool(checks) and -low([-x for x in v[:n]], 1.96) < 0}
