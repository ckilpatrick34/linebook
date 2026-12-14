"""Phase-2 models on top of a score-only base probability. All fits are walk-forward by CT day.

  inj_adjust      (a) logit(p) = logit(base) + k * inj_delta                      k fixed (chosen on validation)
  walk_forward_lr      logistic regression with an offset, refit each CT day on games from earlier CT days only
                       (b) offset = logit((a)), features = rest terms
                       (c) offset = 0, features = base logits + availability + rest terms
"""
import numpy as np
import pandas as pd

REST_FEATURES = ['b2b_h', 'b2b_a', 'rest_diff', 'home_b2b_away_rested']
FULL_FEATURES = ['lg_linebook', 'lg_mov_elo', 's_avail_diff', 'inj_delta', 'inj_lost'] + REST_FEATURES


def logit(p):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def sigmoid(x):
    return 1 / (1 + np.exp(-np.asarray(x, float)))


def inj_adjust(base_p, inj_delta, k):
    return sigmoid(logit(base_p) + k * np.asarray(inj_delta, float))


def fit_logit(X, y, offset=None, l2=1.0, beta0=None, iters=30):
    """L2 logistic regression with intercept (column 0 of X, unpenalised) via Newton steps."""
    n, k = X.shape
    off = np.zeros(n) if offset is None else np.asarray(offset, float)
    beta = np.zeros(k) if beta0 is None else beta0.copy()
    pen = np.full(k, l2)
    pen[0] = 1e-8
    for _ in range(iters):
        p = sigmoid(off + X @ beta)
        g = X.T @ (y - p) - pen * beta
        H = (X * (p * (1 - p))[:, None]).T @ X + np.diag(pen)
        step = np.linalg.solve(H, g)
        beta += step
        if np.max(np.abs(step)) < 1e-8:
            break
    return beta


def walk_forward_lr(frame, features, offset_col=None, l2=1.0, min_train=600, fallback_col=None):
    """frame: rows with ct_date, y, features (and offset_col / fallback_col as probabilities).
    Each CT day is predicted from a model fit on rows with ct_date strictly earlier. Days with fewer than
    min_train earlier rows use fallback_col (or NaN). Returns pd.Series of probabilities indexed like frame."""
    f = frame.sort_values('ct_date')
    X_all = np.column_stack([np.ones(len(f))] + [f[c].values.astype(float) for c in features])
    y_all = f.y.values.astype(float)
    off_all = logit(f[offset_col].values) if offset_col else np.zeros(len(f))
    days = f.ct_date.values
    out = np.full(len(f), np.nan)
    beta = None
    for d in np.unique(days):
        idx = np.where(days == d)[0]
        train = days < d
        if train.sum() < min_train:
            if fallback_col:
                out[idx] = f[fallback_col].values[idx]
            continue
        beta = fit_logit(X_all[train], y_all[train], off_all[train], l2=l2, beta0=beta)
        out[idx] = sigmoid(off_all[idx] + X_all[idx] @ beta)
    return pd.Series(out, index=f.index).reindex(frame.index), beta


def disagreement_slope(p, pm, y):
    """OLS slope and correlation of the close's residual (y - pm) on the disagreement (p - pm).
    Slope 0 means the disagreement carries no information beyond the close; slope 1 means the model's
    deviations are, on average, exactly right."""
    d = np.asarray(p, float) - np.asarray(pm, float)
    r = np.asarray(y, float) - np.asarray(pm, float)
    if len(d) < 3 or not np.isfinite(d).all() or np.std(d) == 0:
        return {'slope': None, 'corr': None, 'n': int(len(d))}
    slope = float(np.cov(d, r)[0, 1] / np.var(d, ddof=1))
    rng = np.random.default_rng(20261214)
    bs = []
    for _ in range(2000):
        i = rng.integers(0, len(d), len(d))
        v = np.var(d[i], ddof=1)
        if v > 0:
            bs.append(np.cov(d[i], r[i])[0, 1] / v)
    lo, hi = np.quantile(bs, [0.025, 0.975]) if bs else (np.nan, np.nan)
    return {'slope': slope, 'slope_lo': float(lo), 'slope_hi': float(hi),
            'corr': float(np.corrcoef(d, r)[0, 1]), 'n': int(len(d))}
