"""Apply docs/PROTOCOL.md.

evaluate.py dev       choose model + flag threshold on development seasons, write kilbook/config.json
evaluate.py holdout   score every candidate once with those choices, write data/backtest.json
NFL candidates come from bakeoff.py and tabpfn_dev.py; college ones are run here.
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kilbook import college, data, ratings

SPLIT = {"nfl": {"dev": (2010, 2019), "holdout": (2020, 2026)}, "cfb": {"dev": (2013, 2019), "holdout": (2020, 2025)}}
GRID = {"nfl": np.arange(1, 5.01, .5), "cfb": np.arange(1, 7.01, .5)}
SIMPLE = ["fused", "market", "score", "ridge_score", "ridge_line", "mean", "hedge", "lgbm_score", "lgbm_line", "tabpfn"]  # simplest first
LABEL = {"fused": "Market-fused ratings", "market": "Ratings from past lines only", "score": "Ratings from scores only",
         "ridge_score": "Ridge stack (scores)", "ridge_line": "Ridge stack (lines)", "mean": "Average of all", "hedge": "Online expert mix",
         "lgbm_score": "Boosted trees (scores)", "lgbm_line": "Boosted trees (lines)", "tabpfn": "TabPFN foundation model"}


def table(lg, kind, split):
    a, b = SPLIT[lg][split]
    G = (data if lg == "nfl" else college).load()
    if lg == "nfl":
        G = G[(G.season < 2026) | (G.week <= 15)]
    G = G[G.season <= b].reset_index(drop=True)
    m = kind == "margin"
    d = pd.DataFrame({"game_id": G.game_id, "season": G.season, "y": G.result if m else G.total,
                      "line": G.spread_line if m else G.total_line})
    price = [("home_spread_odds", "away_spread_odds"), ("over_odds", "under_odds")][not m]
    for c, p in zip(("up", "down"), price):
        d[c] = (G[p] if lg == "nfl" else pd.Series(-110.0, G.index)).fillna(-110.0)
    if lg == "cfb":
        for c in ("fused", "market", "score"):
            d[c] = ratings.run(G, kind, json.load(open(ROOT / f"research/best_cfb_{kind}_{c}.json")))[0]
    d = d[d.season.between(a, b) & d.y.notna() & d.line.notna()]
    if lg == "nfl":
        for f in ("bake", "tabpfn"):
            d = d.merge(pd.read_csv(ROOT / f".cache/{f}_{kind}_{a}_{b}.csv").drop(columns="VEGAS", errors="ignore"), on="game_id", validate="1:1")
    return d


def bets(d, col, t):
    """Units won per flagged game (stake 1); 0 = push."""
    gap = d[col] - d.line
    x = d[gap.abs() >= t].copy()
    up, r = gap[x.index] > 0, x.y - x.line
    price = np.where(up, x.up, x.down)
    pay = np.where(price > 0, price / 100, 100 / np.abs(price))
    x["units"] = np.where(r == 0, 0.0, np.where((r > 0) == up, pay, -1.0))
    return x


def record(x):
    w, l, p = int((x.units > 0).sum()), int((x.units < 0).sum()), int((x.units == 0).sum())
    n = w + l
    ph = w / n if n else 0
    half = float(1.96 * np.sqrt(ph * (1 - ph) / n)) if n else 0
    return {"w": w, "l": l, "p": p, "pct": round(100 * ph, 1), "lo": round(100 * (ph - half), 1), "hi": round(100 * (ph + half), 1),
            "units": round(float(x.units.sum()), 1), "roi": round(100 * float(x.units.mean()), 1) if len(x) else 0}


def mae(d, c):
    return round(float((d[c] - d.y).abs().mean()), 3)


def main(split):
    cfg_path, out = ROOT / "kilbook/config.json", {}
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    for lg in SPLIT:
        for kind in ("margin", "total"):
            d = table(lg, kind, split)
            cands = [c for c in SIMPLE if c in d]
            m = {c: mae(d, c) for c in cands}
            if split == "dev":
                pick = next(c for c in cands if m[c] <= min(m.values()) + .02)
                recs = {t: record(bets(d, pick, t)) for t in GRID[lg]}
                ok = [t for t in recs if recs[t]["w"] + recs[t]["l"] + recs[t]["p"] >= 300]
                t = max(ok, key=lambda t: recs[t]["roi"])
                edge = recs[t]["roi"] > 0
                if not edge:  # protocol amendment: mark only the largest disagreements
                    t = next(t for t in recs if sum(recs[t][k] for k in "wlp") <= .15 * len(d))
                cfg.setdefault(lg, {})[kind] = {"model": pick, "flag": float(t), "edge": edge, "params": json.load(
                    open(ROOT / f"research/best_{'cfb_' if lg == 'cfb' else ''}{kind}_{pick}.json"))}
                cfg[lg][kind]["dev"] = {"mae": m, "vegas": mae(d, "line"), "flagged": recs[t]}
                print(lg, kind, "->", pick, t, recs[t], "vegas", mae(d, "line"), m)
            else:
                c = cfg[lg][kind]
                x = bets(d, c["model"], c["flag"])
                out.setdefault(lg, {})[kind] = {
                    "model": c["model"], "flag": c["flag"], "edge": c["edge"], "games": len(d), "vegas": mae(d, "line"), "dev": c["dev"],
                    "candidates": [{"id": k, "name": LABEL[k], "dev": c["dev"]["mae"][k], "holdout": m[k], **{
                        "flagged": record(bets(d, k, c["flag"]))}} for k in cands],
                    "flagged": record(x), "seasons": {str(s): record(g) for s, g in x.groupby("season")},
                    "years": list(SPLIT[lg]["holdout"]), "dev_years": list(SPLIT[lg]["dev"])}
                print(lg, kind, "vegas", mae(d, "line"), "ours", m[c["model"]], record(x)); print("  ", m)
    if split == "dev":
        cfg_path.write_text(json.dumps(cfg, indent=1) + "\n")
    else:
        (ROOT / "data/backtest.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
