"""Scoring rules, vig removal, calibration, paired bootstrap intervals and a paper betting check."""
import numpy as np

EPS = 1e-12


def implied(american):
    a = np.asarray(american, dtype=float)
    with np.errstate(divide='ignore', invalid='ignore'):
        q = np.where(a > 0, 100 / (a + 100), -a / (-a + 100))
    return np.where(np.abs(a) >= 100, q, np.nan)


def no_vig_home(home_ml, away_ml):
    """Proportional (multiplicative) vig removal: p_h = q_h / (q_h + q_a)."""
    qh, qa = implied(home_ml), implied(away_ml)
    return qh / (qh + qa)


def decimal(american):
    a = np.asarray(american, dtype=float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / -a)


def brier(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def log_loss(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    p = np.clip(p, EPS, 1 - EPS)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def calibration(p, y, bins=10):
    p, y = np.asarray(p, float), np.asarray(y, float)
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1], right=False), 0, bins - 1)
    rows = []
    for b in range(bins):
        m = idx == b
        if not m.any():
            continue
        close = ']' if b == bins - 1 else ')'
        rows.append({'bin': f'[{edges[b]:.1f},{edges[b + 1]:.1f}{close}', 'n': int(m.sum()),
                     'mean_pred': round(float(p[m].mean()), 4), 'home_win_rate': round(float(y[m].mean()), 4)})
    return rows


def paired_bootstrap(loss_model, loss_market, groups=None, n_boot=4000, seed=20261214, alpha=0.05):
    """Mean paired difference (model - market) with a percentile bootstrap CI.
    groups=None: resample games. groups given (e.g. CT dates): cluster bootstrap, resampling
    whole groups, which allows for correlation among games on the same day."""
    d = np.asarray(loss_model, float) - np.asarray(loss_market, float)
    rng = np.random.default_rng(seed)
    if groups is None:
        idx = rng.integers(0, len(d), size=(n_boot, len(d)))
        boots = d[idx].mean(axis=1)
    else:
        groups = np.asarray(groups)
        keys, inv = np.unique(groups, return_inverse=True)
        sums = np.bincount(inv, weights=d)
        cnts = np.bincount(inv)
        pick = rng.integers(0, len(keys), size=(n_boot, len(keys)))
        boots = sums[pick].sum(axis=1) / cnts[pick].sum(axis=1)
    lo, hi = np.quantile(boots, [alpha / 2, 1 - alpha / 2])
    return {'diff': float(d.mean()), 'lo': float(lo), 'hi': float(hi), 'n': int(len(d))}


def paper_bets(p, y, home_ml, away_ml, min_edge=0.0):
    """SECONDARY, paper only. Flat 1-unit bets at the closing prices WITH vig.
    Bet the side whose model probability times its decimal closing price exceeds 1 + min_edge;
    if both qualify, take the larger expected value. Returns per-bet profit array."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    dh, da = decimal(home_ml), decimal(away_ml)
    ev_h, ev_a = p * dh - 1, (1 - p) * da - 1
    bet_h = (ev_h > min_edge) & (ev_h >= ev_a)
    bet_a = (ev_a > min_edge) & (ev_a > ev_h)
    profit = np.where(bet_h, np.where(y == 1, dh - 1, -1), np.where(bet_a, np.where(y == 0, da - 1, -1), np.nan))
    return profit[~np.isnan(profit)]
