"""Line shopping: compare what several books offer right now with the sharpest one, Pinnacle, and find prices that are too good.

Fair chances come from Pinnacle's own two-way price with its cut removed. We look for better prices at books an American can
use: Bovada and Kalshi (after its fee). DraftKings reaches us through ESPN and may lag, so it is not bet. All read-only public pages, a handful of requests per look.
"""
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from statistics import NormalDist, linear_regression

from . import learn

PIN = "https://guest.api.arcadia.pinnacle.com/0.1/leagues/{}/{}"
BOV = "https://www.bovada.lv/services/sports/event/coupon/events/A/description/{}?marketFilterId=def&preMatchOnly=true&lang=en"
KAL = "https://api.elections.kalshi.com/trade-api/v2/events?series_ticker={}&status=open&with_nested_markets=true&limit=200"
# league: (Pinnacle id, Bovada path, Kalshi prefix)
LEAGUES = {"nba": (487, "basketball/nba", "KXNBA"), "ncaab": (493, "basketball/college-basketball", "KXNCAAMB"), "nfl": (889, "football/nfl", "KXNFL"),
           "cfb": (880, "football/college-football", "KXNCAAF"), "nhl": (1456, "hockey/nhl", "KXNHL")}
RULES = ("shop", "learned")  # the fixed rule, and the one that rewrites itself (learn.py)
LOW, HIGH = .015, .10  # bet between these edges; anything above is a stale or mismatched quote, not a gift
FEE = .07  # Kalshi taker fee: 7% of price times (1 - price), per $1 contract


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kilbook hobby site)"}), timeout=25) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == tries - 1:
                raise
            time.sleep(2 * (i + 1))  # asked to slow down, so slow down


def decimal(a):
    return a / 100 + 1 if a > 0 else 100 / -a + 1


def american(d):
    return round((d - 1) * 100) if d >= 2 else round(-100 / (d - 1))


def fair(a, b):
    """Chance of the first of two outcomes, cut removed by the power method (longshots carry more of the cut)."""
    p, q = 1 / decimal(a), 1 / decimal(b)
    lo, hi = .5, 3.0
    for _ in range(40):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if p ** k + q ** k > 1 else (lo, k)
    return p ** k


def words(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("&", " and ").replace("saint", "st").replace("state", "st")
    return re.sub(r"[^a-z0-9 ]", "", s).strip()


def alike(a, names):
    """How well a book's team name matches any of ESPN's names for a team, 0 to 1."""
    a = words(a)
    return max((1.0 if a == (n := words(x)) else .95 if n.startswith(a + " ") or a.startswith(n + " ") else SequenceMatcher(None, a, n).ratio() for x in names if x), default=0)


def match(games, home, away, when, slack=timedelta(minutes=45)):
    """The one ESPN game with these teams near this time, or None when unsure. The flag says the book lists them the other way round."""
    best = []
    for g in games:
        if abs(g["when"] - when) <= slack:
            for flip, (h, a) in ((False, (home, away)), (True, (away, home))):
                best.append((min(alike(h, g["home_names"]), alike(a, g["away_names"])), flip, g["id"]))
    best.sort(key=lambda x: -x[0])
    if not best or best[0][0] < .8 or len(best) > 1 and best[1][0] > best[0][0] - .05:
        return None
    return best[0][2], best[0][1]


# How many points past Pinnacle's last listed number we trust the estimate. Football spreads and hockey are too lumpy (docs/RESEARCH.md, section 9).
REACH = {(lg, m): r for lg, m, r in (("nba", "spread", 3), ("ncaab", "spread", 3), ("nba", "total", 6), ("ncaab", "total", 6), ("nfl", "total", 6), ("cfb", "total", 6))}


def chance(ref, lg, game, market, line, near=9):
    """Pinnacle's chance of home or over at this number. If it no longer lists the number, read it off the ones it does: win chance falls along a bell
    curve as the number moves, so fit a straight line through the nearest few on that scale. None if there is too little to go on."""
    if f := ref.get((game, market, line)):
        return f[0]
    listed = sorted(((n, f[0]) for (g, m, n), f in ref.items() if g == game and m == market), key=lambda x: abs(x[0] - line))[:near]
    if len(listed) < 3 or abs(listed[0][0] - line) > REACH.get((lg, market), -1):
        return None
    bell = NormalDist()
    slope, base = linear_regression([n for n, _ in listed], [bell.inv_cdf(p) for _, p in listed])
    return bell.cdf(base + slope * line) if slope * (1 if market == "spread" else -1) > 0 else None


utc = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))


