"""Freeze a league into the live loop: ratings through the last collected game, and its rules in config.json.
usage: snapshot.py LEAGUE"""
import json, sys
from datetime import timedelta
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kilbook import daily
from kilbook.ratings import Filter
lg = sys.argv[1]
rows, names = {}, {}
for x in map(json.loads, open(ROOT / f".cache/espn_{lg}.jsonl")):
    if x["stype"] not in (2, 3) or not x["books"] or x["home_score"] is None: continue
    x["day"] = pd.Timestamp(x["date"]).tz_convert("America/New_York").date().isoformat()
    rows[x["id"]] = daily.game_row(x, lg, x["books"])
    names.update({x["home_id"]: x["home_name"], x["away_id"]: x["away_name"]})
rows = sorted(rows.values(), key=lambda r: (r["day"], r["id"]))
rows = [r for r in rows if r["day"] < rows[-1]["day"]]  # the last day may be incomplete
now = {t for r in rows if r["season"] == rows[-1]["season"] for t in (r["home_team"], r["away_team"])}
path = ROOT / "kilbook/config.json"; config = json.loads(path.read_text()); config[lg] = {}
(ROOT / "kilbook/state").mkdir(exist_ok=True)
for k in ("margin", "total"):
    c = json.loads((ROOT / f"research/daily_{lg}_{k}.json").read_text())
    f, at = Filter(k, c["params"]), (None, None)
    for r in rows:
        at = daily.advance(f, r, *at); daily.learn(f, r, k)
    daily.save(ROOT / f"kilbook/state/{lg}_{k}.npz", f, season=at[0], week=at[1], names={t: n for t, n in names.items() if t in now}, through=rows[-1]["day"], games=len(rows))
    config[lg][k] = {"flag": None, "early_flag": c["flag"] if c.get("live") else None, "edge": False, "params": c["params"]}
path.write_text(json.dumps(config, indent=1) + "\n")
print(lg, len(rows), rows[-1]["day"], {k: v["early_flag"] for k, v in config[lg].items()})
