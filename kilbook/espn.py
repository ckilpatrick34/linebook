"""Schedules, scores and sportsbook lines from ESPN's public JSON (no key needed)."""
from collections import Counter
import hashlib
import json
from datetime import datetime, timezone
import time
import urllib.error
import urllib.request

SITE = "https://site.api.espn.com/apis/site/v2/sports/{}/{}/scoreboard?limit=400&dates={}{}"
CORE = "https://sports.core.api.espn.com/v2/sports/{}/leagues/{}/events/{}/competitions/{}/odds?limit=50"
LEAGUE = {"nfl": ("football", "nfl"), "cfb": ("football", "college-football"), "nba": ("basketball", "nba"), "ncaab": ("basketball", "mens-college-basketball"), "wcbb": ("basketball", "womens-college-basketball"),
          "wnba": ("basketball", "wnba"), "nhl": ("hockey", "nhl"), "mlb": ("baseball", "mlb")}
GROUPS = {"cfb": "&groups=80", "ncaab": "&groups=50", "wcbb": "&groups=50"}  # every top-division game, not just ranked teams'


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
        items = _json(CORE.format(*LEAGUE[league], event, event)).get("items", [])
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


def _american(o, *keys):
    for k in keys:
        o = o.get(k) if isinstance(o, dict) else None
    v = o.get("american") if isinstance(o, dict) else o
    return 100.0 if str(v).upper() == "EVEN" else _num(v)


def books(league, event):
    """Every sportsbook's current and opening numbers for a game, in the layout research/fetch_espn.py stores."""
    try:
        items = _json(CORE.format(*LEAGUE[league], event, event)).get("items", [])
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    out = []
    for o in items:
        h, a, n = o.get("homeTeamOdds") or {}, o.get("awayTeamOdds") or {}, o["provider"]["name"]
        if "live" in n.lower():
            continue
        x = {"book": n, "spread": o.get("spread"), "total": o.get("overUnder"), "op": o.get("overOdds"), "up": o.get("underOdds"),
             "hs": h.get("spreadOdds"), "as": a.get("spreadOdds"), "hml": h.get("moneyLine"), "aml": a.get("moneyLine"),
             "o_spread": _american(h, "open", "pointSpread"), "o_hs": _american(h, "open", "spread"), "o_as": _american(a, "open", "spread"),
             "o_hml": _american(h, "open", "moneyLine"), "o_aml": _american(a, "open", "moneyLine"),
             "o_total": _american(o, "open", "total"), "o_op": _american(o, "open", "over"), "o_up": _american(o, "open", "under")}
        out.append({k: v for k, v in x.items() if v is not None})
    return out


def draftkings(c):
    """DraftKings' current prices on a scoreboard game: [(market, line, side, American price)]. ESPN calls the current price "close"."""
    o, out = next((o for o in c.get("odds") or [] if o and (o.get("provider") or {}).get("name") == "DraftKings"), {}), []
    for kind, field in (("moneyline", "moneyline"), ("spread", "pointSpread"), ("total", "total")):
        for side, x in (o.get(field) or {}).items():
            x = x.get("close") if side in ("home", "away", "over", "under") and isinstance(x, dict) else None
            if not x:
                continue
            try:
                line = 0.0 if kind == "moneyline" else float({"PK": "0", "EVEN": "0"}.get(x["line"].upper(), x["line"].lstrip("ouOU")))
                price = 100 if x["odds"].upper() == "EVEN" else int(x["odds"])
            except (KeyError, ValueError, AttributeError):  # OFF, or nothing posted
                continue
            if abs(price) >= 100:
                out.append((kind, (-line if kind == "spread" and side == "away" else line) + 0.0, side, price))
    return out


def _winner_source(e, c, teams, received):
    """Evidence for one display. ESPN supplies no per-side source clock here."""
    odds = c.get("odds") or []
    source = dict(feed="espn_scoreboard", received_at=received, source_at=None,
                  input_sha256=hashlib.sha256(json.dumps(e, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
    if (c.get("id") != e["id"] or len(e["competitions"]) != 1 or len(c["competitors"]) != 2
            or c.get("date") != e.get("date") or c.get("timeValid") is not True):
        return dict(source, reason="event_mismatch")
    rows = [o for o in odds if o and ((o.get("provider") or {}).get("name") == "DraftKings"
                                     or str((o.get("provider") or {}).get("id")) == "100")]
    if not rows:
        return dict(source, reason="book_missing" if odds else "no_odds")
    if len(rows) != 1:
        return dict(source, reason="duplicate_book")
    o = rows[0]
    if str(o["provider"].get("id")) != "100" or o["provider"].get("name") != "DraftKings":
        return dict(source, reason="provider_mismatch")
    source.update(book="DraftKings", provider_id="100")
    for side in ("home", "away"):
        team = (o.get(side + "TeamOdds") or {}).get("team") or {}
        if team.get("id") != teams[side]["team"]["id"]:
            return dict(source, reason="team_mismatch")
        item = (o.get("moneyline") or {}).get(side)
        close = item.get("close") if isinstance(item, dict) else None
        price = close.get("odds") if isinstance(close, dict) else None
        if price is None or price == "OFF":
            return dict(source, reason=side + ("_off" if price else "_missing"))
        if not isinstance(price, str) or (price.upper() != "EVEN" and not price.removeprefix("+").removeprefix("-").isdigit()):
            return dict(source, reason="invalid_price")
    return dict(source, reason=None)


def scoreboard(league, day):
    """Games on one US Eastern date (datetime.date)."""
    d = _json(SITE.format(*LEAGUE[league], day.strftime("%Y%m%d"), GROUPS.get(league, "")))
    received = datetime.now(timezone.utc).isoformat()
    counts = Counter(e["id"] for e in d.get("events", []))
    out, sp = [], lambda x: (x.get("probables") or [{}])[0].get("athlete") or {}
    for e in d.get("events", []):
        c = e["competitions"][0]
        t = {x["homeAway"]: x for x in c["competitors"]}
        if len(t) != 2:
            continue
        s = c["status"]["type"]
        final = bool(s.get("completed")) and s.get("name") == "STATUS_FINAL"
        source = _winner_source(e, c, t, received) if s["state"] == "pre" else None
        if source and counts[e["id"]] != 1:
            source["reason"] = "duplicate_event"
        out.append({"id": e["id"], "kickoff": c.get("date") or e["date"], "tbd": c.get("timeValid") is False,
                    "status": s.get("name"), "state": s["state"], "final": final, "dk": draftkings(c),
                    "winner_source": source, "neutral": int(bool(c.get("neutralSite"))),
                    "season": e["season"]["year"], "stype": e["season"].get("type"), "day": day.isoformat(), "note": ((c.get("notes") or [{}])[0]).get("headline", ""),
                    **{f"{k}_{f}": v for k in ("home", "away") for f, v in {
                        "id": t[k]["team"]["id"], "abbr": t[k]["team"].get("abbreviation"),
                        "name": t[k]["team"].get("shortDisplayName") or t[k]["team"]["displayName"],
                        "names": [t[k]["team"].get(f) for f in ("location", "displayName", "shortDisplayName", "name", "abbreviation")],
                        "score": int(t[k]["score"]) if final else None,
                        "sp": sp(t[k]).get("id"), "sp_name": sp(t[k]).get("displayName")}.items()}})
    return out
