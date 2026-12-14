"""Phase-2 feature screen: do simple schedule features explain closing-line errors?

Usage: python research/nba/diagnostics.py [--predictions CSV]

For each evaluation game, residual = home_win - closing no-vig home probability.
A feature known before tip-off that shifts the residual systematically is information the close
may not fully price. Features are computed only from schedule dates of earlier or same-day games
(schedule is known in advance). Reported with a bootstrap 95% CI of the mean residual.
This is a screen, not a model: a nonzero residual is necessary, not sufficient, for a feature to
improve Brier score out of sample.
"""
import argparse, sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from harness import load  # noqa: E402
from metrics import no_vig_home  # noqa: E402


def schedule_features(d):
    d = d.sort_values(['t', 'game_id']).copy()
    last = {}
    rows = []
    dates = pd.to_datetime(d.ct_date)
    for (idx, r), dt in zip(d.iterrows(), dates):
        feat = {}
        for side, team in (('home', r.home_id), ('away', r.away_id)):
            prev = last.get(team)
            feat[side + '_rest'] = None if prev is None or prev[1] != r.season else (dt - prev[0]).days - 1
        rows.append(feat)
        last[r.home_id] = (dt, r.season)
        last[r.away_id] = (dt, r.season)
    f = pd.DataFrame(rows, index=d.index)
    return pd.concat([d, f], axis=1)


def mean_ci(x, n_boot=4000, seed=1):
    x = np.asarray(x, float)
    if len(x) == 0:
        return float('nan'), float('nan'), float('nan')
    rng = np.random.default_rng(seed)
    b = x[rng.integers(0, len(x), size=(n_boot, len(x)))].mean(axis=1)
    return float(x.mean()), float(np.quantile(b, .025)), float(np.quantile(b, .975))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--predictions')
    ap.add_argument('--eval-from', default='2021-22')
    a = ap.parse_args()
    d = schedule_features(load())
    d = d[(d.season >= a.eval_from) & d.close_home_ml.notna()].copy()
    d['pm'] = no_vig_home(d.close_home_ml, d.close_away_ml)
    d['resid'] = d.y - d.pm
    if a.predictions:
        p = pd.read_csv(a.predictions, dtype={'game_id': str})
        d = d.merge(p[['game_id', 'p_linebook', 'p_mov_elo']], on='game_id', how='left')
    b2b_h, b2b_a = d.home_rest == 0, d.away_rest == 0
    groups = {
        'home on back-to-back, away rested (rest>=1)': b2b_h & (d.away_rest >= 1),
        'away on back-to-back, home rested (rest>=1)': b2b_a & (d.home_rest >= 1),
        'both on back-to-back': b2b_h & b2b_a,
        'home rest >= 3 days, away rest <= 1': (d.home_rest >= 3) & (d.away_rest <= 1),
        'away rest >= 3 days, home rest <= 1': (d.away_rest >= 3) & (d.home_rest <= 1),
        'neutral site': d.neutral == 1,
        'playoffs/play-in': d.season_type != 'regular',
    }
    print(f'Evaluation games {len(d)}. residual = home win - closing no-vig home prob. Positive = home won more than close implied.')
    m, lo, hi = mean_ci(d.resid)
    print(f'  {"all games":45} n {len(d):5d}  mean resid {m:+.4f} [{lo:+.4f},{hi:+.4f}]  home win {d.y.mean():.3f}  close p {d.pm.mean():.3f}')
    for name, mask in groups.items():
        s = d[mask.fillna(False)]
        m, lo, hi = mean_ci(s.resid)
        print(f'  {name:45} n {len(s):5d}  mean resid {m:+.4f} [{lo:+.4f},{hi:+.4f}]  home win {s.y.mean():.3f}  close p {s.pm.mean():.3f}')
    # Favourite-longshot: residual by closing probability bucket
    print('Close calibration by no-vig home probability:')
    for lo_, hi_ in ((0, .2), (.2, .35), (.35, .5), (.5, .65), (.65, .8), (.8, 1.01)):
        s = d[(d.pm >= lo_) & (d.pm < hi_)]
        m, lo, hi = mean_ci(s.resid)
        print(f'  [{lo_:.2f},{hi_:.2f}) n {len(s):5d}  mean resid {m:+.4f} [{lo:+.4f},{hi:+.4f}]')
    if a.predictions:
        for col in ('p_linebook', 'p_mov_elo'):
            e = d[col] - d.pm
            # Does the model's disagreement with the close predict the close's error?
            c = np.corrcoef(e, d.resid)[0, 1]
            beta = np.polyfit(e, d.resid, 1)[0]
            print(f'{col}: corr(model - close, outcome - close) = {c:+.4f}; slope {beta:+.4f} '
                  f'(a slope near 0 means the model disagreement is noise; near 1 means it is informative)')


if __name__ == '__main__':
    main()
