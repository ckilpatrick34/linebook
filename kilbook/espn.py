"""Schedules, scores and sportsbook lines from ESPN's public JSON (no key needed)."""
import json
import time
import urllib.error
import urllib.request

SITE = "https://site.api.espn.com/apis/site/v2/sports/football/{}/scoreboard?limit=300&dates={}{}"
CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/{}/events/{}/competitions/{}/odds?limit=50"
LEAGUE = {"nfl": "nfl", "cfb": "college-football"}


def _json(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kilbook"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError) as e:
            if getattr(e, "code", 500) < 500 and e.code != 429 or i == tries - 1:
                raise
            time.sleep(2 ** i * 2)


def _num(v):
    try:
        return float(str(v).lstrip("ou+") if not str(v).startswith("-") else v)
    except (TypeError, ValueError):
        return None


def _price(side, key):
    """American price from an odds block; EVEN means +100."""
    v = ((side or {}).get(key) or {}).get("american") if isinstance((side or {}).get(key), dict) else (side or {}).get(key)
    return 100 if str(v).upper() == "EVEN" else (int(_num(v)) if _num(v) is not None else None)


def odds(league, event):
    """Main pregame line: {book, spread (positive = home favoured), total, prices, open_*}. None if nothing posted."""
    try:
        items = _json(CORE.format(LEAGUE[league], event, event)).get("items", [])
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    items = [o for o in items if "live" not in o.get("provider", {}).get("name", "").lower()]
    items = [o for o in items if o.get("spread") is not None or o.get("overUnder") is not None]
    if not items:
        return None
    o = min(items, key=lambda o: (o["provider"]["name"].replace(" ", "").lower() != "draftkings", o["provider"].get("priority", 9)))
    h, a = o.get("homeTeamOdds") or {}, o.get("awayTeamOdds") or {}
    ho = ((h.get("open") or {}).get("pointSpread") or {}).get("american")
    return {"book": o["provider"]["name"],
            "spread": None if o.get("spread") is None else -float(o["spread"]) + 0.0,
            "total": None if o.get("overUnder") is None else float(o["overUnder"]),
            "home_price": _price(h, "spreadOdds"), "away_price": _price(a, "spreadOdds"),
            "over_price": _price(o, "overOdds"), "under_price": _price(o, "underOdds"),
            "open_spread": None if _num(ho) is None else -_num(ho) + 0.0,
            "open_total": _num(((o.get("open") or {}).get("total") or {}).get("american"))}


def scoreboard(league, day):
    """Games on one US Eastern date (datetime.date)."""
    d = _json(SITE.format(LEAGUE[league], day.strftime("%Y%m%d"), "&groups=80" if league == "cfb" else ""))
    out = []
    for e in d.get("events", []):
        c = e["competitions"][0]
        t = {x["homeAway"]: x for x in c["competitors"]}
        s = c["status"]["type"]
        final = bool(s.get("completed")) and s.get("name") == "STATUS_FINAL"
        out.append({"id": e["id"], "kickoff": c.get("date") or e["date"], "tbd": c.get("timeValid") is False,
                    "status": s.get("name"), "state": s["state"], "final": final, "neutral": int(bool(c.get("neutralSite"))),
                    "season": e["season"]["year"], "note": ((c.get("notes") or [{}])[0]).get("headline", ""),
                    **{f"{k}_{f}": v for k in ("home", "away") for f, v in {
                        "id": t[k]["team"]["id"], "abbr": t[k]["team"].get("abbreviation"),
                        "name": t[k]["team"].get("shortDisplayName") or t[k]["team"]["displayName"],
                        "score": int(t[k]["score"]) if final else None}.items()}})
    return out
