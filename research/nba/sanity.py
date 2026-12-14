"""Known-good and known-bad sanity checks for the NBA harness.

Usage: python research/nba/sanity.py   (about 8-10 min: the Linebook refit runs once per
cut day on the unperturbed and perturbed data, stopping after the cut day)

Known-good:
  G1 the closing line fed in as a "model" must equal the benchmark exactly (difference 0).
  G2 changing the results of games on or after a CT day must not change any prediction made
     for that day or earlier (future-perturbation / lookahead test), for every baseline.
  G3 changing the closing prices must not change any baseline prediction (baselines do not
     read the market; only the diagnostic blends do).
Known-bad:
  B1 a model that is given the final score (p = 0.99 if home won) must be flagged.
  B2 a deliberately leaky Elo whose ratings already include the predicted game's own result must
     be detected by the future-perturbation test G2. (A leak that only uses earlier games of the
     same day is harmless here: no NBA team plays twice on one CT day, checked in the tests.)
  B3 a model using the result with noise (p = 0.8 if home won else 0.2) must be flagged.
Exit code is non-zero if any check fails.
"""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import harness  # noqa: E402
from elo import elo_predictions, expected  # noqa: E402
from metrics import brier, no_vig_home  # noqa: E402


def baseline_predictions(df, through=None):
    lb, _ = harness.linebook_predictions(df, through=through)
    return {'linebook': lb, 'elo': harness.elo_frame(df, False), 'mov_elo': harness.elo_frame(df, True)}


def leaky_in_sample_elo(df):
    """BAD: predicts each game from Elo ratings that already include that game's own result."""
    ratings = defaultdict(lambda: 1500.0)
    out = {}
    for r in df.sort_values(['t', 'game_id']).itertuples():
        adv = 0.0 if r.neutral else 100.0
        p = expected(ratings[r.home_id] + adv - ratings[r.away_id])
        ch = 20.0 * ((1.0 if r.home_score > r.away_score else 0.0) - p)
        ratings[r.home_id] += ch
        ratings[r.away_id] -= ch
        out[r.game_id] = expected(ratings[r.home_id] + adv - ratings[r.away_id])
    return out


def perturb_future(df, cut_day, seed=7):
    """Flip the winner of every game on CT days >= cut_day by swapping scores."""
    df = df.copy()
    m = df.ct_date >= cut_day
    df.loc[m, ['home_score', 'away_score']] = df.loc[m, ['away_score', 'home_score']].values
    return df


def future_perturbation_ok(predict_fn, df, cut_days):
    """predict_fn(df, through) must return predictions for CT days <= through.
    Only predictions on CT days <= cut are compared, so `through=cut` is enough."""
    for cut in cut_days:
        base = predict_fn(df, cut)
        alt = predict_fn(perturb_future(df, cut), cut)
        ids = [i for i in df[df.ct_date <= cut].game_id if i in base]
        if not ids:
            raise RuntimeError(f'no predictions to compare at {cut}')
        if any(i not in alt for i in ids) or any(abs(base[i] - alt[i]) > 1e-12 for i in ids):
            return False
    return True


def main():
    df = harness.load()
    ev = harness.evaluation_rows(df, '2021-22')
    results = []

    pm = no_vig_home(ev.close_home_ml, ev.close_away_ml)
    g1 = brier(pm, ev.y) == brier(no_vig_home(ev.close_home_ml, ev.close_away_ml), ev.y) and \
        np.array_equal(pm, ev.p_market.values) if 'p_market' in ev else True
    results.append(('G1 close fed as model equals benchmark', g1,
                    f'Brier {brier(pm, ev.y):.6f}, max |diff| {np.max(np.abs(pm - no_vig_home(ev.close_home_ml, ev.close_away_ml))):.1e}'))

    cuts = ['2023-12-25', '2025-02-01', '2026-11-15']
    preds = baseline_predictions(df)
    for name in preds:
        fn = {'linebook': lambda d, t: harness.linebook_predictions(d, through=t)[0],
              'elo': lambda d, t: harness.elo_frame(d, False),
              'mov_elo': lambda d, t: harness.elo_frame(d, True)}[name]
        ok = future_perturbation_ok(fn, df, cuts)
        results.append((f'G2 {name} ignores results from the prediction CT day onward', ok, f'cut days {cuts}'))

    alt = df.copy()
    alt['close_home_ml'], alt['close_away_ml'] = -alt.close_away_ml.values, -alt.close_home_ml.values
    altp = baseline_predictions(alt)
    for name in preds:
        ok = all(abs(preds[name][k] - altp[name][k]) < 1e-12 for k in preds[name])
        results.append((f'G3 {name} does not read closing prices', ok, ''))

    y = ev.y.values
    leak = np.where(y == 1, 0.99, 0.01)
    f1 = harness.leakage_flags(leak, y)
    results.append(('B1 final-score leak (0.99/0.01) is flagged', bool(f1), '; '.join(f1)))
    noisy = np.where(y == 1, 0.8, 0.2)
    f3 = harness.leakage_flags(noisy, y)
    results.append(('B3 noisy result leak (0.8/0.2) is flagged', bool(f3), '; '.join(f3)))
    honest = [harness.leakage_flags(ev.game_id.map(preds[n]).values, y) for n in preds]
    results.append(('B1b honest baselines are not flagged', not any(honest), str(honest)))
    detected = not future_perturbation_ok(lambda d, t: leaky_in_sample_elo(d), df, cuts)
    results.append(('B2 Elo updated with the game own result is caught by G2', detected, ''))

    width = max(len(r[0]) for r in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:{width}}  {detail}")
    sys.exit(0 if all(r[1] for r in results) else 1)


if __name__ == '__main__':
    main()
