"""TabPFN candidate, walk-forward, trained on the latest 1,500 games. usage: tabpfn_dev.py KIND FIRST LAST"""
import json, sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tabpfn import TabPFNRegressor
from kilbook import data, models
kind, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
G = data.load(); G = G[G.season <= b].reset_index(drop=True)
P = {m: json.load(open(f"research/best_{kind}_{m}.json")) for m in ("fused", "market", "score") if Path(f"research/best_{kind}_{m}.json").exists()}
y = G.result if kind == "margin" else G.total
X = models.features(G, kind, P).astype("float32")
rows = []
for s in range(a, b + 1):
    tr = G.index[(G.season < s) & y.notna()][-1500:]; te = G.index[(G.season == s) & y.notna()]
    m = TabPFNRegressor(device="cpu", n_estimators=1, random_state=0, ignore_pretraining_limits=True).fit(X.loc[tr], y[tr])
    rows.append(pd.DataFrame({"game_id": G.game_id[te], "tabpfn": m.predict(X.loc[te])}))
    pd.concat(rows).to_csv(f".cache/tabpfn_{kind}_{a}_{b}.csv", index=False)
    print(s, flush=True)