def pinnacle(lg, games):
    """{(game, market, line): (chance of home/over, chance of away/under, both prices)}. Spread lines are the home team's handicap."""
    ids = {}
    for m in get(PIN.format(LEAGUES[lg][0], "matchups")):
        if m.get("type") == "matchup" and not m.get("parent") and not m.get("isLive") and m.get("units", "Regular") == "Regular":
            t = {p["alignment"]: p["name"] for p in m["participants"]}
            if {"home", "away"} <= t.keys() and (hit := match(games, t["home"], t["away"], utc(m["startTime"]))):
                ids[m["id"]] = hit
    out = {}
    for m in get(PIN.format(LEAGUES[lg][0], "markets/straight")):
        if m["matchupId"] in ids and m["period"] == 0 and m.get("status") == "open" and m["type"] in ("moneyline", "spread", "total"):
            g, flip = ids[m["matchupId"]]
            p = {x.get("designation"): x for x in m["prices"]}
            if m["type"] == "total" and {"over", "under"} <= p.keys():
                a, b, line = p["over"], p["under"], p["over"]["points"]
            elif m["type"] != "total" and {"home", "away"} <= p.keys() and len(p) == 2:
                a, b = (p["away"], p["home"]) if flip else (p["home"], p["away"])
                line = a["points"] if m["type"] == "spread" else 0
            else:
                continue
            f = fair(a["price"], b["price"])
            if 1 < 1 / decimal(a["price"]) + 1 / decimal(b["price"]) < 1.12:
                out[g, m["type"], line] = (f, 1 - f, a["price"], b["price"], not m.get("isAlternate"))
    return out


def bovada(lg, games):
    for block in get(BOV.format(LEAGUES[lg][1])):
        for e in block["events"]:
            t = {("home" if c["home"] else "away"): c["name"] for c in e.get("competitors", [])}
            clean = lambda s: re.sub(r"\s*\(#?\d+\)$", "", s)
            if len(t) != 2 or e.get("live") or not (hit := match(games, clean(t["home"]), clean(t["away"]), datetime.fromtimestamp(e["startTime"] / 1000, timezone.utc))):
                continue
            for m in (m for d in e["displayGroups"] for m in d["markets"] if m["period"].get("main") and m.get("status") == "O"):
                kind = {"Point Spread": "spread", "Puck Line": "spread", "Moneyline": "moneyline", "Total": "total"}.get(m["description"])
                for o in m["outcomes"] if kind else ():
                    pr, side = o["price"], {"H": "home", "A": "away", "O": "over", "U": "under"}.get(o.get("type"))
                    if not side or not pr.get("american") or pr.get("handicap2"):  # split lines pay in halves
                        continue
                    if hit[1] and side in ("home", "away"):
                        side = "away" if side == "home" else "home"
                    line = 0 if kind == "moneyline" else float(pr["handicap"]) * (-1 if kind == "spread" and side == "away" else 1) + 0.0
                    yield hit[0], kind, line, side, decimal(100 if pr["american"] == "EVEN" else int(pr["american"])), "Bovada"


