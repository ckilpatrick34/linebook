"""Collect results with opening and closing lines from ESPN, resumable.  usage: fetch_espn.py LEAGUE FIRST_DAY LAST_DAY"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kilbook.espn import _json, _num
PATHS = {"nba": "basketball/nba", "ncaab": "basketball/mens-college-basketball", "wnba": "basketball/wnba", "nhl": "hockey/nhl", "mlb": "baseball/mlb",
         "epl": "soccer/eng.1", "laliga": "soccer/esp.1", "seriea": "soccer/ita.1", "bundesliga": "soccer/ger.1", "ligue1": "soccer/fra.1",
         "wcbb": "basketball/womens-college-basketball", "cbase": "baseball/college-baseball", "champ": "soccer/eng.2", "league1": "soccer/eng.3", "mls": "soccer/usa.1",
         "ligamx": "soccer/mex.1", "brazil": "soccer/bra.1", "eredivisie": "soccer/ned.1", "portugal": "soccer/por.1", "turkey": "soccer/tur.1"}
lg, a, b = sys.argv[1], date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3])
sport, league = PATHS[lg].split("/")
OUT = Path(__file__).resolve().parent.parent / f".cache/espn_{lg}.jsonl"
done = {json.loads(x)["id"] for x in OUT.read_text().splitlines()} if OUT.exists() else set()


def am(o, *ks):
    for k in ks:
        o = (o or {}).get(k)
    v = (o or {}).get("american") if isinstance(o, dict) else o
    return 100 if str(v).upper() == "EVEN" else _num(v)


def day(d):
    u = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard?limit=400&dates={d:%Y%m%d}" + ("&groups=50" if lg in ("ncaab", "wcbb") else "")
    try:
        ev = _json(u).get("events", [])
    except Exception as e:
        print("day failed", d, e, flush=True); return []
    out = []
    for e in ev:
        c = e["competitions"][0]; t = {x["homeAway"]: x for x in c["competitors"]}
        if not c["status"]["type"].get("completed") or e["id"] in done or len(t) != 2: continue
        out.append({"id": e["id"], "date": c["date"], "season": e["season"]["year"], "stype": e["season"].get("type"), "neutral": int(bool(c.get("neutralSite"))), "period": c["status"].get("period"),
                    **{f"{s}_{k}": v for s in ("home", "away") for k, v in (("id", t[s]["team"]["id"]), ("name", t[s]["team"].get("shortDisplayName")), ("score", _num(t[s].get("score"))),
                       ("sp", ((t[s].get("probables") or [{}])[0].get("athlete") or {}).get("id")))}})
    return out


def odds(g):
    u = f"https://sports.core.api.espn.com/v2/sports/{sport}/leagues/{league}/events/{g['id']}/competitions/{g['id']}/odds?limit=50"
    try:
        it = _json(u).get("items", [])
    except Exception as e:
        if getattr(e, "code", 0) != 404: return None  # retry next time
        it = []
    books = []
    for o in it:
        h, w = o.get("homeTeamOdds") or {}, o.get("awayTeamOdds") or {}
        n = o["provider"]["name"]
        if "live" in n.lower() or (o.get("overUnder") is None and h.get("moneyLine") is None): continue
        x = {"book": n, "spread": o.get("spread"), "total": o.get("overUnder"), "op": o.get("overOdds"), "up": o.get("underOdds"),
             "hs": h.get("spreadOdds"), "as": w.get("spreadOdds"), "hml": h.get("moneyLine"), "aml": w.get("moneyLine"), "dml": (o.get("drawOdds") or {}).get("moneyLine")}
        if h.get("open") or o.get("open"):
            x.update(o_spread=am(h, "open", "pointSpread"), o_hs=am(h, "open", "spread"), o_as=am(w, "open", "spread"), o_hml=am(h, "open", "moneyLine"), o_aml=am(w, "open", "moneyLine"),
                     o_total=am(o, "open", "total"), o_op=am(o, "open", "over"), o_up=am(o, "open", "under"))
        books.append({k: v for k, v in x.items() if v is not None})
    return {**g, "books": books}


with ThreadPoolExecutor(4) as ex, open(OUT, "a") as f:
    days = [a + timedelta(i) for i in range((b - a).days + 1)]
    for i in range(0, len(days), 14):
        gs = [g for x in ex.map(day, days[i:i + 14]) for g in x]
        for r in ex.map(odds, gs):
            if r: f.write(json.dumps(r, separators=(",", ":")) + "\n")
        f.flush(); print(days[min(i + 13, len(days) - 1)], len(gs), flush=True)
