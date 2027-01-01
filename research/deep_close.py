"""Test 33 (docs/RESEARCH.md): the deep model's disagreements fitted to where the line closes, not to the score."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).parents[1]))
from kilbook import daily
from kilbook.deep import MODELS

CACHE = Path(__file__).parents[1] / ".cache"
dec = lambda p: np.where(p > 0, 1 + p / 100, 1 + 100 / np.abs(p))


def table(lg, k):
    d = pd.read_pickle(CACHE / f"deep_{lg}_1.pkl")
    return d[d[[f"{k}_open", f"{k}_open_up", f"{k}_open_down", f"{k}_mid", f"net_{k}"]].notna().all(axis=1)].copy()


def fit(X, r):
    mu, sd = X.mean(0), X.std(0)
    A = (X - mu) / sd
    return {"mu": mu, "sd": sd, "w": np.linalg.solve(A.T @ A + 100 * np.eye(A.shape[1]), A.T @ (r - r.mean())), "b": r.mean(), "spread": r.std()}


use = lambda z, X: (X - z["mu"]) / z["sd"] @ z["w"] + z["b"]


def bets(x, k, p, sd, lg):
    """(worth at the close, units) of every bet whose price is worth over 2% if the result is p from the line, give or take sd."""
    up = p > 0
    pay = np.where(up, dec(x[f"{k}_open_up"]), dec(x[f"{k}_open_down"]))
    on = norm.cdf(np.abs(p) / sd) * pay - 1 > .02
    s = np.where(up, 1, -1)
    won = s * (x[k] - x[f"{k}_open"])
    worth = norm.cdf(s * (x[f"{k}_mid"] - x[f"{k}_open"]) / daily.SD[lg][k == "total"]) * pay - 1
    units = np.where(won == 0, 0, np.where(won > 0, pay - 1, -1.0))
    return np.asarray(worth)[on] * 100, units[on] * 100


def say(v):
    return {"bets": len(v[0]), **{n: [round(float(a.mean()), 2), round(float(1.96 * a.std() / len(a) ** .5), 2)] if len(a) > 1 else None for n, a in zip(("worth", "roi"), v)}}


def freeze():
    """The cells that went on, fitted on every season we have, for kilbook/deep.py."""
    out = {}
    for k in ("margin", "total"):
        x = table("ncaab", k)
        z = fit(np.stack([x[f"{m}_{k}"] - x[f"{k}_open"] for m in MODELS], 1), (x[f"{k}_mid"] - x[f"{k}_open"]).to_numpy())
        out[k] = {n: np.round(v, 4).tolist() for n, v in z.items()} | {"games": len(x)}
    (Path(__file__).parents[1] / "kilbook" / "state" / "deep_move.json").write_text(json.dumps({"ncaab": out}, indent=1) + "\n")


def live():
    """The silent test so far: the new rule's bets in data/deep_looks.jsonl at ESPN's closing line."""
    from kilbook import deep, espn
    from kilbook.ledger import when
    from datetime import datetime, timedelta, timezone
    leagues, rows = {}, [json.loads(r) for r in open(Path(__file__).parents[1] / "data" / "deep_looks.jsonl")]
    done = []
    for r in rows:
        if r.get("bet") and datetime.now(timezone.utc) - when(r["kickoff"]) > timedelta(hours=4):
            lg = leagues.setdefault(r["league"], daily.Daily(r["league"], json.loads((Path(__file__).parents[1] / "kilbook" / "config.json").read_text())[r["league"]]))
            close = lg.close(espn.books(r["league"], r["game"])).get(r["market"])
            if close is not None:
                s, price = (1, r["up"]) if r["by"] > 0 else (-1, r["down"])
                done.append({"id": r["id"], "kickoff": r["kickoff"], "market": r["market"], "value": 100 * (norm.cdf(s * (close - r["line"]) / daily.SD[r["league"]][r["market"] == "total"]) / daily.prob(price) - 1)})
    print(len(rows), "lines seen,", sum(bool(r.get("bet")) for r in rows), "bets,", len(done), "graded")
    for m in ("spread", "total", None):
        v = np.array([d["value"] for d in done if m in (None, d["market"])])
        if len(v) > 1:
            print(m or "all", len(v), "worth", v.mean().round(2), "+-", (1.96 * v.std() / len(v) ** .5).round(2))
    print(deep.verdict(done))


if __name__ == "__main__":
    if sys.argv[1:]:
        sys.exit({"freeze": freeze, "live": live}[sys.argv[1]]())
    res = []
    for lg in ("ncaab", "wcbb"):
        for k in ("margin", "total"):
            x = table(lg, k)
            X = np.stack([x[f"{m}_{k}"] - x[f"{k}_open"] for m in MODELS], 1)
            score, move, yr = (x[k] - x[f"{k}_open"]).to_numpy(), (x[f"{k}_mid"] - x[f"{k}_open"]).to_numpy(), x.season.to_numpy()
            def run(a, b):
                new, old = fit(X[a], move[a]), fit(X[a], score[a])
                p = use(new, X[b])
                return bets(x[b], k, p, daily.SD[lg][k == "total"], lg), bets(x[b], k, use(old, X[b]), old["spread"], lg), round(float(np.corrcoef(p, move[b])[0, 1]), 3), new
            A, B = run(yr == 2024, yr == 2025), run(yr == 2025, yr == 2024)
            C = run((yr == 2024) | (yr == 2025), yr >= 2026)
            both = lambda i: say([np.concatenate(v) for v in zip(A[i], B[i])])
            res.append({"league": lg, "market": k, "games": {int(y): int((yr == y).sum()) for y in sorted(set(yr))}, "old_seasons": {"new": both(0), "old": both(1)}, "2026-27": {"new": say(C[0]), "old": say(C[1])}, "corr": [A[2], B[2], C[2]],
                        "weights": {m: round(float(w), 2) for m, w in zip(MODELS, C[3]["w"])}})
            print(json.dumps(res[-1]), flush=True)
    Path(__file__).with_suffix(".json").write_text(json.dumps(res, indent=1) + "\n")
