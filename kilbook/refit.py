"""Refits the settings behind our basketball, hockey and baseball lines (how fast ratings move, how much one game counts).

The ratings already learn from every result. Their settings were tuned once, on old seasons. Here changed copies compete with the settings
in use, and one replaces them only after being closer to the closing line on games it had never seen. Rules: docs/RESEARCH.md, section 28.

python -m kilbook.refit      check the competitors against the newest results and add new ones
"""
import json
import math
from itertools import groupby
from pathlib import Path

import numpy as np

from . import daily, learn

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "refit.json"
SETTINGS = ("s_line", "s_score", "q_week", "q_season")
AT_ONCE, TRIES, START, EVERY, DAYS, LAST = 2, 24, 100, 100, 14, 600
SKIP = {("nhl", "margin")}  # the plain side of a running comparison, and not what the site shows (nhl_out.py)


def walk(lg, kind, params, rows, state=None):
    """Our line for every recorded game under these settings, each made before that day's results were learned."""
    f, m = daily.restore(Path(state or ROOT / "kilbook" / "state") / f"{lg}_{kind}.npz", kind, params)
    at, out = (m["season"], m["week"]), {}
    for _, day in groupby(sorted(rows, key=lambda r: (r["day"], r["id"])), key=lambda r: r["day"]):
        day = list(day)
        at = daily.advance(f, day[0], *at)
        out.update({r["id"]: f.predict(r, r["season"])[0] for r in day})
        for r in day:
            daily.learn(f, r, kind)
    return out


def miss(r, kind, line):
    """Distance from the closing line, and from the result."""
    y = r["home_score"] - r["away_score"] if kind == "margin" else r["home_score"] + r["away_score"]
    return abs(line - r["lines"][kind]), abs(line - y)


def compare(rows, kind, ours, theirs):
    """How much closer `theirs` was: average and standard error (games on one day count as one group), and by result."""
    d, y, by = [], [], {}
    for r in rows:
        (a, ya), (b, yb) = miss(r, kind, ours[r["id"]]), miss(r, kind, theirs[r["id"]])
        d.append(a - b)
        y.append(ya - yb)
        by.setdefault(r["day"], []).append(a - b)
    n, m = len(d), learn.mean(d)
    g = len(by)
    se = math.sqrt(sum(sum(x - m for x in v) ** 2 for v in by.values()) * g / (g - 1)) / n if g > 1 else math.inf
    return m, se, learn.mean(y)


def changed(p, rng):
    return {**p, **{k: float(p[k] * math.exp(rng.normal(0, .35))) for k in SETTINGS}}


def step(m, lg, kind, base, rows, state=None):
    """One market's turn: check the competitors, replace the settings in use if one has earned it, then fill empty places."""
    lined = sorted((r for r in rows if r["lines"][kind] is not None), key=lambda r: (r["day"], r["id"]))
    if len(lined) < START:
        return m, []
    m = {"version": 0, "settings": None, "since": None, "next": 1, "entrants": [], "past": [], **m}
    now, today, notes = m["settings"] or base, max(r["day"] for r in rows), []
    ours, won, left = walk(lg, kind, now, rows, state), [], []
    for e in m["entrants"]:
        seen = [r for r in lined if r["day"] > e["born"]]
        theirs = walk(lg, kind, e["settings"], rows, state) if seen else {}
        e["games"] = len(seen)
        e["closer"] = round(compare(seen, kind, ours, theirs)[0], 3) if seen else None
        j = len(seen) // EVERY
        if j > e["checks"] and len({r["day"] for r in seen[:j * EVERY]}) >= DAYS:
            e["checks"] = j
            d, se, by_result = compare(seen[:j * EVERY], kind, ours, theirs)
            if d > learn.bar(e["version"], j) * se and by_result >= 0:
                won.append((d, e))
                continue
            if d < -2 * se or len(seen) >= LAST:
                m["past"].append({"version": e["version"], "born": e["born"], "games": len(seen), "closer": e["closer"], "won": False})
                notes.append(f"{lg} {kind}: version {e['version']} dropped after {len(seen)} games")
                continue
        left.append(e)
    m["entrants"] = left
    if won:
        d, e = max(won, key=lambda x: x[0])
        m["past"].append({"version": e["version"], "born": e["born"], "games": e["games"], "closer": e["closer"], "won": True, "replaced": m["version"]})
        m.update(version=e["version"], settings=e["settings"], since=today, entrants=[])  # the rest were judged against the old settings
        notes.append(f"{lg} {kind}: version {e['version']} is now in use, {d:.2f} closer to the closing line")
        now, ours = e["settings"], walk(lg, kind, e["settings"], rows, state)
    here = learn.mean([miss(r, kind, ours[r["id"]])[0] for r in lined])
    while len(m["entrants"]) < AT_ONCE:
        rng = np.random.default_rng([m["next"], len(lined)])
        tried = [(learn.mean([miss(r, kind, p[r["id"]])[0] for r in lined]), c) for c in (changed(now, rng) for _ in range(TRIES)) if (p := walk(lg, kind, c, rows, state))]
        best, c = min(tried, key=lambda x: x[0])
        if best >= here:
            break  # nothing looked better on past games; try again with more of them
        m["entrants"].append({"version": m["next"], "settings": c, "born": today, "checks": 0, "games": 0, "closer": None})
        m["next"] += 1
    return m, notes


def results(lg, folder):
    p = Path(folder) / f"games_{lg}.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def read(path=PATH):
    return json.loads(Path(path).read_text()) if Path(path).exists() else {}


def main(config, folder=ROOT / "data", state=None):
    path = Path(folder) / "refit.json"
    out = read(path)
    for lg in config:
        for kind in ("margin", "total"):
            if lg not in daily.SD or (lg, kind) in SKIP:
                continue
            key = f"{lg}-{kind}"
            m, notes = step(out.get(key, {}), lg, kind, config[lg][kind]["params"], results(lg, folder), state)
            if m:
                out[key] = m
                print(f"refit: {key} version {m['version']} in use; " + (", ".join(f"version {e['version']} {e['closer']} closer over {e['games']} games" for e in m["entrants"]) or "no competitor yet"))
            for n in notes:
                print(f"refit: {n}")
    path.write_text(json.dumps(out, indent=1) + "\n")
    return out


def show(board, games, leagues, config, compare_lines, chosen=None):
    """Put the line from the settings that won on the board. A pick from a running test keeps the number that test was built on."""
    chosen = read() if chosen is None else chosen
    for lg in {g["league"] for g in board} & daily.SD.keys():
        new = {k: m for k in ("margin", "total") if (m := chosen.get(f"{lg}-{k}")) and m["settings"] and (lg, k) not in SKIP}
        if not new:
            continue
        with_new = daily.Daily(lg, {k: {"params": new[k]["settings"] if k in new else config[lg][k]["params"]} for k in ("margin", "total")}, log=leagues[lg].log)
        for g in (g for g in board if g["league"] == lg):
            raw, line = games[(lg, g["id"])]
            if not (ours := with_new.price(raw)):
                continue
            for market, kind in zip(with_new.markets, ("margin", "total")):
                if kind not in new or g["markets"].get(market, {}).get("flag"):
                    continue
                g["ours"][market] = ours[market]
                if market in g["markets"]:
                    g["markets"][market] = {**compare_lines(lg, g["ours"], line)[market], "settings": new[kind]["version"]}


if __name__ == "__main__":
    main(json.loads((ROOT / "kilbook" / "config.json").read_text()))
