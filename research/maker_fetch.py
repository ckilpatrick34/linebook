"""Test 10 data: one-minute Kalshi history for the last day before each game. Resumable; stays in .cache (never published)."""
import calendar
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
API = "https://api.elections.kalshi.com/trade-api/v2"
SERIES = {"KXMLBTOTAL": ("mlb", "2025-03", 2), "KXMLBSPREAD": ("mlb", "2025-03", None), "KXNHLTOTAL": ("nhl", "2025-09", 1)}


def get(path):
    for i in range(40):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + path, headers={"User-Agent": "kilbook research"}), timeout=60) as r:
                left, cost = float(r.headers.get("x-ratelimit-remaining") or 100), float(r.headers.get("x-ratelimit-cost") or 50)
                if left < 2 * cost:  # Kalshi publishes its allowance (600, refilled at about 200 a second); stay inside it
                    time.sleep((2 * cost - left) / 180)
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            if e.code != 429 and e.code < 500:
                raise
            time.sleep(float(e.headers.get("x-ratelimit-reset") or 2) / 2)
            continue
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(2 * (i + 1))
    raise SystemExit("Kalshi keeps refusing")


def listing(series):
    out = {}
    for base in ("/historical/markets?", "/markets?status=settled&"):
        cur = ""
        while True:
            d = get(f"{base}series_ticker={series}&limit=1000" + (f"&cursor={cur}" if cur else ""))
            for m in d.get("markets", []):
                if m.get("result") in ("yes", "no"):
                    out[m["ticker"]] = {k: m.get(k) for k in ("ticker", "event_ticker", "floor_strike", "result", "yes_sub_title", "title", "rules_primary")} | {"old": base.startswith("/hist")}
            cur = d.get("cursor")
            if not cur or not d.get("markets"):
                break
    return list(out.values())


