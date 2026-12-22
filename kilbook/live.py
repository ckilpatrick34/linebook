"""One pass of the live loop: retrain, price upcoming games, lock, grade, publish.

python -m kilbook.live
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import college, data, espn, ledger, ratings

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "kilbook" / "config.json").read_text())
KIND = {"spread": "margin", "total": "total"}
LOCK_WINDOW = timedelta(hours=6)  # wide, because scheduled jobs can start late
HORIZON = 8  # days shown on the board
ESPN_TO_NFLVERSE = {"WSH": "WAS", "LAR": "LA"}
VOID = {"STATUS_CANCELED", "STATUS_FORFEIT"}
REPUBLISH = timedelta(hours=3)


def utc(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class League:
    """Ratings rebuilt from every finished game, ready to price an upcoming one."""

    def __init__(self, name, games):
        self.name, self.games = name, games
        self.f = {m: ratings.run(games, k, CONFIG[name][k]["params"], state=True)[2] for m, k in KIND.items()}
        done = games[games.result.notna()]
        self.season = int(games.season.max())
        self.trained = {"games": int(len(done)), "through": str(done.gameday.max())}
        self.qb, self.qb_name = {}, {}
        if name == "nfl":
            self.rows = {str(int(r["espn"])): r for r in games[games.season == self.season].to_dict("records") if r["espn"] == r["espn"]}
            for s in ("home", "away"):
                self.qb_name.update(zip(games[f"{s}_qb"], games[f"{s}_qb_name"]))
            for r in done[done.season >= self.season - 1].itertuples():
                self.qb[r.home_team], self.qb[r.away_team] = r.home_qb, r.away_qb

    def price(self, g):
        """Our fair spread (positive = home favoured) and total for an ESPN game, or None if we do not rate a team."""
        row = {"neutral": g["neutral"], "dome": 0, "home_qb": None, "away_qb": None}
        if self.name == "nfl":
            known = self.rows.get(g["id"], {})
            row["dome"], row["neutral"] = known.get("dome", 0), known.get("neutral", g["neutral"])
        for s in ("home", "away"):
            row[f"{s}_team"] = ESPN_TO_NFLVERSE.get(g[f"{s}_abbr"], g[f"{s}_abbr"]) if self.name == "nfl" else str(g[f"{s}_id"])
            if ("t", row[f"{s}_team"]) not in self.f["spread"].ix:
                return None
            if self.name == "nfl":
                q = known.get(f"{s}_qb")
                row[f"{s}_qb"] = q if q == q and q is not None else self.qb.get(row[f"{s}_team"])
        out = {m: round(f.predict(row, self.season)[0], 1) + 0.0 for m, f in self.f.items()}
        out["qbs"] = [self.qb_name.get(row[f"{s}_qb"]) for s in ("away", "home")] if self.name == "nfl" else None
        return out

    def table(self):
        """Points above an average team on a neutral field, starting quarterback included."""
        f, nfl = self.f["spread"], self.name == "nfl"
        now = self.games[self.games.season == self.season]
        names = {} if nfl else {**dict(zip(now.away_team, now.away_name)), **dict(zip(now.home_team, now.home_name))}
        teams = set(now.home_team) | set(now.away_team)
        val = lambda k: float(f.x[f.ix[k]]) if k in f.ix else 0.0
        r = [{"team": t if nfl else names[t], "rating": val(("t", t)) + (val(("q", self.qb.get(t))) if nfl else 0),
              **({"qb": self.qb_name.get(self.qb.get(t))} if nfl else {})} for t in teams if ("t", t) in f.ix]
        mid = sum(x["rating"] for x in r) / max(len(r), 1)
        r = sorted(({**x, "rating": round(x["rating"] - mid, 1)} for x in r), key=lambda x: -x["rating"])
        return r if nfl else r[:25]


def compare(league, ours, line):
    """Our number against Vegas for each market, and whether the gap is big enough to flag."""
    out = {}
    for m, k in KIND.items():
        if line and line.get(m) is not None:
            gap = round(ours[m] - line[m], 1)
            up, down = ("home", "away") if m == "spread" else ("over", "under")
            side = up if gap > 0 else down if gap < 0 else None
            out[m] = {"ours": ours[m], "vegas": line[m], "open": line[f"open_{m}"], "gap": gap, "side": side,
                      "early": False, "price": (line.get(f"{side}_price") if side else None) or -110, "flag": abs(gap) >= CONFIG[league][k]["flag"]}
    return out


def mark_early(board, old):
    """Some markets are beatable only when the line first opens. Mark a flag to lock now if our last look at the
    game had no line for that market and the line has not moved from its opener."""
    seen = {(g["league"], g["id"]): g["markets"] for g in old.get("games", [])}
    for g in board:
        for m, x in g["markets"].items():
            need = CONFIG[g["league"]][KIND[m]].get("early_flag")
            before = seen.get((g["league"], g["id"]))
            if need and before is not None and m not in before and x["vegas"] == x["open"] and abs(x["gap"]) >= need:
                x["early"] = x["flag"] = True


def to_lock(board, locked, now):
    """Lock rows for games that kick off soon, plus early flags. Games that already started are never locked."""
    out = []
    for g in board:
        left = ledger.when(g["kickoff"]) - now
        if g["state"] != "pre" or left <= ledger.MARGIN:
            continue
        for m, x in g["markets"].items():
            pid = f"{g['league']}-{g['id']}-{m}"
            due = x["early"] or (left <= LOCK_WINDOW and not g["tbd"])
            if due and x["side"] and pid not in locked:
                out.append({"type": "lock", "id": pid, "league": g["league"], "game": g["id"], "kickoff": g["kickoff"],
                            "home": g["home"]["name"], "away": g["away"]["name"], "market": m, "side": x["side"],
                            "ours": x["ours"], "vegas": x["vegas"], "gap": x["gap"], "price": x["price"], "flag": x["flag"], "early": x["early"], "book": g["book"]})
    return out


def to_grade(rows, final, close):
    """Grade rows for locked picks whose game is over. final: {(league, id): game}; close(league, id) -> line."""
    done = {r["id"] for r in rows if r["type"] == "grade"}
    out = []
    for r in rows:
        g = final.get((r.get("league"), r.get("game")))
        if r["type"] != "lock" or r["id"] in done or not g:
            continue
        if g["status"] in VOID:
            out.append({"type": "grade", "id": r["id"], "home": None, "away": None, "close": None, "result": "V", "units": 0.0, "clv": None})
        elif g["final"]:
            line = close(r["league"], r["game"]) or {}
            out.append({"type": "grade", "id": r["id"], **ledger.settle(r, g["home_score"], g["away_score"], line.get(r["market"]))})
    return out


def summary(picks):
    s = [p for p in picks if p.get("result") in ("W", "L", "P")]
    n = {k: sum(p["result"] == k for p in s) for k in "WLP"}
    clv = [p["clv"] for p in s if p["clv"] is not None]
    units = sum(p["units"] for p in s)
    return {"w": n["W"], "l": n["L"], "p": n["P"], "pending": sum("result" not in p for p in picks), "units": round(units, 2),
            "roi": round(100 * units / len(s), 1) if s else None, "clv": round(sum(clv) / len(clv), 2) if clv else None,
            "beat_close": round(100 * sum(c > 0 for c in clv) / len(clv), 1) if clv else None}


def record(rows):
    """Public record from the ledger alone."""
    g = {r["id"]: r for r in rows if r["type"] == "grade"}
    keep = ("id", "at", "league", "kickoff", "home", "away", "market", "side", "ours", "vegas", "gap", "price", "flag", "book", "hash", "early")
    picks = [{**{k: r.get(k, False) for k in keep}, **({"home_score": g[r["id"]]["home"], "away_score": g[r["id"]]["away"],
              **{k: g[r["id"]][k] for k in ("close", "result", "units", "clv")}} if r["id"] in g else {})} for r in rows if r["type"] == "lock"]
    groups = [("nfl", "spread"), ("nfl", "total"), ("cfb", "spread"), ("cfb", "total")]
    pick = lambda flag, lg=None, m=None: summary([p for p in picks if (p["flag"] or not flag) and (lg in (None, p["league"])) and (m in (None, p["market"]))])
    return {"flagged": pick(True), "all": pick(False),
            "groups": [{"league": a, "market": b, "flagged": pick(True, a, b), "all": pick(False, a, b)} for a, b in groups],
            "picks": sorted(picks, key=lambda p: (p["kickoff"], p["id"]), reverse=True)}


def write(path, obj):
    path.write_text(json.dumps(obj, indent=1) + "\n")


def main():
    now = datetime.now(timezone.utc)
    college.collect_lines(refresh=True)
    leagues = {"nfl": League("nfl", data.load(refresh=True)), "cfb": League("cfb", college.load())}

    # Today backwards covers unfinished grading; forwards is the board.
    rows = ledger.verify(ledger.read())
    graded = {r["id"] for r in rows if r["type"] == "grade"}
    today = now.astimezone(ZoneInfo("America/New_York")).date()
    waiting = [r for r in rows if r["type"] == "lock" and r["id"] not in graded]
    first = min([today - timedelta(days=1)] + [ledger.when(r["kickoff"]).astimezone(ZoneInfo("America/New_York")).date() for r in waiting])
    first = max(first, today - timedelta(days=30))
    days = [(lg, first + timedelta(days=i)) for lg in leagues for i in range((today - first).days + HORIZON + 1)]
    with ThreadPoolExecutor(6) as ex:
        games = [{"league": lg, **g} for (lg, _), day in zip(days, ex.map(lambda d: espn.scoreboard(*d), days)) for g in day]
        games = list({(g["league"], g["id"]): g for g in games}.values())
        soon = [g for g in games if g["state"] == "pre" and ledger.when(g["kickoff"]) > now]
        priced = [(g, p) for g in soon if (p := leagues[g["league"]].price(g))]
        lines = list(ex.map(lambda x: espn.odds(x[0]["league"], x[0]["id"]), priced))

    board = []
    for (g, ours), line in zip(priced, lines):
        side = lambda s: {"abbr": g[f"{s}_abbr"], "name": g[f"{s}_name"], "id": g[f"{s}_id"]}
        board.append({**{k: g[k] for k in ("league", "id", "kickoff", "tbd", "state", "neutral", "note")}, "home": side("home"), "away": side("away"),
                      "qbs": ours["qbs"], "ours": {m: ours[m] for m in KIND}, "book": line and line["book"], "markets": compare(g["league"], ours, line)})
    board.sort(key=lambda g: (g["kickoff"], g["id"]))

    path = ROOT / "data" / "board.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    mark_early(board, old)

    # The clock is read again here: fetching takes time, and a lock must beat kickoff.
    clock = datetime.now(timezone.utc)
    locks = to_lock(board, {r["id"] for r in rows if r["type"] == "lock"}, clock)
    grades = to_grade(rows, {(g["league"], g["id"]): g for g in games}, espn.odds)
    rows = ledger.append(locks + grades, now=clock)
    lock = {r["id"]: r for r in rows if r["type"] == "lock"}
    for g in board:
        for m, x in g["markets"].items():
            if r := lock.get(f"{g['league']}-{g['id']}-{m}"):
                x["locked"] = {k: r[k] for k in ("at", "side", "ours", "vegas", "gap", "price", "flag", "early") if k in r}

    out = {"trained": {k: v.trained for k, v in leagues.items()}, "ratings": {k: v.table() for k, v in leagues.items()},
           "flags": {lg: {m: {"gap": CONFIG[lg][k]["flag"], "edge": CONFIG[lg][k]["edge"]} for m, k in KIND.items()} for lg in leagues}, "games": board}
    at = old.pop("updated", None)
    if old != json.loads(json.dumps(out)) or now - ledger.when(at) > REPUBLISH:  # skip commits that change nothing
        write(path, {"updated": utc(now), **out})
    write(ROOT / "data" / "record.json", record(rows))
    print(f"{len(board)} games priced, {len(locks)} locked, {len(grades)} graded")


if __name__ == "__main__":
    main()