def kalshi(lg, games):
    """Prices to buy yes or no right now, fee included. Only offers with at least $100 behind them count."""
    for kind, tail in (("moneyline", "GAME"), ("spread", "SPREAD"), ("total", "TOTAL")):
        time.sleep(.5)
        for e in get(KAL.format(LEAGUES[lg][2] + tail))["events"]:
            teams = re.split(r" vs\.? | at ", e["title"].split(":")[0])
            if len(teams) != 2 or not e["markets"]:
                continue
            tag = e["event_ticker"].split("-")[1][:7]  # 26DEC22, a US date
            day = datetime.strptime(tag, "%y%b%d").date()
            near = [g for g in games if (g["when"] - timedelta(hours=5)).date() == day]
            if not (hit := match([{**g, "when": g["when"].replace(year=2000, month=1, day=1, hour=0, minute=0)} for g in near], teams[1], teams[0], datetime(2000, 1, 1, tzinfo=timezone.utc))):
                continue
            g = next(x for x in near if x["id"] == hit[0])
            for m in e["markets"]:
                if kind == "total":
                    yes, no, line = "over", "under", m.get("floor_strike")
                else:
                    who = m["yes_sub_title"].split(" wins by")[0]
                    h, a = alike(who, g["home_names"]), alike(who, g["away_names"])
                    if abs(h - a) < .1:
                        continue
                    yes, no = ("home", "away") if h > a else ("away", "home")
                    line = 0 if kind == "moneyline" else (-1 if yes == "home" else 1) * m["floor_strike"]
                if line is None or m.get("status") != "active":
                    continue
                bid, ask = float(m.get("yes_bid_dollars") or 0), float(m.get("yes_ask_dollars") or 0)
                if 0 < bid < ask <= bid + .0401:
                    yield hit[0], kind, line, yes, (bid + ask) / 2, "middle"  # a chance, not a price for sale
                if 0 < bid < ask < 1 and ask - bid <= .1001:  # joining the best posted price on either side (post.py)
                    yield hit[0], kind, line, yes, (bid, m["ticker"], True, (bid + ask) / 2), "post"
                    yield hit[0], kind, line, no, (round(1 - ask, 4), m["ticker"], False, 1 - (bid + ask) / 2), "post"
                for side, ask, size in ((yes, m.get("yes_ask_dollars"), m.get("yes_ask_size_fp")), (no, m.get("no_ask_dollars"), m.get("yes_bid_size_fp"))):
                    c = float(ask or 0)
                    if .05 <= c <= .95 and float(size or 0) * c >= 100:
                        yield hit[0], kind, line, side, 1 / (c + FEE * c * (1 - c)), "Kalshi"


DOWN = (urllib.error.URLError, TimeoutError, KeyError, ValueError, TypeError)


def offers(source, lg, games):
    """One book's prices, or none if it is down: the other book still counts."""
    try:
        return list(source(lg, games))
    except DOWN as e:
        print(f"shop: {lg} without {source.__name__}, {type(e).__name__}: {e}")
        return []


def look(lg, games, posts=None, raw=None):
    """raw, if given, collects Kalshi's middle prices and every slower book's offer, for follow.py. Every offer that can be checked against Pinnacle at the same number: game, market, line, side, book, price, edge."""
    games = [{**g, "when": utc(g["kickoff"])} for g in games]
    with ThreadPoolExecutor(3) as ex:
        ref, *found = [f.result() for f in [ex.submit(pinnacle, lg, games)] + [ex.submit(offers, s, lg, games) for s in (bovada, kalshi)]]
    out, mid = [], {}
    if raw is not None:
        raw["prices"] = [o for o in found[0]] + [(g["id"], kind, line, side, decimal(p), "DraftKings") for g in games for kind, line, side, p in g.get("dk", [])]
        raw["mids"] = {(g, kind, line): (x if side in ("home", "over") else 1 - x,) for g, kind, line, side, x, book in found[1] if book == "middle"}
    for g, kind, line, side, x, book in found[1]:
        if book == "middle":
            mid[g, kind, line] = x if side in ("home", "over") else 1 - x
        elif book == "post" and posts is not None:
            posts.append({"game": g, "market": kind, "line": line, "side": side, "price": x[0], "ticker": x[1], "yes": x[2], "mid": x[3]})
    for g, kind, line, side, d, book in (o for f in found for o in f if o[5] not in ("middle", "post")):
        if r := ref.get((g, kind, line)):
            p = r[0] if side in ("home", "over") else r[1]
            if .15 <= p <= .85:
                k = mid.get((g, kind, line))
                kal = None if k is None else round((k if side in ("home", "over") else 1 - k) * d - 1, 4)
                out.append({"game": g, "market": kind, "line": line, "side": side, "book": book, "price": american(d), "fair": round(p, 4), "edge": round(p * d - 1, 4), "main": r[4], "kal": kal})
    return out, ref


def best(found):
    """At most one bet per game: the largest believable edge."""
    top = {}
    for o in found:
        if LOW <= o["edge"] <= HIGH and o["edge"] > top.get(o["game"], {"edge": 0})["edge"]:
            top[o["game"]] = o
    return top


