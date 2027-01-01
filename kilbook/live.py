"""One pass of the live loop: retrain, price upcoming games, lock, grade, publish.

python -m kilbook.live
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import cfb, college, daily, data, deep, espn, follow, learn, ledger, nba_out, nhl_edge, nhl_out, post, ratings, refit, shop, winners

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "kilbook" / "config.json").read_text())
KIND = {"spread": "margin", "moneyline": "margin", "total": "total"}
MARKETS = {lg: ("moneyline" if lg in daily.MONEYLINE else "spread", "total") for lg in CONFIG}
LOCK_WINDOW = timedelta(hours=6)  # wide, because scheduled jobs can start late
HORIZON = {"nfl": 8, "cfb": 8}  # days shown on the board; two for sports that play daily
ESPN_TO_NFLVERSE = {"WSH": "WAS", "LAR": "LA"}
VOID = {"STATUS_CANCELED", "STATUS_FORFEIT"}
REPUBLISH = timedelta(hours=3)


def utc(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class League:
    """Ratings rebuilt from every finished game, ready to price an upcoming one."""

    def __init__(self, name, games):
        self.name, self.games = name, games
        self.f = {m: ratings.run(games, k, CONFIG[name][k]["params"], state=True)[2] for m, k in (("spread", "margin"), ("total", "total"))}
        done = games[games.result.notna()]
        self.season = int(games.season.max())
        self.trained = {"games": int(len(done)), "through": str(done.gameday.max())}
        self.qb, self.qb_name = {}, {}
        self.plays = cfb.ours() if name == "cfb" else {}  # college football spreads priced from every play (cfb.py)
        if name == "nfl":
            self.rows = {str(int(r["espn"])): r for r in games[games.season == self.season].to_dict("records") if r["espn"] == r["espn"]}
            for s in ("home", "away"):
                self.qb_name.update(zip(games[f"{s}_qb"], games[f"{s}_qb_name"]))
            for r in done[done.season >= self.season - 1].itertuples():
                self.qb[r.home_team], self.qb[r.away_team] = r.home_qb, r.away_qb

    def row(self, g):
        """What the ratings need to know about an ESPN game, or None if we do not rate a team."""
        row = {"day": g["day"], "season": self.season, "neutral": g["neutral"], "dome": 0, "home_qb": None, "away_qb": None}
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
        return row

    def price(self, g):
        """Our fair spread (positive = home favoured) and total for an ESPN game, or None if we do not rate a team."""
        if not (row := self.row(g)):
            return None
        out = {m: round(f.predict(row, self.season)[0], 1) + 0.0 for m, f in self.f.items()}
        out["spread"] = self.plays.get(g["id"], out["spread"])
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
    for m in MARKETS[league]:
        if line and line.get(m) is not None:
            gap, need = round(ours[m] - line[m], 1), CONFIG[league][KIND[m]]["flag"]
            up, down = ("over", "under") if m == "total" else ("home", "away")
            side = up if gap > 0 else down if gap < 0 else None
            out[m] = {"ours": ours[m], "vegas": line[m], "open": line[f"open_{m}"], "gap": gap, "side": side,
                      "early": False, "price": (line.get(f"{side}_price") if side else None) or -110, "flag": need is not None and abs(gap) >= need}
    return out


def points(league, x, m):
    """Size of the gap in the unit its flag was tested in: points, goals or runs."""
    if m != "moneyline":
        return abs(x["gap"])
    z = lambda v: daily.N.inv_cdf(v / 100) * daily.SD[league][0]
    return abs(z(x["ours"]) - z(x["vegas"]))


def mark_early(board, old):
    """Some markets are beatable only when the line first opens. Mark a flag to lock now if our last look at the
    game had no line for that market and the line has not moved from its opener."""
    seen = {(g["league"], g["id"]): g["markets"] for g in old.get("games", [])}
    for g in board:
        for m, x in g["markets"].items():
            need = CONFIG[g["league"]][KIND[m]].get("early_flag")
            before = seen.get((g["league"], g["id"]))
            move = g.get("moves", {}).get(m)  # where a line-move model exists it decides, not the size of the gap
            wanted = move["bet"] if move else need and points(g["league"], x, m) >= need
            if wanted and before is not None and m not in before and x["vegas"] == x["open"] and x["side"]:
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
                            "ours": x["ours"], "vegas": x["vegas"], "gap": x["gap"], "price": x["price"], "flag": x["flag"], "early": x["early"], "book": g["book"],
                            **({"move": g["moves"][m]["by"]} if x["early"] and m in g.get("moves", {}) else {}), **({"settings": x["settings"]} if "settings" in x else {})})
    return out


def to_grade(rows, final, close, last=None):
    """Grade rows for locked picks whose game is over. final: {(league, id): game}; close(league, id) -> line."""
    done = {r["id"] for r in rows if r["type"] == "grade"}
    out = []
    for r in rows:
        g = final.get((r.get("league"), r.get("game")))
        if r["type"] != "lock" or r["id"] in done or not g:
            continue
        if g["status"] in VOID:
            out.append({"type": "grade", "id": r["id"], "home": None, "away": None, "close": None, "result": "V", "units": 0.0, "clv": None})
        elif g["final"] and r.get("rule") == "deep":
            line = close(r["league"], r["game"]) or {}
            out.append({"type": "grade", "id": r["id"], **deep.grade(r, g["home_score"], g["away_score"], line.get(r["market"]))})
        elif g["final"] and r.get("rule") == "winner":
            out.append({"type": "grade", "id": r["id"], **winners.grade(r, g["home_score"], g["away_score"])})
        elif g["final"] and r.get("rule") in shop.RULES:
            out.append({"type": "grade", "id": r["id"], **shop.grade(r, g["home_score"], g["away_score"], last or {})})
        elif g["final"]:
            line = close(r["league"], r["game"]) or {}
            out.append({"type": "grade", "id": r["id"], **ledger.settle(r, g["home_score"], g["away_score"], line.get(r["market"]))})
    return out


def summary(picks):
    s = [p for p in picks if p.get("result") in ("W", "L", "P")]
    n = {k: sum(p["result"] == k for p in s) for k in "WLP"}
    beat = [p["clv"] for p in s if p["clv"] is not None]
    # Moneyline value is measured in win chance, not points, so the two are never averaged together.
    clv = [p["clv"] for p in ([p for p in s if p["market"] != "moneyline"] or s) if p["clv"] is not None]
    units = sum(p["units"] for p in s)
    return {"w": n["W"], "l": n["L"], "p": n["P"], "pending": sum("result" not in p for p in picks), "units": round(units, 2),
            "roi": round(100 * units / len(s), 1) if s else None, "clv": round(sum(clv) / len(clv), 2) if clv else None,
            "value": round(sum(v) / len(v), 2) if (v := [p["value"] for p in s if p.get("value") is not None]) else None,
            "beat_close": round(100 * sum(c > 0 for c in beat) / len(beat), 1) if beat else None}


def record(rows):
    """Public record from the ledger alone."""
    g = {r["id"]: r for r in rows if r["type"] == "grade"}
    keep = ("id", "at", "league", "kickoff", "home", "away", "market", "side", "ours", "vegas", "gap", "price", "flag", "book", "hash", "early", "rule", "line", "edge")
    picks = [{**{k: r.get(k, False) for k in keep}, **({"home_score": g[r["id"]]["home"], "away_score": g[r["id"]]["away"],
              **{k: g[r["id"]][k] for k in ("close", "result", "units", "clv", "value") if k in g[r["id"]]}} if r["id"] in g else {})} for r in rows if r["type"] == "lock"]
    picks.sort(key=lambda p: (p["kickoff"], p["id"]), reverse=True)
    called, picks = [p for p in picks if p["rule"] == "winner"], [p for p in picks if p["rule"] != "winner"]
    groups = [(lg, m) for lg in CONFIG for m in MARKETS[lg]]
    pick = lambda flag, lg=None, m=None: summary([p for p in picks if p["rule"] not in (*shop.RULES, "deep") and (p["flag"] or not flag) and (lg in (None, p["league"])) and (m in (None, p["market"]))])
    return {"flagged": pick(True), "all": pick(False),
            **{k: summary([p for p in picks if p["rule"] == k]) for k in shop.RULES},
            "shop_stopped": shop.stopped(rows),
            "groups": [{"league": a, "market": b, "flagged": pick(True, a, b), "all": pick(False, a, b)} for a, b in groups],
            "deep": summary(tried := [p for p in picks if p["rule"] == "deep"]) | deep.verdict(tried), "winners": winners.summary(called), "picks": picks}


def write(path, obj):
    path.write_text(json.dumps(obj, indent=1) + "\n")


def nhl_schedule_holds(games, today):
    """Keep disputed starts out of every new forecast path, including early locks."""
    ice = [g for g in games if g["league"] == "nhl"]
    if not ice:
        return {}
    try:
        week = espn._json(f"https://api-web.nhle.com/v1/schedule/{today}", tries=1)
        fixtures = [(day["date"], r) for day in week["gameWeek"] for r in day["games"]]
        ids = [r["id"] for _, r in fixtures]
        if len(set(ids)) != len(ids) or not all(ids):
            raise ValueError("duplicate or missing NHL ID")
        schedule = {}
        for day, r in fixtures:
            key = (day, r["homeTeam"]["abbrev"], r["awayTeam"]["abbrev"])
            schedule.setdefault(key, []).append(r)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"NHL schedule unavailable: {type(exc).__name__}")
        return {g["id"]: "Schedule unavailable" for g in ice}

    holds = {}
    for g in ice:
        home, away = (nhl_out.ABBR.get(g[k], g[k]) for k in ("home_abbr", "away_abbr"))
        rows = schedule.get((g["day"], home, away), [])
        if len(rows) != 1 or home == away:
            holds[g["id"]] = "Schedule match uncertain"
            continue
        row = rows[0]
        try:
            start = ledger.when(row["startTimeUTC"])
            agreed = start.tzinfo is not None and start == ledger.when(g["kickoff"])
        except (AttributeError, KeyError, TypeError, ValueError):
            agreed = False
        if not agreed or g["tbd"] or row.get("gameState") not in ("FUT", "PRE") or row.get("gameScheduleState") != "OK":
            holds[g["id"]] = "Start time unconfirmed"
    return holds


def unpriced(soon, board):
    """Observed upcoming games without model lines. Winner calls are independent."""
    priced = {(g["league"], g["id"]) for g in board}
    missing = {(g["league"], g["id"]): g for g in soon if (g["league"], g["id"]) not in priced}
    fields = ("league", "id", "kickoff", "tbd", "neutral", "home_name", "away_name")
    return [{k: g[k] for k in (*fields, "reason") if k in g} for g in sorted(missing.values(), key=lambda g: ledger.when(g["kickoff"]))]


def main():
    now = datetime.now(timezone.utc)
    college.collect_lines(refresh=True)
    leagues = {"nfl": League("nfl", data.load(refresh=True)), "cfb": League("cfb", college.load()),
               **{lg: daily.Daily(lg, CONFIG[lg]) for lg in CONFIG if lg not in ("nfl", "cfb")}}
    line_for = lambda lg, i: leagues[lg].line(espn.books(lg, i)) if lg in daily.SD else espn.odds(lg, i)
    close_for = lambda lg, i: leagues[lg].close(espn.books(lg, i)) if lg in daily.SD else espn.odds(lg, i)

    # Today backwards covers unfinished grading; forwards is the board.
    rows = ledger.verify(ledger.read())
    graded = {r["id"] for r in rows if r["type"] == "grade"}
    today = now.astimezone(ZoneInfo("America/New_York")).date()
    waiting = [r for r in rows if r["type"] == "lock" and r["id"] not in graded]
    local = lambda t: ledger.when(t).astimezone(ZoneInfo("America/New_York")).date()
    days = []
    for lg, v in leagues.items():
        since = [today - timedelta(days=1)] + [local(r["kickoff"]) for r in waiting if r["league"] == lg]
        if lg in daily.SD and today - (last := datetime.fromisoformat(v.through).date()) < timedelta(days=30):  # longer means off season
            since.append(last)  # catch up on every result since the last one recorded
        first = max(min(since), today - timedelta(days=30))
        days += [(lg, first + timedelta(days=i)) for i in range((today - first).days + HORIZON.get(lg, 2) + 1)]
    with ThreadPoolExecutor(6) as ex:
        games = [{"league": lg, **g} for (lg, _), day in zip(days, ex.map(lambda d: espn.scoreboard(*d), days)) for g in day]
        games = list({(g["league"], g["id"]): g for g in games}.values())
        for lg in daily.SD.keys() & leagues.keys():
            leagues[lg].add([g for g in games if g["league"] == lg], lambda i: espn.books(lg, i))
        soon = [g for g in games if g["state"] == "pre" and ledger.when(g["kickoff"]) > now]
        holds = nhl_schedule_holds(soon, today)
        held = [dict(g, tbd=True, reason=holds[g["id"]]) for g in soon
                if g["league"] == "nhl" and g["id"] in holds]
        soon = [g for g in soon if g["league"] != "nhl" or g["id"] not in holds]
        priced = [(g, p) for g in soon if (p := leagues[g["league"]].price(g))]
        who = {lg: winners.resume(lg, v.done) if lg in daily.SD else winners.football(v.games, lg) for lg, v in leagues.items() if any(g["league"] == lg for g in soon)}
        called = {(g["league"], g["id"]): x for g in soon if (x := winners.pick(leagues[g["league"]].row(g), who[g["league"]]))}
        lines = list(ex.map(lambda x: line_for(x[0]["league"], x[0]["id"]), priced))

    plain = {g["id"]: p["moneyline"] for g, p in priced if g["league"] == "nhl"}
    try:  # the NHL chance that knows goalies, shots and rest; the plain rating stays where it has none (nhl_out.py)
        better = nhl_out.shown([g for g, _ in priced if g["league"] == "nhl"], plain, ROOT / "data", now)
        for g, p in priced:
            if g["league"] == "nhl":
                p["moneyline"] = better.get(g["id"], p["moneyline"])
    except (OSError, ValueError, KeyError) as e:
        print(f"nhl chance: plain rating shown, {type(e).__name__}: {e}")

    board = []
    for (g, ours), line in zip(priced, lines):
        side = lambda s: {"abbr": g[f"{s}_abbr"], "name": g[f"{s}_name"], "id": g[f"{s}_id"]}
        moves = leagues[g["league"]].move(g, line) if g["league"] in daily.SD else {}
        board.append({**({"moves": moves} if moves else {}), **{k: g[k] for k in ("league", "id", "kickoff", "tbd", "state", "neutral", "note")}, "home": side("home"), "away": side("away"),
                      "qbs": ours["qbs"], "ours": {m: ours[m] for m in MARKETS[g["league"]]}, "book": line and line["book"], "winner": called.get((g["league"], g["id"])), "markets": compare(g["league"], ours, line)})
    board.sort(key=lambda g: (g["kickoff"], g["id"]))

    try:  # a second NBA spread, only written down (nba_out.py)
        nba_out.watch([g for g in soon if g["league"] == "nba"], {g["id"]: p["spread"] for g, p in priced if g["league"] == "nba"}, leagues["nba"].done, ROOT / "data", now)
    except (OSError, ValueError, KeyError) as e:
        print(f"nba out: skipped, {type(e).__name__}: {e}")
    try:  # write down both NHL chances, with the prices on offer (nhl_out.py)
        ice = [(g, p, x) for (g, p), x in zip(priced, lines) if g["league"] == "nhl"]
        nhl_out.watch([g for g, _, _ in ice], plain, {g["id"]: x for g, _, x in ice}, leagues["nhl"].done, ROOT / "data", now)
    except (OSError, ValueError, KeyError) as e:
        print(f"nhl out: skipped, {type(e).__name__}: {e}")

    path = ROOT / "data" / "board.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    mark_early(board, old)
    try:  # settings that beat ours on games they had never seen (refit.py); a problem there leaves the old lines up
        refit.show(board, {(g["league"], g["id"]): (g, x) for (g, _), x in zip(priced, lines)}, leagues, CONFIG, compare)
    except (OSError, ValueError, KeyError) as e:
        print(f"refit: old settings shown, {type(e).__name__}: {e}")

    path_last = ROOT / "data" / "shop.json"
    last = json.loads(path_last.read_text()) if path_last.exists() else {}
    learner = learn.Learner(ROOT / "data", cache=data.CACHE)
    poster = post.Poster(ROOT / "data", shop.get, before=learner.before)
    try:
        poster.check(datetime.now(timezone.utc))
    except shop.DOWN as e:  # unknown fills: drop the orders rather than guess
        print(f"post: could not check {len(poster.open)} orders, {type(e).__name__}: {e}")
        poster.open = {}
    follower = follow.Follower(ROOT / "data")
    edge = nhl_edge.Edge(ROOT / "data")
    bought, kept = shop.run(soon, rows, datetime.now(timezone.utc), last, learner, poster, follower, edge)
    edge.close(leagues["nhl"].done, now)
    follower.close(datetime.now(timezone.utc), {(g["league"], g["id"]): g for g in games})
    write(ROOT / "data" / "learning.json", learner.report() | {"posting": poster.report(), "following": follower.report()})
    write(path_last, kept)

    # The clock is read again here: fetching takes time, and a lock must beat kickoff.
    clock = datetime.now(timezone.utc)
    locks = to_lock(board, {r["id"] for r in rows if r["type"] == "lock"}, clock)
    locks += winners.to_lock(soon, called, {r["id"] for r in rows if r["type"] == "lock"}, clock, LOCK_WINDOW, ledger.MARGIN)
    path_deep, path_seen = ROOT / "data" / "deep.json", ROOT / "data" / "deep_seen.json"
    made, seen = (json.loads(p.read_text()) if p.exists() else {} for p in (path_deep, path_seen))
    late = not made or clock - ledger.when(made["made"]) > timedelta(hours=40)
    if late:
        print("deep: predictions are missing or over 40 hours old; no bets from them")
    picks = deep.look(soon, {} if late else made, seen, clock, ledger.MARGIN, looks := [])
    with open(ROOT / "data" / "deep_looks.jsonl", "a") as f:
        f.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in looks)
    if not deep.verdict([p for p in record(rows)["picks"] if p["rule"] == "deep"])["stopped"]:
        locks += [r for r in picks if r["id"] not in {x["id"] for x in rows if x["type"] == "lock"}]
    write(path_seen, seen)
    bought = [r for r in bought if ledger.when(r["kickoff"]) - clock > ledger.MARGIN]
    grades = to_grade(rows, {(g["league"], g["id"]): g for g in games}, close_for, last)
    rows = ledger.append(locks + bought + grades, now=clock)
    lock = {r["id"]: r for r in rows if r["type"] == "lock"}
    for g in board:
        for m, x in g["markets"].items():
            if r := lock.get(f"{g['league']}-{g['id']}-{m}"):
                x["locked"] = {k: r[k] for k in ("at", "side", "ours", "vegas", "gap", "price", "flag", "early") if k in r}

    out = {"trained": {k: v.trained for k, v in leagues.items()}, "ratings": {k: v.table() for k, v in leagues.items()},
           "flags": {lg: {m: {"gap": CONFIG[lg][KIND[m]]["flag"], "early": CONFIG[lg][KIND[m]].get("early_flag"), "edge": CONFIG[lg][KIND[m]]["edge"]} for m in MARKETS[lg]} for lg in leagues}, "games": board, "unpriced": unpriced(soon + held, board)}
    at = old.pop("updated", None)
    if old != json.loads(json.dumps(out)) or now - ledger.when(at) > REPUBLISH:  # skip commits that change nothing
        write(path, {"updated": utc(now), **out})
    write(ROOT / "data" / "record.json", record(rows))
    print(f"{len(board)} games priced, {len(locks)} locked, {len(bought)} shopped, {len(grades)} graded")


if __name__ == "__main__":
    main()
