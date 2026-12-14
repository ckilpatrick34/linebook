"""Walk-forward player ratings from box scores.

Model (refit once per CT day on games from strictly earlier CT days):
  home margin_g = h * (not neutral) + a * BoxDiff_g + sum_i s_gi * d_i + noise
    s_gi    = +minutes/48 for home players, -minutes/48 for away players (each side sums to ~5)
    BoxDiff = sum_i s_gi * z_i, z_i = player's shrunk Game Score per 48 minus the league minute-weighted mean
    d_i     = ridge-penalised player residual (penalty lam); h and a are effectively unpenalised
  Rows are weighted by 0.5 ** (age_days / half_life) and limited to the last window_days.
Player rating b_i = a * z_i + d_i, in points of margin per 48 on-court minutes relative to average.
A player with no minutes in the window gets the replacement value a * (prior_gs48 - league mean).
"""
from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp


def game_score(r):
    """Hollinger Game Score from a compact box row."""
    return (r['pts'] + 0.4 * r['fgm'] - 0.7 * r['fga'] - 0.4 * (r['fta'] - r['ftm']) + 0.7 * r['oreb']
            + 0.3 * r['dreb'] + r['stl'] + 0.7 * r['ast'] + 0.7 * r['blk'] - 0.4 * r['pf'] - r['tov'])


@dataclass
class RatingParams:
    lam: float = 30.0
    half_life: float = 365.0
    window_days: int = 730
    prior_minutes: float = 250.0
    prior_gs48: float = 10.0   # replacement-ish Game Score per 48 for a player with little data
    min_games: int = 50        # fewer earlier games than this: no ratings yet


class Rater:
    """Holds every past game as sparse entries sorted by day; fit(day) uses only entries with day < fit day."""

    def __init__(self, params=None):
        self.p = params or RatingParams()
        self.pid = {}
        self.g_day, self.g_y, self.g_hca = [], [], []
        self.e_row, self.e_col, self.e_s, self.e_min, self.e_gs = [], [], [], [], []
        self._arr = None

    def _idx(self, player):
        if player not in self.pid:
            self.pid[player] = len(self.pid)
        return self.pid[player]

    def add_game(self, day, margin, neutral, home_players, away_players):
        """day: int ordinal (CT date). players: list of (player_id, minutes, game_score). Must be added in day order."""
        if self.g_day and day < self.g_day[-1]:
            raise ValueError('games must be added in day order')
        g = len(self.g_day)
        self.g_day.append(day)
        self.g_y.append(float(margin))
        self.g_hca.append(0.0 if neutral else 1.0)
        for sign, plist in ((1.0, home_players), (-1.0, away_players)):
            for pid, mins, gs in plist:
                if mins <= 0:
                    continue
                self.e_row.append(g)
                self.e_col.append(self._idx(pid))
                self.e_s.append(sign * mins / 48.0)
                self.e_min.append(float(mins))
                self.e_gs.append(float(gs))
        self._arr = None

    def _arrays(self):
        if self._arr is None:
            self._arr = tuple(np.asarray(x) for x in (self.g_day, self.g_y, self.g_hca, self.e_row, self.e_col,
                                                         self.e_s, self.e_min, self.e_gs))
        return self._arr

    def fit(self, day):
        """Ratings using games with g_day < day only. Returns (ratings dict player->b, info dict)."""
        p = self.p
        g_day, g_y, g_hca, e_row, e_col, e_s, e_min, e_gs = self._arrays()
        if len(g_day) == 0:
            return {}, {'a': 0.0, 'h': 0.0, 'replacement': 0.0, 'n_games': 0}
        g_lo = int(np.searchsorted(g_day, day - p.window_days, side='left'))
        g_hi = int(np.searchsorted(g_day, day, side='left'))  # strictly earlier days
        if g_hi - g_lo < p.min_games:
            return {}, {'a': 0.0, 'h': 0.0, 'replacement': 0.0, 'n_games': g_hi - g_lo}
        e_lo = int(np.searchsorted(e_row, g_lo, side='left'))
        e_hi = int(np.searchsorted(e_row, g_hi, side='left'))
        rows = e_row[e_lo:e_hi] - g_lo
        cols_global = e_col[e_lo:e_hi]
        uniq, cols = np.unique(cols_global, return_inverse=True)
        w = 0.5 ** ((day - g_day[g_lo:g_hi]) / p.half_life)
        we = w[rows]
        # shrunk game score per 48
        msum = np.bincount(cols, weights=we * e_min[e_lo:e_hi], minlength=len(uniq))
        gsum = np.bincount(cols, weights=we * e_gs[e_lo:e_hi], minlength=len(uniq))
        league = 48.0 * gsum.sum() / msum.sum()
        gs48 = 48.0 * (gsum + p.prior_gs48 / 48.0 * p.prior_minutes) / (msum + p.prior_minutes)
        z = gs48 - league
        n = g_hi - g_lo
        X = sp.csr_matrix((e_s[e_lo:e_hi], (rows, cols)), shape=(n, len(uniq)))
        box = X @ z
        hca = g_hca[g_lo:g_hi]
        y = g_y[g_lo:g_hi]
        # normal equations with [hca, box] dense columns + sparse players
        Xw = X.multiply(w[:, None]).tocsr()
        XtWX = (X.T @ Xw).toarray()
        D = np.column_stack([hca, box])
        DtWD = (D * w[:, None]).T @ D
        DtWX = np.asarray(Xw.T @ D).T
        k = len(uniq)
        A = np.zeros((k + 2, k + 2))
        A[:2, :2] = DtWD + 1e-6 * np.eye(2)
        A[:2, 2:] = DtWX
        A[2:, :2] = DtWX.T
        A[2:, 2:] = XtWX + p.lam * np.eye(k)
        rhs = np.concatenate([D.T @ (w * y), Xw.T @ y])
        sol = np.linalg.solve(A, rhs)
        h, a, d = sol[0], sol[1], sol[2:]
        b = a * z + d
        inv = {v: kk for kk, v in self.pid.items()}
        ratings = {inv[int(gi)]: float(bi) for gi, bi in zip(uniq, b)}
        return ratings, {'a': float(a), 'h': float(h), 'replacement': float(a * (p.prior_gs48 - league)),
                         'league_gs48': float(league), 'n_games': int(n), 'n_players': int(k)}
