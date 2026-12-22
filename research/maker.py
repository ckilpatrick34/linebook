"""Test 10: post a price on Kalshi and wait. Rules: docs/RESEARCH.md, section 10. `python -m research.maker choose|score`."""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPLIT = {"KXMLBTOTAL": "2026-06-01", "KXMLBSPREAD": "2026-06-01", "KXNHLTOTAL": "2026-09-01"}


def trade(rows, result, side, hours, better, fee=0.0):
    """Post at `hours` before the start, leave it, settle. Returns (cost, profit) per contract, None if there was no price or it never filled.
    rows: [seconds to start, bid close, bid high, ask close, ask low, lowest trade, highest trade, volume]."""
    now = [r for r in rows if r[0] <= -hours * 3600]
    if not now or None in (now[-1][1], now[-1][3]):
        return None
    bid, ask = now[-1][1], now[-1][3]
    if not (0 < bid < ask < 1) or ask - bid > .10:  # an empty book is not a market
        return None
    step = .01 if better and ask - bid > .0101 else 0
    price = round(ask - step if side == "sell" else bid + step, 4)
    later = [r for r in rows if r[0] > now[-1][0] and r[0] <= 0 and r[0] > -hours * 3600]
    if side == "sell":
        hit = any((r[6] is not None and r[6] >= price + .0099) or (r[2] is not None and r[2] >= price) for r in later)
    else:
        hit = any((r[5] is not None and r[5] <= price - .0099) or (r[4] is not None and r[4] <= price) for r in later)
    if not hit:
        return None
    cost = 1 - price if side == "sell" else price
    won = (result == "no") if side == "sell" else (result == "yes")
    return cost, (1 if won else 0) - cost - fee * price * (1 - price)


def stats(bets):
    """Return per dollar at risk with a 95% range, grouped by game."""
    by = defaultdict(lambda: [0.0, 0.0])
    for g, c, p in bets:
        by[g][0] += c
        by[g][1] += p
    cost, profit = sum(v[0] for v in by.values()), sum(v[1] for v in by.values())
    if not cost or len(by) < 2:
        return None
    roi = profit / cost
    se = math.sqrt(sum((p - roi * c) ** 2 for c, p in by.values()) * len(by) / (len(by) - 1)) / cost
    return {"fills": len(bets), "games": len(by), "roi": round(100 * roi, 2), "lo": round(100 * (roi - 1.96 * se), 2), "hi": round(100 * (roi + 1.96 * se), 2)}


def load(series, new):
    for line in open(ROOT / ".cache" / f"kalshi_{series}.jsonl"):
        x = json.loads(line)
        if (x["date"] >= SPLIT[series]) == new:
            yield x


def grid(series):
    offsets = [None] if series == "KXMLBSPREAD" else [0, 1 if series == "KXNHLTOTAL" else 2]
    return [(side, off, h, b) for side in ("sell", "buy") for off in offsets for h in (6, 3, 1) for b in (False, True)]


def run(games, rule):
    side, off, h, b = rule
    tried, bets = 0, []
    for x in games:
        if x["offset"] == off:
            tried += 1
            if t := trade(x["rows"], x["result"], side, h, b):
                bets.append((x["game"], *t))
    return {"tried": tried, **(stats(bets) or {"fills": len(bets)})}


if __name__ == "__main__":
    path = ROOT / "research" / "maker.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    for series in SPLIT:
        if not (ROOT / ".cache" / f"kalshi_{series}.jsonl").exists():
            continue
        if sys.argv[1] == "choose":
            old = list(load(series, False))
            table = [(r, run(old, r)) for r in grid(series)]
            for r, s in table:
                print(series, r, s)
            ok = [(r, s) for r, s in table if s["fills"] >= 300]
            if ok:
                r, s = max(ok, key=lambda x: x[1]["lo"])
                saved[series] = {"rule": r, "older": s}
                print("CHOSEN", series, r, s)
        elif series in saved and "unseen" not in saved[series]:
            saved[series]["unseen"] = run(load(series, True), tuple(saved[series]["rule"]))
            print(series, saved[series])
    path.write_text(json.dumps(saved, indent=1) + "\n")
