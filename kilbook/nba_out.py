"""An NBA spread that knows who is out, run silently beside our real one (docs/RESEARCH.md, sections 19 and 20).

python -m kilbook.nba_out    rebuild every team's rotation from box scores into data/nba_rosters.json (needs pyarrow)
Nothing here reaches the site: live.py only writes down what this line would have been, from ESPN's injury list before the game.
"""
import json
import re
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .data import CACHE, _get
from .espn import _json as fetch

ROOT = Path(__file__).resolve().parent.parent
URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_player_boxscores/player_box_{}.parquet"
INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
P = json.loads((ROOT / "kilbook" / "nba_out.json").read_text())  # frozen by test 19
W = {"points": 1, "field_goals_made": .4, "field_goals_attempted": -.7, "free_throws_attempted": -.4, "free_throws_made": .4, "offensive_rebounds": .7, "defensive_rebounds": .3,
     "steals": 1, "assists": .7, "blocks": .7, "fouls": -.4, "turnovers": -1}
MEAN, WINDOW = 0.30, timedelta(minutes=60)


def strength(pool, out=()):
    """240 minutes shared by usual playing time, nobody over 40, times each player's value per minute. pool: {player: [usual minutes, value]}"""
    ps = [v for k, v in sorted(pool.items()) if k not in out]
    w = np.array([m for m, _ in ps])
    if w.sum() < 100:
        return None
    for _ in range(4):
        w = np.minimum(w * 240 / w.sum(), 40)
    return float(w @ np.array([v for _, v in ps]))


class Rosters:
    def __init__(self):
        self.val, self.mins, self.use, self.ref, self.day, self.team = {}, {}, {}, {}, {}, {}
        self.last = defaultdict(lambda: deque(maxlen=P["cfg"]["roster"]))

    def pool(self, t):
        k = P["cfg"]["shrink"]
        return {p: [self.use[p], (self.val[p] + MEAN * k) / (self.mins[p] + k) - MEAN] for p in {p for ps in self.last[t] for p in ps}} if len(self.last[t]) >= 3 else {}

    def learn(self, day, teams):
        """One day's games. teams: {team: [(player, minutes, value)]}"""
        lam = 0.5 ** (1 / P["cfg"]["half"])
        tonight = {}
        for t, ps in teams.items():
            pool, played = self.pool(t), {p for p, *_ in ps}
            tonight[t] = strength(pool, pool.keys() - played) if pool else None
        for t, ps in teams.items():
            if (s := tonight[t]) is not None:
                self.ref[t] = self.ref.get(t, s) + P["cfg"]["mem"] * (s - self.ref.get(t, s))
            for p, m, v in ps:
                self.val[p], self.mins[p] = self.val.get(p, 0) * lam + v, self.mins.get(p, 0) * lam + m
                self.team[p] = t
                self.use[p] = self.use.get(p, m) + 0.2 * (m - self.use.get(p, m))
            self.last[t].append([p for p, *_ in ps])
            self.day[t] = day

    def teams(self):
        return {t: {"ref": self.ref[t], "day": self.day[t], "pool": (pool := self.pool(t)), "moved": [p for p in pool if self.team[p] != t]} for t in self.ref}


def side(t, day, out):
    """What the model sees for one team: strength against what the rating learned from, minutes and starters missing, rest."""
    gone = {p for p, (m, _) in t["pool"].items() if p in out and m >= 8}
    s = strength(t["pool"], gone)
    if s is None:  # nearly the whole team is out: no opinion, as in the test
        return 0.0, 0.0, 0.0, 0.0
    return s - t["ref"], sum(t["pool"][p][0] for p in gone), float(sum(t["pool"][p][0] >= 26 for p in gone)), float(min(day - t["day"], 7))


def price(base, home, away, day, home_out, away_out):
    h, a = side(home, day, home_out), side(away, day, away_out)
    x = [h[0] - a[0], h[0], a[0], h[1], a[1], h[2], a[2], h[3], a[3], base]
    total = 0.0
    for t in P["trees"]:
        while isinstance(t, list):
            f, cut, left, right = t
            t = left if x[f] <= cut else right
        total += t
    return base + P["beta"] * x[0] + total


