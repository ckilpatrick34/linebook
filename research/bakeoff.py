"""Walk-forward comparison, one season at a time. usage: bakeoff.py KIND FIRST LAST"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kilbook import data, models
kind, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
G = data.load(); G = G[(G.season <= b)].reset_index(drop=True)
P = {m: json.load(open(f"research/best_{kind}_{m}.json")) for m in ("fused", "market", "score") if Path(f"research/best_{kind}_{m}.json").exists()}
y = (G.result if kind == "margin" else G.total); line = G.spread_line if kind == "margin" else G.total_line
X = models.features(G, kind, P)
out = X[[c for c in P]].copy()
for m in ("ridge", "lgbm"):
    for tgt, t in (("score", y), ("line", line)):  # learn from results, or distil the market
        out[f"{m}_{tgt}"] = np.nan
        for s in range(a, b + 1):
            tr = (G.season.between(2002, s - 1) & y.notna()).values; te = (G.season == s).values
            out.loc[te, f"{m}_{tgt}"] = models.make(m).fit(X[tr], t[tr]).predict(X[te])
ok = ((G.season >= a) & y.notna()).values
# Online aggregation of experts (exponentially weighted, updated each day)
E = out.loc[ok].copy(); yy = y[ok].values; days = G.gameday[ok].values
L = np.zeros(E.shape[1]); agg = np.zeros(len(E))
for d in pd.unique(days):
    i = days == d; w = np.exp(-.002 * (L - L.min())); w /= w.sum()
    agg[i] = E.values[i] @ w; L += ((E.values[i] - yy[i][:, None]) ** 2).sum(0) / 13
E["hedge"] = agg; E["mean"] = out.loc[ok].mean(axis=1)
E["VEGAS"] = line[ok]
if __name__ == "__main__":
    for c in E:
        gap = (E[c] - line[ok]).values; r = np.sign(gap) * (yy - line[ok].values)
        s = f"{c:12s} MAE {np.abs(E[c]-yy).mean():.3f}  toVegas {np.abs(gap).mean():.2f} "
        for t in (0, 1, 2, 3, 4, 5):
            k = (np.abs(gap) >= t) & (gap != 0) & (r != 0); s += f"| >={t}: {(r[k]>0).mean()*100 if k.any() else 0:.1f}% n{k.sum()} "
        print(s)
    E.assign(game_id=G.game_id[ok]).to_csv(f".cache/bake_{kind}_{a}_{b}.csv", index=False)
