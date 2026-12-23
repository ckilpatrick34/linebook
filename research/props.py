"""Test 16: sell "yes" on Kalshi player props before the game. Rules: docs/RESEARCH.md, section 16.

python -m research.props list | fetch | score
"""
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from kilbook import espn
from kilbook.data import CACHE
from research.maker import trade
from research.maker_fetch import get

FIRST, LAST = date(2026, 11, 2), date(2026, 12, 22)
SERIES = {"nba": ("KXNBAPTS", "KXNBAREB", "KXNBAAST", "KXNBA3PT"), "nhl": ("KXNHLPTS", "KXNHLGOAL", "KXNHLAST"), "nfl": ("KXNFLRECYDS", "KXNFLRSHYDS", "KXNFLPASSYDS", "KXNFLREC")}
ALIAS = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS", "LAR": "LA", "TB": "TBL", "NJ": "NJD", "SJ": "SJS"}
HOURS, STEP = 3, 40
LIST, PRICES = CACHE / "props_list.json", CACHE / "props_prices.jsonl"


def names(lg, a):
    """Every way Kalshi might write a team's letters."""
    out = {a}
    for k, v in ALIAS.items():
        if a == k and not (lg == "nfl" and k in ("NO", "TB")) and not (lg == "nhl" and k == "UTAH"):
            out.add(v)
    return out | ({"JAC"} if a == "JAX" else set()) | ({"WSH"} if a == "WSH" else set()) | ({"MTL"} if a == "MTL" else set())


def listing():
    days = [FIRST + timedelta(days=i) for i in range((LAST - FIRST).days + 1)]
    out, missed = [], Counter()
    for lg, series in SERIES.items():
        with ThreadPoolExecutor(6) as ex:
            games = {(f"{d:%y%b%d}".upper(), a + h): g for d, gs in zip(days, ex.map(lambda d: espn.scoreboard(lg, d), days)) for g in gs if g["final"] for a in names(lg, g["away_abbr"]) for h in names(lg, g["home_abbr"])}
        for s in series:
            cur, n = "", 0
            while True:
                d = get(f"/markets?status=settled&series_ticker={s}&limit=1000" + (f"&cursor={cur}" if cur else ""))
                for m in d.get("markets", []):
                    tag = m["event_ticker"].split("-")[1]
                    g = games.get((tag[:7], re.sub(r"^\d{4}(?=[A-Z])", "", tag[7:])))
                    n += 1
                    if not g:
                        missed[lg, tag if tag[:7] >= "" else ""] += 1
                    elif m["result"] in ("yes", "no", "scalar") and float(m.get("volume_fp") or 0) > 0:
                        out.append({"ticker": m["ticker"], "league": lg, "series": s, "game": g["id"], "start": int(datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00")).timestamp()),
                                    "worth": 1.0 if m["result"] == "yes" else 0.0 if m["result"] == "no" else float(m["settlement_value_dollars"]), "result": m["result"]})
                cur = d.get("cursor")
                if not cur or not d.get("markets"):
                    break
            print(s, n, "settled", flush=True)
    LIST.write_text(json.dumps(out))
    print(Counter((x["league"], x["result"]) for x in out), "games", {lg: len({x["game"] for x in out if x["league"] == lg}) for lg in SERIES}, "| no game for:", missed.most_common(12))


def fetch():
    todo, have = json.loads(LIST.read_text()), {json.loads(l)["ticker"] for l in open(PRICES)} if PRICES.exists() else set()
    by, v = defaultdict(list), lambda x: None if x is None else round(float(x), 4)
    for x in todo:
        if x["ticker"] not in have:
            by[x["start"]].append(x)
    parts = [(t, xs[i:i + STEP]) for t, xs in sorted(by.items()) for i in range(0, len(xs), STEP)]
    print(len(parts), "requests", flush=True)
    with open(PRICES, "a") as f:
        for i, (t, xs) in enumerate(parts):
            d = get(f"/markets/candlesticks?market_tickers={','.join(x['ticker'] for x in xs)}&start_ts={t - 3600 * (HOURS + 1)}&end_ts={t}&period_interval=1")
            got = {m["market_ticker"]: m["candlesticks"] for m in d.get("markets", [])}
            for x in xs:
                rows = []
                for k in got.get(x["ticker"], []):
                    b, a, p = ({n.removesuffix("_dollars"): z for n, z in (k.get(s) or {}).items()} for s in ("yes_bid", "yes_ask", "price"))
                    rows.append([k["end_period_ts"] - t, v(b.get("close")), v(b.get("high")), v(a.get("close")), v(a.get("low")), v(p.get("low")), v(p.get("high")), float(k.get("volume_fp") or k.get("volume") or 0)])
                f.write(json.dumps({**x, "rows": rows}, separators=(",", ":")) + "\n")
            if i % 100 == 0:
                print(i, "of", len(parts), datetime.fromtimestamp(t).date(), sum(map(len, got.values())), flush=True)


def cents(bets):
    """Average cents per contract with a 95% range, grouped by game."""
    by = defaultdict(lambda: [0, 0.0])
    for g, p in bets:
        by[g][0] += 1
        by[g][1] += p
    n, tot, k = sum(v[0] for v in by.values()), sum(v[1] for v in by.values()), len(by)
    if k < 2:
        return {"contracts": n, "games": k}
    m = tot / n
    se = (sum((p - m * c) ** 2 for c, p in by.values()) * k / (k - 1)) ** .5 / n
    return {"contracts": n, "games": k, "cents": round(100 * m, 2), "lo": round(100 * (m - 1.96 * se), 2), "hi": round(100 * (m + 1.96 * se), 2), "z": round(m / se, 2) if se else None}


def offer(x, side):
    """(price, filled, profit per contract held to the end) for our one offer on this line, or None if it does not qualify."""
    now = [r for r in x["rows"] if r[0] <= -HOURS * 3600]
    if not now or None in (now[-1][1], now[-1][3]):
        return None
    bid, ask = now[-1][1], now[-1][3]
    if not (0 < bid < ask < 1) or ask - bid > .1001 or not .05 <= ask <= .95:
        return None
    step = .01 if ask - bid > .0101 else 0
    price = round(ask - step if side == "sell" else bid + step, 4)
    profit = price - x["worth"] if side == "sell" else x["worth"] - price
    return price, trade(x["rows"], "no", side, HOURS, True) is not None, profit


def score():
    table = {}
    for l in open(PRICES):
        x = json.loads(l)
        for side in ("sell", "buy"):
            if o := offer(x, side):
                table.setdefault((x["league"], side), []).append((x, *o))
    out = {}
    for (lg, side), t in sorted(table.items()):
        taken = [(x["game"], p) for x, _, hit, p in t if hit]
        r = {"offers": len(t), "taken": cents(taken), "not_taken": cents([(x["game"], p) for x, _, hit, p in t if not hit]), "all_lines": cents([(x["game"], p) for x, _, _, p in t])}
        r["by_price"] = {f"{a}-{a + 15}c": cents([(x["game"], p) for x, c, hit, p in t if hit and a <= 100 * c < a + 15]) for a in range(5, 95, 15)}
        r["by_series"] = {s: cents([(x["game"], p) for x, _, hit, p in t if hit and x["series"] == s]) for s in SERIES[lg]}
        out[f"{lg}_{side}"] = r
        print(lg, side, json.dumps(r, indent=1))
    json.dump(out, open("research/props.json", "w"), indent=1)


if __name__ == "__main__":
    {"list": listing, "fetch": fetch, "score": score}[sys.argv[1]]()
