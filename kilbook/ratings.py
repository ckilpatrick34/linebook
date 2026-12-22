"""Market-fused state-space ratings.

A Kalman filter tracks a hidden strength for every team *and every quarterback*.
After each game it learns from up to three noisy signals: the closing line (what
the market believed), the score, and EPA. It predicts before it learns, and games
on the same day never see each other, so nothing leaks backward.
"""
import numpy as np

MARGIN = dict(s_line=2.0, s_score=13.0, s_epa=13.0, q_week=0.4, q_season=9.0, rho=0.75,
              qb_var=9.0, qb_mean=-3.0, team_var=30.0)
TOTAL = dict(s_line=2.0, s_score=13.5, s_epa=0.0, q_week=0.2, q_season=4.0, rho=0.7,
             qb_var=3.0, qb_mean=-0.5, team_var=9.0)


class Filter:
    def __init__(self, kind, p):
        self.kind, self.p = kind, p
        self.ix, self.last = {}, {}
        self.x, self.P = np.zeros(0), np.zeros((0, 0))
        if kind == "margin":
            self._add("hfa", 2.5, 1.0)
        else:
            self._add("mean", p.get("mean", 42.0), 9.0)
            self._add("dome", 2.0, 1.0)

    def _add(self, k, m, v):
        n = len(self.x)
        self.ix[k] = n
        self.x = np.append(self.x, m)
        P = np.zeros((n + 1, n + 1))
        P[:n, :n] = self.P
        P[n, n] = v
        self.P = P

    def _row(self, g, season):
        p, s = self.p, (-1.0 if self.kind == "margin" else 1.0)
        h = {}
        for side, sign in (("home", 1.0), ("away", s)):
            t, q = ("t", g[f"{side}_team"]), ("q", g[f"{side}_qb"])
            if t not in self.ix:
                self._add(t, 0.0, p["team_var"])
            h[t] = sign
            if q[1] == q[1] and q[1] is not None:  # not NaN
                if q not in self.ix:
                    self._add(q, p["qb_mean"], p["qb_var"])
                h[q] = sign
                self.last[q] = season
        if self.kind == "margin":
            h["hfa"] = 0.0 if g["neutral"] else 1.0
        else:
            h["mean"] = 1.0
            h["dome"] = float(g["dome"])
        ks = np.array([self.ix[k] for k in h])
        return ks, np.array(list(h.values()))

    def new_season(self, season):
        p = self.p
        keep = [k for k in self.ix if not (k[0] == "q" and self.last.get(k, 0) < season - 2)]
        o = np.array([self.ix[k] for k in keep])
        self.ix = {k: i for i, k in enumerate(keep)}
        self.x, self.P = self.x[o], self.P[np.ix_(o, o)]
        d = np.array([p["rho"] if k[0] == "t" else 1.0 for k in keep])
        self.x *= d
        self.P *= np.outer(d, d)
        self.P += np.diag([p["q_season"] if k[0] == "t" else 0.05 for k in keep])

    def new_week(self):
        t = [i for k, i in self.ix.items() if k[0] == "t"]
        self.P[t, t] += self.p["q_week"]
        self.P[0, 0] += 0.002 if self.kind == "margin" else 0.05

    def predict(self, g, season):
        ks, h = self._row(g, season)
        return float(self.x[ks] @ h), float(h @ self.P[np.ix_(ks, ks)] @ h)

    def update(self, g, season, y, sd):
        if not sd or y != y:
            return
        ks, h = self._row(g, season)
        Ph = self.P[:, ks] @ h
        S = h @ Ph[ks] + sd * sd
        self.x += Ph * ((y - self.x[ks] @ h) / S)
        self.P -= np.outer(Ph, Ph) / S


COLS = ["gameday", "season", "week", "home_team", "away_team", "home_qb", "away_qb", "neutral", "dome",
        "result", "total", "spread_line", "total_line", "epa_margin", "epa_total"]


def run(games, kind, p, state=False):
    """Pre-game prediction and variance for every row of `games` (sorted by day)."""
    f = Filter(kind, p)
    y, line, epa = (("result", "spread_line", "epa_margin") if kind == "margin"
                    else ("total", "total_line", "epa_total"))
    rows = games[COLS].to_dict("records")
    out, var = np.full(len(rows), np.nan), np.full(len(rows), np.nan)
    i, season, week = 0, None, None
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]["gameday"] == rows[i]["gameday"]:
            j += 1
        g = rows[i]
        if g["season"] != season:
            if season is not None:
                f.new_season(g["season"])
            season = g["season"]
        if g["week"] != week:
            f.new_week()
            week = g["week"]
        for k in range(i, j):
            out[k], var[k] = f.predict(rows[k], season)
        for k in range(i, j):
            r = rows[k]
            if r[y] == r[y]:  # learn only from finished games
                f.update(r, season, r[line], p["s_line"])
                f.update(r, season, r[y], p["s_score"])
                if kind == "margin":
                    f.update(r, season, r[epa], p["s_epa"])
        i = j
    return (out, var, f) if state else (out, var)
