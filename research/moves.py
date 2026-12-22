"""Test 6 in docs/RESEARCH.md.  usage: moves.py nba|ncaab [freeze]   freeze writes the live model to kilbook/state"""
import json, subprocess, sys
lg = sys.argv[1]
frozen = {}
from pathlib import Path
import numpy as np, pandas as pd, lightgbm as lgb
from scipy.stats import norm
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "research"))


def frame(kind):
    """One market's games with our pregame number, via daily_sports in its own process (it is configured by argv)."""
    f = ROOT / f".cache/frame_{lg}_{kind}.pkl"
    if not f.exists():
        subprocess.run([sys.executable, "-c", f"import sys,json;sys.argv=['x','{lg}','{kind}'];sys.path.insert(0,'research');import daily_sports as D;"
                        f"c=json.load(open('research/daily_{lg}_{kind}.json'));D.G.assign(p=D.run(D.G,c['params'])).to_pickle('{f}')"], check=True, cwd=ROOT)
    return pd.read_pickle(f)


M, T = frame("margin"), frame("total")
g = M.merge(T[["id", "p", "open", "close", "up", "down", "y"]], on="id", suffixes=("", "_t")).sort_values(["day", "id"]).reset_index(drop=True)
last, n = {}, {}
rest = {s: [] for s in ("home", "away")}; played = {s: [] for s in rest}
for r in g.itertuples():
    for s in rest:
        t = (getattr(r, f"{s}_team"), r.season); rest[s].append(min(r.day - last.get(t, r.day - 7), 7)); played[s].append(n.get(t, 0))
    for s in rest:
        t = (getattr(r, f"{s}_team"), r.season); last[t] = r.day; n[t] = n.get(t, 0) + 1
q = lambda a: np.where(a > 0, 100 / (a + 100), -a / (100 - a))
SDS = {"nba": (13, 18), "ncaab": (11, 17)}[lg]
X = pd.DataFrame({"gm": g.p - g.open, "gtot": g.p_t - g.open_t, "sp": g.open, "abs": g.open.abs(), "tot": g.open_t, "pm": q(g.up) - q(g.down), "pt": q(g.up_t) - q(g.down_t),
                  "rh": rest["home"], "ra": rest["away"], "n": np.minimum(played["home"], played["away"]), "neutral": g.neutral, "doy": g.groupby("season").day.transform(lambda d: d - d.min())})
X["gm_sp"], X["gt_n"], X["gm_n"], X["fav"] = X.gm * X["abs"], X.gtot / (1 + X.n), X.gm / (1 + X.n), X.gm * np.sign(X.sp)
dec = lambda a: np.where(a > 0, a / 100, 100 / np.abs(a)) + 1
ridge = lambda: make_pipeline(StandardScaler(), RidgeCV(np.logspace(0, 5, 11)))
trees = lambda: lgb.LGBMRegressor(n_estimators=250, learning_rate=.03, num_leaves=8, min_child_samples=100, subsample=.7, subsample_freq=1, colsample_bytree=.7, verbose=-1, random_state=0)


def judge(d, gap, need, sd, tag):
    """Bet the side whose value, if the line lands where we say, is above `need`."""
    s = np.sign(gap); pr = np.where(s > 0, dec(d.up.values), dec(d.down.values)); hope = norm.cdf(np.abs(gap) / sd) * pr - 1; k = hope > need
    d, s, pr = d[k], s[k], pr[k]; v = norm.cdf(s * (d.close - d.open) / sd) * pr - 1; w = (d.y - d.open) * s; u = np.where(w == 0, 0, np.where(w > 0, pr - 1, -1))
    if len(d) < 20: return print(f"   {tag}: {len(d)} bets")
    print(f"   {tag}: {len(d)} bets, {int((w > 0).sum())}-{int((w < 0).sum())}, ROI {100 * u.mean():+.1f}% (se {100 * u.std() / len(d) ** .5:.1f}), value {100 * v.mean():+.2f}% low {100 * (v.mean() - 1.96 * v.std() / len(d) ** .5):+.2f}, moved our way {100 * (s * (d.close - d.open) > 0).mean():.0f}% / against {100 * (s * (d.close - d.open) < 0).mean():.0f}%")


for kind, cols, sd in (("margin", ("open", "close", "up", "down", "y", "p"), SDS[0]), ("total", ("open_t", "close_t", "up_t", "down_t", "y_t", "p_t"), SDS[1])):
    d = g[list(cols)].set_axis(["open", "close", "up", "down", "y", "p"], axis=1).assign(season=g.season); ok = d.notna().all(axis=1) & X.notna().all(axis=1); d, x = d[ok], X[ok]; mv = d.close - d.open
    print(lg, kind, d.season.value_counts().sort_index().to_dict())
    err = {}
    for name, make in (("ridge", ridge), ("trees", trees)):
        a, b = d.season < 2026, d.season == 2026; m = make().fit(x[a], mv[a]); err[name] = float(((m.predict(x[b]) - mv[b]) ** 2).mean()); print("  2025-26 move error", name, round(err[name], 3), "no-move", round(float((mv[b] ** 2).mean()), 3)); judge(d[b], m.predict(x[b]), .01, sd, name)
    best = min(err, key=err.get); a, b = d.season <= 2026, d.season == 2027
    for w in ("all", "DraftKings era"):
        aa = a if w == "all" else d.season == 2026; m = {"ridge": ridge, "trees": trees}[best]().fit(x[aa], mv[aa]); judge(d[b], m.predict(x[b]), .01, sd, f"2026-27 {best} trained on {w}")
    m = ridge().fit(x, mv); frozen[kind] = {"mean": m[0].mean_.tolist(), "scale": m[0].scale_.tolist(), "coef": m[1].coef_.tolist(), "intercept": float(m[1].intercept_), "sd": sd}
    flag = json.loads((ROOT / f"research/daily_{lg}_{kind}.json").read_text())["flag"]
    if flag: gap = (d.p - d.open)[b].values; judge(d[b][np.abs(gap) >= flag], gap[np.abs(gap) >= flag], -1, sd, "2026-27 present rule")

if "freeze" in sys.argv:
    now = g.season.max(); s = g[g.season == now]; teams = {}
    for r in s.itertuples():
        for t in (r.home_team, r.away_team): teams[t] = [int(r.day), teams.get(t, [0, 0])[1] + 1]
    epoch = pd.Timestamp("2022-01-01")
    out = {"inputs": list(X.columns), "models": frozen, "season": int(now), "start": int(s.day.min()), "teams": teams, "through": str((epoch + pd.Timedelta(days=int(s.day.max()))).date())}
    (ROOT / f"kilbook/state/{lg}_moves.json").write_text(json.dumps(out) + "\n"); print("frozen", lg, len(teams), out["through"])
    X.assign(id=g.id, season=g.season, day=g.day).to_pickle(ROOT / f".cache/moves_{lg}.pkl")
