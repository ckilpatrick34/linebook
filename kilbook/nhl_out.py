"""Our NHL chance: the rating, moved by shots, goalies and rest (docs/RESEARCH.md, sections 21 to 23 and 27).

python -m kilbook.nhl_out    rebuild team and goalie form from the league's box scores into data/nhl_form.json (needs pyarrow)
live.py shows this chance, and writes it down beside the plain rating's with the prices on offer. Nothing is bet.
"""
import json
import math
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist

from .data import CACHE, _get

ROOT, N, SD = Path(__file__).resolve().parent.parent, NormalDist(), 2.5
URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/nhl_{}/{}_{}.parquet"
P = json.loads((ROOT / "kilbook" / "nhl_out.json").read_text())  # frozen by test 21
AVG, HFA, FIRST, WINDOW, EPOCH = 0.905, 2.0, 2023, timedelta(minutes=60), date(2018, 1, 1)
ABBR = {"TB": "TBL", "NJ": "NJD", "SJ": "SJS", "LA": "LAK", "UTAH": "UTA"}  # ESPN's abbreviation: the league's, where they differ


def key(name):
    """'Jacob Markström' and 'J. Markstrom' are one goalie."""
    w = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().replace(".", " ").split()
    return f"{w[0][0]} {' '.join(w[1:])}" if len(w) > 1 else name.lower()


class Form:
    def __init__(self):
        self.sv, self.sh, self.ref, self.shot, self.day, self.season = {}, {}, {}, defaultdict(float), {}, None

    def val(self, p):
        """Goals saved above average on 29 shots, pulled towards average when he has faced few."""
        return 29 * self.sv.get(p, 0.0) / (self.sh.get(p, 0.0) + P["cfg"]["shrink"])

    def learn(self, day, season, games):
        """One day's games. Each: (neutral, {"home"/"away": (team, starter, [(goalie, shots faced, saves)])})"""
        if season != self.season:
            self.season, self.shot = season, defaultdict(float, {t: v * 0.5 for t, v in self.shot.items()})
        lam, mem, k = 0.5 ** (1 / P["cfg"]["half"]), P["cfg"]["mem"], P["cfg"]["k"]
        for neutral, g in games:
            H, A = g["home"], g["away"]
            for t, q, _ in (H, A):
                self.ref[t] = self.ref.get(t, self.val(q)) + mem * (self.val(q) - self.ref.get(t, self.val(q)))
            for p, n, m in H[2] + A[2]:
                self.sv[p], self.sh[p] = self.sv.get(p, 0) * lam + m - AVG * n, self.sh.get(p, 0) * lam + n
            miss = sum(n for _, n, _ in A[2]) - sum(n for _, n, _ in H[2]) - (0 if neutral else HFA) - (self.shot[H[0]] - self.shot[A[0]])
            self.shot[H[0]] += k * miss
            self.shot[A[0]] -= k * miss
            self.day[H[0]] = self.day[A[0]] = day

    def out(self):
        return {"teams": {t: {"ref": self.ref[t], "shots": self.shot[t], "day": self.day[t]} for t in self.ref}, "goalies": {p: self.val(p) for p in self.sh}}


def chance(ours, form, home, away, goalies, day):
    """The home team's chance. ours: our real chance, 0 to 1. goalies: names, or None for one not announced, who then counts as usual."""
    t = [form["teams"][x] for x in (home, away)]
    d = [0.0 if g is None else form["goalies"].get(key(g), 0.0) - x["ref"] for g, x in zip(goalies, t)]
    tired = [float(day - x["day"] == 1) for x in t]
    w = P["w"]
    return N.cdf(w[0] * N.inv_cdf(ours) + w[1] * (d[0] - d[1]) + w[2] * (t[0]["shots"] - t[1]["shots"]) + w[3] * (tired[0] - tired[1]))


def fresh(folder, now):
    """Team and goalie form, or None if it is missing or old."""
    state = folder / "nhl_form.json"
    form = json.loads(state.read_text()) if state.exists() else None
    return form if form and now - datetime.fromisoformat(form["made"]) < timedelta(hours=40) else None


def price(g, ours, form):
    """This model's chance in percent for an ESPN game, or None if a team is unknown."""
    h, a = (ABBR.get(g[f"{s}_abbr"], g[f"{s}_abbr"]) for s in ("home", "away"))
    if not {h, a} <= form["teams"].keys():
        return None
    who = [g.get(f"{s}_sp_name") for s in ("home", "away")]
    return 100 * chance(min(max(ours / 100, .02), .98), form, h, a, who, (date.fromisoformat(g["day"]) - EPOCH).days)


def undone(folder):
    """Section 27's check, made once on the first 300 games: is the plain rating at least as good?"""
    log = folder / "nhl_out.jsonl"
    rows = [json.loads(x) for x in log.read_text().splitlines()][:300] if log.exists() else []
    loss = lambda k: -sum(math.log((r["last"][k] if r["margin"] > 0 else 100 - r["last"][k]) / 100) for r in rows)
    return len(rows) == 300 and loss("new") >= loss("old")


