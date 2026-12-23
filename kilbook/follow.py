"""Paper test: trust Kalshi's middle price and bet at slower books. Rules: docs/RESEARCH.md, section 13."""
import json
from collections import defaultdict
from datetime import timedelta
from statistics import NormalDist

from .ledger import settle
from .learn import HIGH, LATE, low, mean, stamp, when, worth

LOW, EVERY, LASTS, BOOKS = .015, 50, timedelta(minutes=10), ("Bovada", "DraftKings")


def as_good(bet, line, pay):
    """Is this number and price at least as good as the one we bet?"""
    up = bet["side"] in ("home", "under")  # these want a higher number: more points for the home team, or a higher total
    return pay >= bet["pay"] - 1e-6 and (line >= bet["line"] if up else line <= bet["line"])


class Follower:
    def __init__(self, folder):
        self.path, self.done_path = folder / "follow.json", folder / "followed.jsonl"
        self.open = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.done = [json.loads(l) for l in self.done_path.read_text().splitlines()] if self.done_path.exists() else []

    def see(self, lg, games, mids, prices, ref, now, chance, american):
        """mids: Kalshi's chance of home/over by (game, market, line). prices: (game, market, line, side, decimal price, book)."""
        shown = defaultdict(list)
        for g, m, line, side, pay, book in prices:
            shown[g, m, side, book].append((line, pay))
        for o in self.open.values():
            if o["league"] != lg or o["game"] not in games:
                continue
            up = o["side"] in ("home", "over")
            if (f := chance(ref, lg, o["game"], o["market"], o["line"])) is not None:
                o["last"], o["seen"] = round(f if up else 1 - f, 4), stamp(now)
            if o["lasted"] is None and now - when(o["at"]) >= LASTS:
                o["lasted"] = any(as_good(o, *x) for x in shown[o["game"], o["market"], o["side"], o["book"]])
        best, off = {}, {b for b, r in self.report().items() if r["stopped"]}
        for g, m, line, side, pay, book in prices:
            key = f"{lg}-{g}-{m}-{book}"
            if key in self.open or book in off or games[g]["start"] - now < LATE:
                continue
            k, f = chance(mids, lg, g, m, line), chance(ref, lg, g, m, line)
            if k is None or f is None:
                continue
            k, f = (k, f) if side in ("home", "over") else (1 - k, 1 - f)
            edge = k * pay - 1
            if .15 <= k <= .85 and LOW <= edge <= HIGH and edge > best.get(key, {"edge": 0})["edge"]:
                best[key] = {"league": lg, "game": g, "market": m, "side": side, "line": line, "book": book, "price": american(pay), "pay": round(pay, 4), "kalshi": round(k, 4), "fair": round(f, 4),
                             "edge": round(edge, 4), "at": stamp(now), "kickoff": stamp(games[g]["start"]), "last": round(f, 4), "seen": stamp(now), "lasted": None}
        self.open |= best

    def close(self, now, games):
        """Settle bets whose game has started; fill in results as games finish. games: ESPN games by (league, id)."""
        for k in [k for k, o in self.open.items() if when(o["kickoff"]) <= now]:
            o = self.open.pop(k)
            self.done.append({**o, "value": worth(o, o["pay"]), "units": None})
        for r in self.done:
            if r["units"] is None and (g := games.get((r["league"], r["game"]))) and g["final"]:
                r["units"] = settle({**r, "vegas": -r["line"] if r["market"] == "spread" else r["line"]}, g["home_score"], g["away_score"])["units"]
        self.path.write_text(json.dumps(self.open, indent=0) + "\n")
        self.done_path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in self.done))

    def report(self):
        out = {}
        for book in BOOKS:
            rows = sorted((r for r in self.done if r["book"] == book), key=lambda r: (r["kickoff"], r["league"], r["game"]))
            by, lasting = defaultdict(list), defaultdict(list)
            for r in rows:
                if r["value"] is not None:
                    by[r["league"], r["game"]].append(r["value"])
                    if r["lasted"]:
                        lasting[r["league"], r["game"]].append(r["value"])
            v = [mean(x) for x in by.values()]
            checks = len(v) // EVERY
            n = checks * EVERY
            kept = [mean(x) for g, x in lasting.items() if g in list(by)[:n]]
            units = [r["units"] for r in rows if r["units"] is not None]
            lasted = [mean(x) for x in lasting.values()]
            out[book] = {"bets": len(rows) + sum(o["book"] == book for o in self.open.values()), "games": len(v), "value": round(mean(v), 2) if v else None,
                         "lasting": len(lasted), "lasting_value": round(mean(lasted), 2) if lasted else None, "settled": len(units), "units": round(sum(units), 2), "next": n + EVERY,
                         "passed": bool(checks and kept) and low(v[:n], NormalDist().inv_cdf(1 - .005 / (checks * (checks + 1)))) > 0 and mean(kept) > 0,
                         "stopped": bool(checks) and -low([-x for x in v[:n]], 1.96) < 0}
        return out
