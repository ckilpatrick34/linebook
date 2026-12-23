"""Section 15: a transformer and boosted trees on player box scores, tested against the opening and closing line.

python -m research.deep predict LEAGUE LAG    (LAG 1: know results up to two days before, as when lines open; LAG 0: up to the day before)
python -m research.deep judge
python -m research.deep freeze LEAGUE         (train on everything and save the live model)
"""
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import norm

from kilbook import daily
from kilbook.data import CACHE
from kilbook.deep import BOX, MODELS, STATE, boxes, build, fit_net, fit_tree, kalman, use_net, use_tree

FOLDS = [((2023,), (2024,)), ((2023, 2024), (2025,)), ((2023, 2024, 2025), (2026, 2027))]
SEEDS = 3


def games(lg):
    rows = []
    for x in map(json.loads, open(CACHE / f"espn_{lg}.jsonl")):
        if x["stype"] not in (2, 3) or x["home_score"] is None:
            continue
        r = {"id": x["id"], "date": x["date"], "season": x["season"], "neutral": x["neutral"], "home_team": str(x["home_id"]), "away_team": str(x["away_id"]), "home_qb": None, "away_qb": None,
             "margin": x["home_score"] - x["away_score"], "total": x["home_score"] + x["away_score"]}
        for k in ("margin", "total"):
            r[f"{k}_mid"] = daily.consensus(x["books"], lg, k) if x["books"] else None  # the closing line, middle of all books
            for w, opening in (("open", True), ("close", False)):
                q = daily.prime(x["books"], lg, k, opening)
                r[f"{k}_{w}"], r[f"{k}_{w}_up"], r[f"{k}_{w}_down"] = q[1] if q else (None,) * 3
        rows.append(r)
    g = pd.DataFrame(rows).drop_duplicates("id")
    t = pd.to_datetime(g.date, utc=True, format="ISO8601").dt.tz_convert("America/New_York").dt.tz_localize(None)
    g["day"] = (t.dt.normalize() - pd.Timestamp("2022-01-01")).dt.days
    g["week"], g["dome"] = g.day // 7, 0
    num = [c for c in g if c.startswith(("margin", "total"))]
    g[num] = g[num].astype(float)
    for i, k in enumerate(("margin", "total")):
        g.loc[(g[f"{k}_mid"] - g[f"{k}_open"]).abs() > daily.SD[lg][i], f"{k}_open"] = np.nan  # broken quotes
    return g.sort_values(["day", "id"]).reset_index(drop=True)


def predict(lg, lag):
    g, box, cfg = games(lg), boxes(lg), json.loads(open("kilbook/config.json").read())
    par = {k: cfg[lg][k]["params"] if lg in cfg else json.loads(open(f"research/daily_{lg}_{k}.json").read())["params"] for k in ("margin", "total")}
    K = {(k, l): kalman(g, k, par[k], lag, l) for k in ("margin", "total") for l in (False, True)}
    T, S, Q = build(g, box, K, lag)
    cols, T = list(T), T.to_numpy(float)
    Y, out = g[["margin", "total"]].to_numpy(float), g.copy()
    for m in ("net", "tree"):
        out[f"{m}_margin"] = out[f"{m}_total"] = np.nan
    out["old_margin"], out["old_total"], out["fused_margin"], out["fused_total"] = (T[:, cols.index(c)] for c in ("k_margin", "k_total", "kl_margin", "kl_total"))
    print(lg, lag, T.shape, flush=True)
    for tr, te in FOLDS:
        train, test = np.flatnonzero(g.season.isin(tr)), np.flatnonzero(g.season.isin(te))
        for m, f in (("net", lambda s: use_net(fit_net(T[train], S[train], Q[train], Y[train], s), T[test], S[test], Q[test])), ("tree", lambda s: use_tree(fit_tree(T[train], Y[train], s), T[test]))):
            p = np.mean([f(s) for s in range(SEEDS)], 0)
            out.loc[test, [f"{m}_margin", f"{m}_total"]] = p
        print(lg, lag, te, {f"{m}_{k}": round(float(np.sqrt(np.mean((out.loc[test, f"{m}_{k}"] - Y[test, i]) ** 2))), 3) for m in ("net", "tree", "old", "fused") for i, k in enumerate(("margin", "total"))}, flush=True)
    out.to_pickle(CACHE / f"deep_{lg}_{lag}.pkl")


dec = lambda a: np.where(a > 0, a / 100, 100 / np.abs(a)) + 1


