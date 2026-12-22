"""Test 7 in docs/RESEARCH.md.  usage: shop.py [score]"""
import json, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import brentq
ROOT = Path(__file__).resolve().parent.parent
LEAGUES = "nba ncaab nhl mlb epl champ league1 laliga bundesliga seriea ligue1 eredivisie portugal turkey mls ligamx brazil".split()
SOCCER = set(LEAGUES[4:]); SPLIT = "2023-07-01"
dec = lambda a: a / 100 + 1 if a > 0 else 100 / -a + 1


def fair(d):
    q = 1 / np.array(d)
    if not 1 < q.sum() < 1.25: return None
    return q ** brentq(lambda k: (q ** k).sum() - 1, .3, 5)


def rows(lg):
    out = []
    for x in {x["id"]: x for x in map(json.loads, open(ROOT / f".cache/espn_{lg}.jsonl"))}.values():
        if len(x["books"]) < 7 or x["home_score"] is None: continue
        diff, tot = x["home_score"] - x["away_score"], x["home_score"] + x["away_score"]
        quotes = defaultdict(list)  # (market, line) -> [(book, decimal prices, fair chances)]
        for b in x["books"]:
            if b["book"].lower() in ("consensus", "teamrankings", "accuscore", "numberfire"): continue  # not sportsbooks
            for m, line, ks in (("result", 0, ("hml", "dml", "aml") if lg in SOCCER else ("hml", "aml")), ("spread", b.get("spread"), ("hs", "as")), ("total", b.get("total"), ("op", "up"))):
                if line is None or not all(b.get(k) for k in ks) or any(abs(b[k]) < 100 for k in ks): continue
                d = [dec(b[k]) for k in ks]; f = fair(d)
                if f is not None: quotes[m, line].append((b["book"], d, f))
        best = {}
        for (m, line), q in quotes.items():
            if len(q) < 6: continue
            for i, (n, d, _) in enumerate(q):
                p = np.median([f for j, (_, _, f) in enumerate(q) if j != i], 0)
                for s, (pr, c) in enumerate(zip(d, p)):
                    if m not in best or c * pr - 1 > best[m][0]: best[m] = (c * pr - 1, n, line, s, pr, c)
        for m, (ev, n, line, s, pr, c) in best.items():
            if m == "result": w = {0: diff > 0, len(ks3) - 1: diff < 0}.get(s, diff == 0) if (ks3 := range(3 if lg in SOCCER else 2)) else 0; push = lg not in SOCCER and diff == 0
            elif m == "spread": v = (diff + line) * (1 if s == 0 else -1); w, push = v > 0, v == 0
            else: v = (tot - line) * (1 if s == 0 else -1); w, push = v > 0, v == 0
            out.append((lg, x["id"], x["date"][:10], m, ev, n, pr, c, 0. if push else pr - 1 if w else -1.))
    return out


def show(t, tag):
    if not len(t): return print(tag, "none")
    u = t.units; se = u.std() / len(u) ** .5
    r = {"bets": len(t), "won": int((u > 0).sum()), "lost": int((u < 0).sum()), "units": round(float(u.sum()), 1), "roi": round(100 * float(u.mean()), 1), "lo": round(100 * float(u.mean() - 1.96 * se), 1), "hi": round(100 * float(u.mean() + 1.96 * se), 1), "promised": round(100 * float(t.ev.mean()), 1)}
    print(tag, r); return r


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: d = pd.DataFrame([r for x in ex.map(rows, LEAGUES) for r in x], columns="league id date market ev book price chance units".split())
    old, new = d[d.date < SPLIT], d[d.date >= SPLIT]; print("candidates", len(old), len(new))
    grid = {t: show(old[old.ev.between(t, .10)], f"  old {t}") for t in (.01, .02, .03, .04, .05)}
    show(old[old.ev > .10], "  old above 10% (not bet)")
    ok = {t: r for t, r in grid.items() if r and r["bets"] >= 200}; flag = max(ok, key=lambda t: ok[t]["units"]); print("threshold", flag)
    o = old[old.ev.between(flag, .10)]
    for k in ("market", "league"): [show(g, f"    old {n}") for n, g in o.groupby(k) if len(g) > 40]
    if "score" in sys.argv:
        n = new[new.ev.between(flag, .10)]; r = show(n, "NEW")
        parts = {k: {a: show(g, f"    new {a}") for a, g in n.groupby(k) if len(g) > 40} for k in ("market", "league", "book")}
        (ROOT / "research/shop.json").write_text(json.dumps({"flag": flag, "old": grid[flag], "new": r, **parts}, indent=1) + "\n")