def listed_out(got):
    """{team: players listed as out} from ESPN's injury page. Day-to-day players are taken to play."""
    r = {}
    for t in got["injuries"]:
        for i in t["injuries"]:
            ids = [m[1] for l in i["athlete"].get("links", []) if (m := re.search(r"/id/(\d+)", l["href"]))]
            if i["status"] == "Out" and ids:
                r.setdefault(str(t["id"]), []).append(ids[0])
    return r


def watch(games, ours, done, folder, now, get=fetch):
    """Write down the would-be line in the last hour before each game, and the result afterwards. ours: {game id: our real spread}"""
    path, log, rosters = folder / "nba_out.json", folder / "nba_out.jsonl", folder / "nba_rosters.json"
    log.touch()
    wait = json.loads(path.read_text()) if path.exists() else {}
    have = {json.loads(x)["id"] for x in log.read_text().splitlines()}
    with open(log, "a") as f:
        for r in done:
            if r["id"] in wait and r["id"] not in have:
                f.write(json.dumps({"id": r["id"], **wait[r["id"]], "margin": r["home_score"] - r["away_score"], "close": r["lines"]["margin"]}, separators=(",", ":")) + "\n")
                have.add(r["id"])
    start = {g["id"]: datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00")) for g in games}
    wait = {k: v for k, v in wait.items() if k not in have and now - datetime.fromisoformat(v["at"]) < timedelta(days=5)}
    near = [g for g in games if g["id"] in ours and not g["tbd"] and timedelta(0) < start[g["id"]] - now <= WINDOW]
    if near and rosters.exists():
        t = json.loads(rosters.read_text())
        if now - datetime.fromisoformat(t["made"]) < timedelta(hours=40):
            out = listed_out(get(INJURIES))
            for g in near:
                h, a, day = str(g["home_id"]), str(g["away_id"]), date.fromisoformat(g["day"]).toordinal()
                if h in t["teams"] and a in t["teams"]:
                    gone = {k: out.get(k, []) + t["teams"][k]["moved"] for k in (h, a)}  # traded players do not count for their old team
                    wait[g["id"]] = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": g["day"], "home": h, "away": a, "old": ours[g["id"]],
                                     "new": round(price(ours[g["id"]], t["teams"][h], t["teams"][a], day, set(gone[h]), set(gone[a])), 2), "out": gone[h] + gone[a], "through": t["through"]}
    path.write_text(json.dumps(wait, indent=0) + "\n")


def boxes(years, refresh=None):
    import pandas as pd
    b = pd.concat([pd.read_parquet(_get(URL.format(y), CACHE / f"pb_nba_{y}.parquet", y == refresh), columns=["game_id", "game_date", "season_type", "team_id", "athlete_id", "minutes", *W]) for y in years])
    b = b[(b.minutes.fillna(0) > 0) & (b.season_type != 1)]
    n = b.groupby("team_id").game_id.nunique()
    b = b[~b.game_id.isin(b[b.team_id.isin(n[n < 20].index)].game_id)]  # All-Star games
    return b.assign(v=sum(b[c].fillna(0).astype(float) * w for c, w in W.items()), day=pd.to_datetime(b.game_date).map(lambda d: d.toordinal()), t=b.team_id.astype(int).astype(str), p=b.athlete_id.astype(int).astype(str))


def main():
    today = date.today()
    last = today.year + (today.month >= 8)  # a season is named by the year it ends
    b, r = boxes((last - 1, last), last), Rosters()
    for day, d in b.sort_values(["day", "game_id"]).groupby("day"):
        r.learn(day, {t: list(zip(x.p, x.minutes.astype(float), x.v)) for t, x in d.groupby("t")})
    teams = {t: {**v, "ref": round(v["ref"], 4), "pool": {p: [round(m, 3), round(q, 5)] for p, (m, q) in v["pool"].items()}} for t, v in r.teams().items()}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (ROOT / "data" / "nba_rosters.json").write_text(json.dumps({"made": now, "through": str(date.fromordinal(int(b.day.max()))), "teams": teams}, separators=(",", ":")).replace("}},", "}},\n") + "\n")
    print(f"nba rosters: {len(teams)} teams through {date.fromordinal(int(b.day.max()))}")


if __name__ == "__main__":
    main()
