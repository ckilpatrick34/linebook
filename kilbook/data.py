"""Load NFL schedules, results, closing lines (nflverse) and team EPA."""
import os
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

GAMES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
STATS_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_team/stats_team_week_{}.csv"
CACHE = Path(os.environ.get("KILBOOK_CACHE", Path(__file__).resolve().parent.parent / ".cache"))
MOVED = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
FIRST_SEASON = 1999


def _get(url, path, refresh):
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        req = urllib.request.Request(url, headers={"User-Agent": "kilbook"})
        with urllib.request.urlopen(req, timeout=60) as r:
            tmp.write_bytes(r.read())
        tmp.replace(path)
    return path


def load_games(refresh=False):
    g = pd.read_csv(_get(GAMES_URL, CACHE / "games.csv", refresh), low_memory=False)
    for c in ("home_team", "away_team"):
        g[c] = g[c].replace(MOVED)
    g["kickoff"] = pd.to_datetime(g.gameday + " " + g.gametime.fillna("13:00")).dt.tz_localize(
        "America/New_York").dt.tz_convert("UTC")
    g["neutral"] = (g.location == "Neutral").astype(int)
    g["dome"] = g.roof.isin(["dome", "closed"]).astype(int)
    g["playoff"] = (g.game_type != "REG").astype(int)
    g["rest"] = (g.home_rest - g.away_rest).clip(-7, 7)
    for s in ("home", "away"):
        g[f"{s}_qb"] = g[f"{s}_qb_id"].fillna(g[f"{s}_qb_name"])
    return g.sort_values(["gameday", "game_id"]).reset_index(drop=True)


def load_epa(last_season, refresh=False):
    """Net scrimmage EPA per team-game. Only the current season is re-downloaded."""
    out = []
    for y in range(FIRST_SEASON, last_season + 1):
        try:
            p = _get(STATS_URL.format(y), CACHE / f"st_{y}.csv", refresh and y == last_season)
        except urllib.error.HTTPError as e:
            if y == last_season and e.code == 404:  # new season not published yet
                continue
            raise
        d = pd.read_csv(p, usecols=["season", "week", "team", "opponent_team", "passing_epa", "rushing_epa"])
        out.append(d)
    d = pd.concat(out)
    d["team"] = d.team.replace(MOVED)
    d["epa"] = d.passing_epa.fillna(0) + d.rushing_epa.fillna(0)
    return d[["season", "week", "team", "epa"]].drop_duplicates(["season", "week", "team"])


def load(refresh=False):
    g = load_games(refresh)
    e = load_epa(int(g.season.max()), refresh)
    for s in ("home", "away"):
        g = g.merge(e.rename(columns={"team": f"{s}_team", "epa": f"{s}_epa"}),
                    on=["season", "week", f"{s}_team"], how="left")
    g["epa_margin"] = g.home_epa - g.away_epa
    g["epa_total"] = g.home_epa + g.away_epa
    return g.sort_values(["gameday", "game_id"]).reset_index(drop=True)