def lock(lg, g, o, rule):
    line = o["line"]
    return {"type": "lock", "id": f"{lg}-{g['id']}-{rule}", "rule": rule, "league": lg, "game": g["id"], "kickoff": g["kickoff"], "home": g["home_name"], "away": g["away_name"],
            "market": o["market"], "side": o["side"], "line": line, "ours": o["fair"], "vegas": -line + 0.0 if o["market"] == "spread" else line,
            "gap": o["edge"], "price": o["price"], "flag": True, "early": False, "book": o["book"]}


def stopped(rows):
    """The fixed rule's own stop, set before its first pick: worth below zero with 95% confidence after 100 graded picks."""
    ids = {r["id"] for r in rows if r["type"] == "lock" and r.get("rule") == "shop"}
    v = [r["value"] for r in rows if r["type"] == "grade" and r["id"] in ids and r.get("value") is not None]
    return len(v) >= 100 and -learn.low([-x for x in v], 1.96) < 0


def run(games, rows, now, last, learner=None, poster=None, follower=None, edge=None):
    """(new lock rows, latest Pinnacle chance for every open pick). games: ESPN games not started yet; last: the saved chances."""
    have = {r["id"]: r for r in rows if r["type"] == "lock" and r.get("rule") in RULES}
    graded = {r["id"] for r in rows if r["type"] == "grade"}
    keep = {k: v for k, v in last.items() if k in have and k not in graded}
    locks, off = [], stopped(rows)
    for lg in LEAGUES:
        soon = {g["id"]: g for g in games if g["league"] == lg and utc(g["kickoff"]) - now > timedelta(minutes=6)}
        if not soon:
            continue
        try:
            found, ref = look(lg, soon.values(), posts := [], raw := {})
        except DOWN as e:  # no Pinnacle, no comparison; the rest of the pass goes on
            print(f"shop: {lg} skipped, {type(e).__name__}: {e}")
            continue
        for pid, r in have.items():
            if r["league"] == lg and r["game"] in soon and (f := chance(ref, lg, r["game"], r["market"], r["line"])) is not None:
                keep[pid] = {"fair": round(f if r["side"] in ("home", "over") else 1 - f, 4), "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if not off:
            locks += [lock(lg, soon[gid], o, "shop") for gid, o in best(found).items()]
        starts = {k: {**g, "start": utc(g["kickoff"])} for k, g in soon.items()}
        if poster:
            poster.see(lg, starts, posts, ref, now, chance)
        if follower:
            follower.see(lg, starts, raw["mids"], raw["prices"], ref, now, chance, american)
        if edge and lg == "nhl":
            try:
                edge.see(starts, [(g, side, pay, b) for g, m, _, side, pay, b in raw["prices"] if m == "moneyline"] + [(o["game"], o["side"], decimal(o["price"]), o["book"]) for o in found if o["market"] == "moneyline"], ref, now, decimal)
            except (ValueError, KeyError) as e:
                print(f"nhl edge: skipped, {type(e).__name__}: {e}")
        if learner:
            learner.see(lg, starts, found, ref, now, chance)
    if learner:
        by_id = {(g["league"], g["id"]): g for g in games}
        locks += [lock(r["league"], by_id[r["league"], r["game"]], {**r, "edge": round(r["pred"] / 100, 4)}, "learned") for r in learner.bets()]
        learner.close(now, decimal)
    if poster:
        poster.close(now)
    seen = set(have)
    locks = [r for r in locks if r["id"] not in seen and not seen.add(r["id"])]
    return locks, keep


def grade(r, home, away, last):
    """Result at the price taken, and what the bet was worth at Pinnacle's last price before the start."""
    d = {"spread": home - away - r["vegas"], "total": home + away - r["vegas"], "moneyline": home - away}[r["market"]] * (1 if r["side"] in ("home", "over") else -1)
    pay = decimal(r["price"])
    f = last.get(r["id"])
    return {"home": home, "away": away, "close": f and f["fair"], "result": "P" if d == 0 else "W" if d > 0 else "L", "units": 0.0 if d == 0 else round(pay - 1, 4) if d > 0 else -1.0,
            "clv": None, "value": round(100 * (f["fair"] * pay - 1), 2) if f else None, "seen": f and f["at"]}
