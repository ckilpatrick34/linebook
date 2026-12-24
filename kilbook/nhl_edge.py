"""Shot quality on top of Pinnacle's NHL chance, on paper only (docs/RESEARCH.md, sections 24 to 26). Nothing here reaches the site."""
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import NormalDist

from .nhl_out import ABBR, EPOCH, WINDOW

N = NormalDist()
SPEED, HFA, PER_XG, TIRED = 0.1, 0.23677467620717765, 0.09553614404736431, -0.12373462058180126  # frozen by test 24


def form(games):
    """Each team's running, opponent-adjusted expected goals less its opponents'. games: (season, home, away, home less away), oldest first."""
    r, now = defaultdict(float), None
    for season, h, a, x in games:
        if season != now:
            now, r = season, defaultdict(float, {t: v * 0.5 for t, v in r.items()})
        miss = x - HFA - (r[h] - r[a])
        r[h] += SPEED * miss
        r[a] -= SPEED * miss
    return dict(r)


def shots(years, read, team):
    """The games form() wants, from the league's play-by-play. Shootouts and empty-net shots do not count."""
    out = []
    for y in years:
        d = read("pbp_lite", "play_by_play_lite", y)
        d = d[(d.period_type != "SHOOTOUT") & d.event_type.isin(["SHOT", "GOAL", "MISSED_SHOT"]) & d.event_team_type.isin(["home", "away"])]
        x = d.event_team_type.map({"home": 1.0, "away": -1.0}) * d.xg.fillna(0).astype(float) * ~d.empty_net.fillna(False).astype(bool)
        t = x.groupby([d.game_date.astype(str), d.game_id]).sum()
        out += [(y, team[g]["home"], team[g]["away"], float(v)) for (_, g), v in t.sort_index().items() if g in team]
    return out


def chance(fair, state, home, away, day):
    rest = [float(day - state["teams"][t]["day"] == 1) for t in (home, away)]
    return N.cdf(N.inv_cdf(fair) + PER_XG * (state["xg"][home] - state["xg"][away]) + TIRED * (rest[0] - rest[1]))


class Edge:
    def __init__(self, folder):
        self.path, self.log, state = folder / "nhl_edge.json", folder / "nhl_edge.jsonl", folder / "nhl_form.json"
        self.open = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.state = json.loads(state.read_text()) if state.exists() else None

    def see(self, games, offers, ref, now, decimal):
        """games: {id: ESPN game with its start}; offers: (game, side, decimal price, book); ref: Pinnacle's prices."""
        if not self.state or "xg" not in self.state or now - datetime.fromisoformat(self.state["made"]) > timedelta(hours=40):
            return
        for i, g in games.items():
            h, a = (ABBR.get(g[f"{s}_abbr"], g[f"{s}_abbr"]) for s in ("home", "away"))
            p, left = ref.get((i, "moneyline", 0)), g["start"] - now
            if not p or g["tbd"] or left <= timedelta(0) or not {h, a} <= self.state["xg"].keys() & self.state["teams"].keys():
                continue
            best = {"home": (decimal(p[2]), "Pinnacle"), "away": (decimal(p[3]), "Pinnacle")}
            for game, side, pay, book in offers:
                if game == i and pay > best[side][0]:
                    best[side] = (pay, book)
            q = chance(p[0], self.state, h, a, (date.fromisoformat(g["day"]) - EPOCH).days)
            look = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "fair": round(p[0], 4), "new": round(q, 4), **{s: [round(d, 4), b] for s, (d, b) in best.items()}}
            o = self.open.setdefault(i, {"day": g["day"], "teams": [h, a], "first": look})
            o["close"] = look["fair"]
            if left <= WINDOW:
                o["last"] = look

    def close(self, done, now):
        """Move finished games to the log. done: finished ESPN games."""
        self.log.touch()
        have = {json.loads(x)["id"] for x in self.log.read_text().splitlines()}
        with open(self.log, "a") as f:
            for r in done:
                if r["id"] in self.open and r["id"] not in have:
                    f.write(json.dumps({"id": r["id"], **self.open[r["id"]], "margin": r["home_score"] - r["away_score"]}, separators=(",", ":")) + "\n")
                    have.add(r["id"])
        self.open = {k: v for k, v in self.open.items() if k not in have and now - datetime.fromisoformat(v["first"]["at"]) < timedelta(days=7)}
        self.path.write_text(json.dumps(self.open, indent=0) + "\n")


def report(rows, look):
    """The paper bets at one look: [(units won, worth at Pinnacle's last chance)]."""
    out = []
    for r in rows:
        if x := r.get(look):
            win, side = max((x["new"] * x["home"][0] - 1, "home"), ((1 - x["new"]) * x["away"][0] - 1, "away"))
            if win > .01:
                pay, fair = x[side][0], r["close"] if side == "home" else 1 - r["close"]
                out.append((pay - 1 if (r["margin"] > 0) == (side == "home") else -1.0, fair * pay - 1))
    return out
