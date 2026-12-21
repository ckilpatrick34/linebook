"""Load college (FBS) results and closing lines in the same shape as the NFL table."""
import json
import urllib.error
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .data import CACHE, _get

BASE = "https://raw.githubusercontent.com/sportsdataverse/cfbfastR-data/main/"
FIRST_SEASON = 2006
LAST_ARCHIVED = 2025  # later closing lines are collected by our own pipeline
LINES = Path(__file__).resolve().parent.parent / "data" / "cfb_lines.json"  # {game_id: [home spread, total]}


def _schedules(last, refresh):
    out = []
    for y in range(FIRST_SEASON, last + 1):
        try:
            p = _get(f"{BASE}schedules/csv/cfb_schedules_{y}.csv", CACHE / f"cfb_{y}.csv", refresh and y == last)
        except urllib.error.HTTPError as e:
            if y == last and e.code == 404:  # new season not published yet
                continue
            raise
        d = pd.read_csv(p, low_memory=False)
        out.append(d[["game_id", "season", "week", "season_type", "start_date", "neutral_site", "home_id", "home_team",
                      "home_division", "home_points", "away_id", "away_team", "away_division", "away_points", "completed"]])
    return pd.concat(out, ignore_index=True)


def _archive_lines(g):
    """Median closing number across books, from the home side (positive = home favoured)."""
    d = pd.read_csv(_get(BASE + "betting/csv/cfb_line_odds.csv.gz", CACHE / "cfb_lines.csv.gz", False), low_memory=False)
    d = d[d.game_id.notna() & d.market_type.isin(["spread", "total"])]
    d = d.assign(game_id=d.game_id.astype("int64"), lines=pd.to_numeric(d.lines, errors="coerce")).dropna(subset=["lines"])
    d = d.merge(g[["game_id", "season", "home_id", "away_id"]], on="game_id", suffixes=("_x", ""))
    total = d[d.market_type == "total"].groupby("game_id").lines.median()
    s = d[d.market_type == "spread"]
    # Rows carry an abbreviation, not a team id: within a season, an abbreviation is the team present in all its games.
    # One seen in under three games (an FCS visitor) is ambiguous, so the opponent's row is used instead.
    u = s[["season", "game_id", "abbr", "home_id", "away_id"]].drop_duplicates()
    n = pd.concat([u.rename(columns={c: "team"})[["season", "abbr", "team"]] for c in ("home_id", "away_id")])
    n = n.value_counts().reset_index(name="n").sort_values("n", ascending=False).drop_duplicates(["season", "abbr"])
    s = s.merge(n.loc[n.n >= 3, ["season", "abbr", "team"]], on=["season", "abbr"])
    home, away = s.team == s.home_id, s.team == s.away_id
    s = s.assign(home_line=np.where(home, -s.lines, s.lines))[home ^ away]
    return s.groupby("game_id").home_line.median(), total


def load(refresh=False):
    last = date.today().year - (date.today().month < 8)  # a season runs August to January
    g = _schedules(last, refresh)
    g = g[(g.home_division == "fbs") | (g.away_division == "fbs")].drop_duplicates("game_id")
    g["game_id"] = g.game_id.astype("int64")
    spread, total = _archive_lines(g)
    g["spread_line"], g["total_line"] = g.game_id.map(spread), g.game_id.map(total)
    own = json.loads(LINES.read_text()) if LINES.exists() else {}
    for i, c in enumerate(("spread_line", "total_line")):
        g[c] = g[c].fillna(g.game_id.map({int(k): v[i] for k, v in own.items() if v[i] is not None}))
    for s in ("home", "away"):
        g[f"{s}_name"] = g[f"{s}_team"]
        g[f"{s}_team"] = g[f"{s}_id"].astype("Int64").astype(str)
        g[f"{s}_qb"] = None
        g[f"{s}_points"] = pd.to_numeric(g[f"{s}_points"], errors="coerce").where(g.completed.astype(bool))
    g["fbs"] = (g.home_division == "fbs") & (g.away_division == "fbs")
    g["kickoff"] = pd.to_datetime(g.start_date, utc=True, format="ISO8601")
    local = g.kickoff.dt.tz_convert("America/New_York")
    g["gameday"] = local.dt.strftime("%Y-%m-%d")
    g["playoff"] = (g.season_type == "postseason").astype(int)
    g["week"] = g.week + 30 * g.playoff
    g["neutral"], g["dome"] = g.neutral_site.astype(bool).astype(int), 0
    g["result"], g["total"] = g.home_points - g.away_points, g.home_points + g.away_points
    g["epa_margin"] = g["epa_total"] = np.nan
    # Games against lower-division (FCS) teams are left out: those opponents vary too much to share one rating.
    return g[g.fbs].sort_values(["gameday", "game_id"]).reset_index(drop=True)


def collect_lines(refresh=False):
    """Save the closing line of every finished game the archive does not cover. Asks for each game once."""
    from concurrent.futures import ThreadPoolExecutor

    from . import espn
    g = load(refresh)
    g = g[(g.season > LAST_ARCHIVED) & g.result.notna()]
    own = json.loads(LINES.read_text()) if LINES.exists() else {}
    todo = [i for i in g.game_id.astype(str) if i not in own]
    with ThreadPoolExecutor(4) as ex:
        for i, o in zip(todo, ex.map(lambda i: espn.odds("cfb", i), todo)):
            own[i] = [o["spread"], o["total"]] if o else [None, None]
    LINES.parent.mkdir(exist_ok=True)
    LINES.write_text(json.dumps(dict(sorted(own.items())), separators=(",", ":")).replace("],", "],\n") + "\n")
    return len(todo)