def plan(series):
    lg, since, up = SERIES[series]
    path = CACHE / f"kalshi_{series}_list.json"
    if not path.exists():
        path.write_text(json.dumps(listing(series)))
    events = defaultdict(list)
    for m in json.loads(path.read_text()):
        events[m["event_ticker"]].append(m)
    games = defaultdict(list)
    for line in open(CACHE / f"espn_{lg}.jsonl"):
        g = json.loads(line)
        if g["date"] >= since:
            t = datetime.fromisoformat(g["date"].replace("Z", "+00:00"))
            games[(t - timedelta(hours=5)).date()].append({**g, "when": t, "home_names": [g["home_name"]], "away_names": [g["away_name"]]})
    todo, missed = [], 0
    for ev, ms in events.items():
        g = pick(ev, ms, games, lg)
        if not g:
            missed += 1
            continue
        if up is None:
            want = [m for m in ms if m["floor_strike"] == 1.5]
        else:
            opens = [b.get("o_total") or b.get("total") for b in g["books"]]
            opens = sorted(x for x in opens if x)
            if not opens:
                continue
            mid = min((m["floor_strike"] for m in ms), key=lambda k: (abs(k - opens[len(opens) // 2]), k))
            want = [m for m in ms if m["floor_strike"] in (mid, mid + up)]
            for m in want:
                m["offset"] = m["floor_strike"] - mid
        todo += [{"ticker": m["ticker"], "event": m["event_ticker"], "game": g["id"], "date": g["date"], "strike": m["floor_strike"], "offset": m.get("offset"), "team": m["yes_sub_title"], "result": m["result"], "old": m["old"], "series": series} for m in want]
    print(series, len(events), "events,", missed, "not matched to a game,", len(todo), "contracts to fetch", flush=True)
    return sorted(todo, key=lambda x: x["date"])


def fetch(todo, out):
    """One request per contract. Only bid, ask and trade range per minute are kept."""
    done = {json.loads(l)["ticker"] for l in open(out)} if out.exists() else set()
    v = lambda x: None if x is None else round(float(x), 4)
    with open(out, "a") as f:
        for i, x in enumerate(x for x in todo if x["ticker"] not in done):
            end = calendar.timegm(datetime.fromisoformat(x["date"].replace("Z", "+00:00")).utctimetuple())
            q = f"start_ts={end - 24 * 3600}&end_ts={end}&period_interval=1"
            c = get(f"/historical/markets/{x['ticker']}/candlesticks?{q}" if x["old"] else f"/series/{x['series']}/markets/{x['ticker']}/candlesticks?{q}").get("candlesticks", [])
            rows = []
            for k in c:
                b, a, p = ({n.removesuffix("_dollars"): z for n, z in (k.get(s) or {}).items()} for s in ("yes_bid", "yes_ask", "price"))
                rows.append([k["end_period_ts"] - end, v(b.get("close")), v(b.get("high")), v(a.get("close")), v(a.get("low")), v(p.get("low")), v(p.get("high")), float(k.get("volume") or k.get("volume_fp") or 0)])
            f.write(json.dumps({**x, "rows": rows}, separators=(",", ":")) + "\n")
            if i % 500 == 0:
                print(x["series"], i, "of", len(todo), x["date"], len(rows), flush=True)


MLB = """Angels:Los Angeles A|Astros:Houston|Athletics:A's,Athletics,Oakland,Sacramento|Blue Jays:Toronto|Braves:Atlanta|Brewers:Milwaukee|Cardinals:St. Louis|Cubs:Chicago C|Diamondbacks:Arizona
Dodgers:Los Angeles D|Giants:San Francisco|Guardians:Cleveland|Mariners:Seattle|Marlins:Miami|Mets:New York M|Nationals:Washington|Orioles:Baltimore|Padres:San Diego|Phillies:Philadelphia
Pirates:Pittsburgh|Rangers:Texas|Rays:Tampa Bay|Red Sox:Boston|Reds:Cincinnati|Rockies:Colorado|Royals:Kansas City|Tigers:Detroit|Twins:Minnesota|White Sox:Chicago WS|Yankees:New York Y"""
NHL = """Avalanche:Colorado|Blackhawks:Chicago|Blue Jackets:Columbus|Blues:St. Louis|Bruins:Boston|Canadiens:Montreal|Canucks:Vancouver|Capitals:Washington|Devils:New Jersey|Ducks:Anaheim|Flames:Calgary
Flyers:Philadelphia|Golden Knights:Vegas|Hurricanes:Carolina|Islanders:New York I|Jets:Winnipeg|Kings:Los Angeles|Kraken:Seattle|Lightning:Tampa Bay|Mammoth:Utah|Maple Leafs:Toronto|Oilers:Edmonton
Panthers:Florida|Penguins:Pittsburgh|Predators:Nashville|Rangers:New York R|Red Wings:Detroit|Sabres:Buffalo|Senators:Ottawa|Sharks:San Jose|Stars:Dallas|Wild:Minnesota"""
CITY = {lg: {c: n for row in t.replace("\n", "|").split("|") for n, cs in [row.split(":")] for c in cs.split(",")} for lg, t in (("mlb", MLB), ("nhl", NHL))}


def pick(ev, ms, games, lg):
    """The ESPN game for a Kalshi event: same US date, both teams, and for baseball a start within 75 minutes of the ticker's. None when unsure."""
    m = re.match(r"(\d\d[A-Z]{3}\d\d)(\d{4})?", ev.split("-")[1])
    day = datetime.strptime(m[1].title(), "%y%b%d").date()
    names = re.search(r"in the (.+?) (?:vs\.?|at) (.+?) (?:professional|NHL|MLB|pro |Pro |game)", ms[0]["rules_primary"] or "")
    pair = names and {CITY[lg].get(names[1]), CITY[lg].get(names[2])}
    if not pair or None in pair:
        return None
    start = datetime.combine(day, datetime.strptime(m[2], "%H%M").time(), timezone.utc) + timedelta(hours=4) if m[2] else None
    hits = [g for g in games.get(day, []) if {g["home_name"], g["away_name"]} == pair and (not start or abs(g["when"] - start) < timedelta(minutes=75))]
    return hits[0] if len(hits) == 1 else None


if __name__ == "__main__":
    want = ROOT / "research" / "maker_want.json"
    if sys.argv[1] == "list":  # needs the ESPN cache, so it runs here
        want.write_text(json.dumps({s: plan(s) for s in SERIES}, separators=(",", ":")))
    else:
        CACHE.mkdir(exist_ok=True)
        for s, todo in json.loads(want.read_text()).items():
            fetch(todo, CACHE / f"kalshi_{s}.jsonl")