def shown(games, ours, folder, now):
    """{game id: chance for the site}, for the games this model can price."""
    form = None if undone(folder) else fresh(folder, now)
    return {g["id"]: round(p, 1) for g in games if form and (p := price(g, ours[g["id"]], form)) is not None}


def watch(games, ours, lines, done, folder, now):
    """Write down each game at the first price we see and again in its last hour, then its result.
    ours: {game id: our real chance in percent}; lines: {game id: the prices on offer}"""
    path, log = folder / "nhl_out.json", folder / "nhl_out.jsonl"
    log.touch()
    wait = json.loads(path.read_text()) if path.exists() else {}
    have = {json.loads(x)["id"] for x in log.read_text().splitlines()}
    with open(log, "a") as f:
        for r in done:
            if r["id"] in wait and r["id"] not in have and "last" in wait[r["id"]]:
                f.write(json.dumps({"id": r["id"], **wait[r["id"]], "margin": r["home_score"] - r["away_score"], "close": r["lines"]["margin"] and round(100 * N.cdf(r["lines"]["margin"] / SD), 2)}, separators=(",", ":")) + "\n")
                have.add(r["id"])
    start = lambda g: datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00"))
    wait = {k: v for k, v in wait.items() if k not in have and now - datetime.fromisoformat(v["first"]["at"]) < timedelta(days=7)}
    if form := fresh(folder, now):
        for g in games:
            h, a = (ABBR.get(g[f"{s}_abbr"], g[f"{s}_abbr"]) for s in ("home", "away"))
            line, left = lines.get(g["id"]), start(g) - now
            if g["id"] not in ours or not line or line.get("home_price") is None or line.get("away_price") is None or g["tbd"] or left <= timedelta(0) or not {h, a} <= form["teams"].keys():
                continue
            if g["id"] in wait and left > WINDOW:
                continue
            who = [g.get(f"{s}_sp_name") for s in ("home", "away")]
            look = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "old": ours[g["id"]], "new": round(price(g, ours[g["id"]], form), 2), "home": line["home_price"], "away": line["away_price"], "goalies": who}
            wait.setdefault(g["id"], {"day": g["day"], "teams": [h, a], "first": look})
            if left <= WINDOW:
                wait[g["id"]]["last"] = look
    path.write_text(json.dumps(wait, indent=0) + "\n")


def reader(refresh):
    import pandas as pd
    return lambda k, f, y: pd.read_parquet(_get(URL.format(k, f, y), CACHE / f"nhl_{f}_{y}.parquet", y == refresh))


def history(years, refresh=None):
    """([(day, season, [games])], {game: its teams}) from the league's box scores."""
    import pandas as pd
    read = reader(refresh)
    s = pd.concat([read("schedules", "nhl_schedule", y) for y in years]).drop_duplicates("game_id")
    team = {r.game_id: {"home": r.home_team_abbr, "away": r.away_team_abbr} for r in s[s.game_type.isin(["R", "P"])].itertuples()}
    b = pd.concat([read("goalie_boxscores", "goalie_box", y).assign(year=y) for y in years]).drop_duplicates(["game_id", "player_id"])
    b = b[b.game_id.isin(team)].assign(day=(pd.to_datetime(b.game_date) - pd.Timestamp(EPOCH)).dt.days)
    days = defaultdict(list)
    for (day, year, gid), d in b.sort_values(["day", "game_id"]).groupby(["day", "year", "game_id"]):
        g = {}
        for side, x in d.groupby("home_away"):
            w = x[x.starter.fillna(False).astype(bool)]
            if len(w) == 1:
                g[side] = (team[gid][side], key(w.player_name.iloc[0]), [(key(r.player_name), float(r.shots_against), float(r.saves)) for r in x.itertuples() if (r.shots_against or 0) > 0])
        if len(g) == 2:
            days[day, year].append((0, g))
    return [(d, y, v) for (d, y), v in sorted(days.items())], team


def main():
    t = date.today()
    last, f = t.year + (t.month >= 9), Form()  # a season is named by the year it ends
    h, team = history(range(FIRST, last + 1), last)
    for day, year, games in h:
        f.learn(day, year, games)
    s, through = f.out(), EPOCH + timedelta(days=int(h[-1][0]))
    s = {"teams": {t: {"ref": round(v["ref"], 4), "shots": round(v["shots"], 3), "day": int(v["day"])} for t, v in s["teams"].items()}, "goalies": {p: round(v, 4) for p, v in s["goalies"].items()}}
    try:  # section 26's paper test must never cost the site its chance
        from . import nhl_edge
        s["xg"] = {t: round(v, 4) for t, v in nhl_edge.form(nhl_edge.shots((last - 1, last), reader(last), team)).items()}
    except Exception as e:
        print(f"nhl edge: no shot form, {type(e).__name__}: {e}")
    (ROOT / "data" / "nhl_form.json").write_text(json.dumps({"made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "through": str(through), **s}, indent=0) + "\n")
    print(f"nhl form: {len(s['teams'])} teams and {len(s['goalies'])} goalies through {through}")


if __name__ == "__main__":
    main()
