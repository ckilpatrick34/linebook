"""Models that turn ratings into Kilbook's own line. The game's Vegas line is never a feature."""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import ratings


def features(g, kind, params):
    """params: {"fused": {...}, "market": {...}, "score": {...}}"""
    X = pd.DataFrame(index=g.index)
    for name, p in params.items():
        X[name], v = ratings.run(g, kind, p)
        if name == "fused":
            X["sd"] = np.sqrt(v)
    X["rest"] = g["rest"].values if kind == "margin" else 0.0
    X["neutral"], X["playoff"] = g["neutral"].values, g["playoff"].values
    X["dome"], X["week"] = g["dome"].values, np.minimum(g["week"].values, 18)
    # How each team has done against past closing lines (decayed), known before kickoff.
    y, l = (("result", "spread_line") if kind == "margin" else ("total", "total_line"))
    err = (g[y] - g[l]).values
    st, out, day = {}, np.zeros(len(g)), {}
    days = g.gameday.values
    H, A = g.home_team.values, g.away_team.values
    s = -1.0 if kind == "margin" else 1.0
    for d, ix in pd.Series(range(len(g))).groupby(days, sort=True):
        for i in ix:
            out[i] = st.get(H[i], 0.0) + s * st.get(A[i], 0.0)
        for i in ix:
            if err[i] == err[i]:
                st[H[i]] = .85 * st.get(H[i], 0.0) + .15 * err[i]
                st[A[i]] = .85 * st.get(A[i], 0.0) + s * .15 * err[i]
    X["vs_line"] = out
    return X


def make(name):
    if name == "ridge":
        return make_pipeline(StandardScaler(), Ridge(300.0))
    if name == "lgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(n_estimators=250, learning_rate=.02, num_leaves=6, min_child_samples=120,
                             subsample=.7, subsample_freq=1, colsample_bytree=.6, reg_lambda=20,
                             objective="huber", alpha=14, verbose=-1, n_jobs=1, random_state=0)
    raise ValueError(name)