def judge():
    res = []
    for lg in BOX:
        for when, lag in (("open", 1), ("close", 0)):
            d = pd.read_pickle(CACHE / f"deep_{lg}_{lag}.pkl")
            for i, k in enumerate(("margin", "total")):
                L = f"{k}_{when}"
                x = d[d[[L, f"{L}_up", f"{L}_down", f"{k}_mid", f"net_{k}"]].notna().all(axis=1)].copy()
                X, r = np.stack([x[f"{m}_{k}"] - x[L] for m in MODELS], 1), (x[k] - x[L]).to_numpy()
                def blend(fit, use):
                    a, b, mu, sd = X[fit], r[fit], X[fit].mean(0), X[fit].std(0)
                    A = (a - mu) / sd
                    w = np.linalg.solve(A.T @ A + 100 * np.eye(len(MODELS)), A.T @ (b - b.mean()))
                    return (X[use] - mu) / sd @ w + b.mean(), float(np.std(b)), w
                def score(p, sd, use):
                    y = x[use]
                    up, u, dn, res_, L_ = p > 0, dec(y[f"{L}_up"]), dec(y[f"{L}_down"]), r[use], y[L]
                    pay = np.where(up, u, dn)
                    bet = norm.cdf(np.abs(p) / sd) * pay - 1 > .02
                    won = np.where(up, res_, -res_)
                    units = np.where(won == 0, 0, np.where(won > 0, pay - 1, -1.0))[bet]
                    s = np.where(up, 1, -1)
                    worth = (norm.cdf(s * (y[f"{k}_mid"] - L_) / daily.SD[lg][i]) * pay - 1)[bet]
                    e = lambda v: [round(100 * float(v.mean()), 2), round(100 * float(1.96 * v.std() / np.sqrt(len(v))), 2)] if len(v) > 1 else None
                    return {"games": int(use.sum()), "explained": round(100 * float(1 - np.sum((res_ - p) ** 2) / np.sum(res_ ** 2)), 2), "bets": int(bet.sum()), "roi": e(units), "worth": e(worth) if when == "open" else None}
                S_ = {y: (x.season == y).to_numpy() for y in (2024, 2025)}
                old, new = S_[2024] | S_[2025], (x.season >= 2026).to_numpy()
                (pa, sa, _), (pb, sb, _) = blend(S_[2024], S_[2025]), blend(S_[2025], S_[2024])
                a, b = score(pa, sa, S_[2025]), score(pb, sb, S_[2024])
                pn, sn, w = blend(old, new)
                res.append({"league": lg, "market": k, "line": when, "weights": dict(zip(MODELS, w.round(2).tolist())), "fit24_on25": a, "fit25_on24": b, "check": score(pn, sn, new)})
                print(json.dumps(res[-1]), flush=True)
    json.dump(res, open("research/deep.json", "w"), indent=1)


def freeze(lg):
    import torch
    g, box, cfg = games(lg), boxes(lg), json.loads(open("kilbook/config.json").read())
    K = {(k, l): kalman(g, k, cfg[lg][k]["params"], 1, l) for k in ("margin", "total") for l in (False, True)}
    T, S, Q = build(g, box, K, 1)
    T, Y = T.to_numpy(float), g[["margin", "total"]].to_numpy(float)
    torch.save({"net": [fit_net(T, S, Q, Y, s) for s in range(SEEDS)], "tree": [fit_tree(T, Y, s) for s in range(SEEDS)]}, STATE / f"deep_{lg}.pt")
    g[["id", "date", "season", "neutral", "home_team", "away_team", "margin", "total"]].to_csv(STATE / f"deep_{lg}.csv.gz", index=False)
    d, path = pd.read_pickle(CACHE / f"deep_{lg}_1.pkl"), STATE / "deep_stack.json"  # predictions made without seeing those games
    out = json.loads(path.read_text()) if path.exists() else {}
    out[lg] = {}
    for k in ("margin", "total"):
        x = d[d[[f"{k}_open", f"{k}_open_up", f"{k}_open_down", f"{k}_mid", f"net_{k}"]].notna().all(axis=1)]
        X, r = np.stack([x[f"{m}_{k}"] - x[f"{k}_open"] for m in MODELS], 1), (x[k] - x[f"{k}_open"]).to_numpy()
        mu, sd = X.mean(0), X.std(0)
        A = (X - mu) / sd
        w = np.linalg.solve(A.T @ A + 100 * np.eye(len(MODELS)), A.T @ (r - r.mean()))
        out[lg][k] = {"mu": mu.round(4).tolist(), "sd": sd.round(4).tolist(), "w": w.round(4).tolist(), "b": round(float(r.mean()), 4), "spread": round(float(r.std()), 3), "games": len(x)}
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(lg, "frozen on", len(g), "games to", g.date.max(), out[lg])


if __name__ == "__main__":
    judge() if sys.argv[1] == "judge" else freeze(sys.argv[2]) if sys.argv[1] == "freeze" else predict(sys.argv[2], int(sys.argv[3]))
