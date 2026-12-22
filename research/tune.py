"""Random search of filter settings, development seasons only.
usage: tune.py margin|total fused|market|score SAMPLES WORKERS [nfl|cfb]"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kilbook import college, data, ratings

CFB = sys.argv[5:] == ["cfb"]
G = college.load() if CFB else data.load()
G = G[G.season <= 2019].reset_index(drop=True)
DEV = ((G.season >= 2013) & G.fbs & G.spread_line.notna() & G.total_line.notna() & G.result.notna()).values if CFB else (G.season >= 2010).values

def score(a):
    kind, p = a
    pred, _ = ratings.run(G, kind, p)
    y = G.result if kind == "margin" else G.total
    l = G.spread_line if kind == "margin" else G.total_line
    return float(np.abs(pred - y)[DEV].mean()), float(np.abs(pred - l)[DEV].mean())

def cand(kind, mode, n, rng):
    base = ratings.MARGIN if kind == "margin" else ratings.TOTAL
    for i in range(n):
        p = dict(base)
        f = lambda a, b: float(np.exp(rng.uniform(np.log(a), np.log(b))))
        p.update(s_line=f(.8, 6), s_score=f(9, 40), q_week=f(.05, 2.5), q_season=f(2, 20),
                 rho=rng.uniform(.5, .97), qb_var=f(.5, 25), qb_mean=-rng.uniform(0, 5))
        p["s_epa"] = f(9, 40) if kind == "margin" else 0.0
        if CFB: p.update(s_score=f(9, 30), q_season=f(5, 120), q_week=f(.1, 6), s_epa=0.0, team_var=150.0 if kind == "margin" else 60.0)
        if mode == "score": p["s_line"] = 0.0
        if mode == "market": p["s_score"] = p["s_epa"] = 0.0
        yield kind, p

if __name__ == "__main__":
    kind, mode, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    cs = list(cand(kind, mode, n, np.random.default_rng(1)))
    with ProcessPoolExecutor(int(sys.argv[4])) as ex: r = list(ex.map(score, cs, chunksize=2))
    o = sorted(range(n), key=lambda i: r[i][0])
    y = G.result if kind == "margin" else G.total; l = G.spread_line if kind == "margin" else G.total_line
    print(kind, mode, "vegas", round(np.abs(l-y)[DEV].mean(), 4))
    for i in o[:4]: print([round(v, 3) for v in r[i]], {k: round(v, 2) for k, v in cs[i][1].items()})
    json.dump(cs[o[0]][1], open(f"research/best_{'cfb_' if CFB else ''}{kind}_{mode}.json", "w"), indent=1)
