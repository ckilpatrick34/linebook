"""Test 5 in docs/RESEARCH.md.  usage: wcbb_totals.py [score]"""
import json, sys
args = sys.argv[1:]; sys.argv = ["x", "wcbb", "total"]
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_sports as D
import numpy as np
from kilbook import daily
FLAG = 1.76
c = json.loads((D.ROOT / "research/daily_wcbb_total.json").read_text())
last = {}
for x in map(json.loads, open(D.ROOT / ".cache/espn_wcbb.jsonl")):
    if q := daily.prime(x["books"], "wcbb", "total"): last[x["id"]] = q[1]
d = D.G.assign(p=D.run(D.G, c["params"])); d = d[d.y.notna()]
shut = d.assign(open=d.id.map(lambda i: last.get(i, (np.nan,) * 3)[0]), up=d.id.map(lambda i: last.get(i, (np.nan,) * 3)[1]), down=d.id.map(lambda i: last.get(i, (np.nan,) * 3)[2]))
out = {}
for name, seasons in (("old", D.SPLIT[0]),) + ((("new", D.SPLIT[1]),) if "score" in args else ()):
    for when, t in (("open", d), ("close", shut)):
        t = t[t.season.isin(seasons) & t.open.notna() & t.close.notna()]; x = D.bets(t, FLAG); r = D.score(x)
        out[f"{name}_{when}"] = {"games": len(t), **{k: r[k] for k in ("w", "l", "p", "pct", "lo", "hi", "even", "units", "roi")}}
        print(name, when, out[f"{name}_{when}"])
        if name == "old": print("    by side", {("over" if s > 0 else "under"): (lambda r: (r["w"], r["l"], r["roi"]))(D.score(g)) for s, g in x.groupby(np.sign(x.p - x.open))}, "by season", {int(s): (lambda r: (r["w"], r["l"], r["roi"]))(D.score(g)) for s, g in x.groupby("season")})
if "score" in args: (D.ROOT / "research/wcbb_totals.json").write_text(json.dumps({"flag": FLAG, "params": c["params"], **out}, indent=1) + "\n")
