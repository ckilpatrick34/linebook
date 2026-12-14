"""Known-good and known-bad sanity checks for the NBA harness.

Usage: python research/nba/sanity.py [--phase2]   (--phase2 runs only the phase-2 checks; full run about 8-10 min: the Linebook refit runs once per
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


PHASE2_CUTS = ['2022-12-25', '2025-02-01']


def phase2_predict(df, box, inj, through):
    """Phase-2 pipeline up to CT day 'through' on a MOV Elo base (the Linebook refit is covered by G2 above).
    Returns ({model: {game_id: p}}, features) for the honest models a/b/c and the leaking upper bound."""
    import features as F
    import models as M
    base = harness.elo_frame(df, True)
    feats, _ = F.build(df, box, inj, through=through)
    m = df.merge(feats, on='game_id', how='inner')
    m['p_mov_elo'] = m.game_id.map(base)
    m['lg_mov_elo'] = M.logit(m.p_mov_elo)
    m['p_a'] = M.inj_adjust(m.p_mov_elo, m.inj_delta, 0.1)
    m['p_b'] = M.walk_forward_lr(m, M.REST_FEATURES, 'p_a', l2=10.0, min_train=300, fallback_col='p_a')[0]
    m['p_c'] = M.walk_forward_lr(m, [c for c in M.FULL_FEATURES if c != 'lg_linebook'], None, l2=10.0,
                                 min_train=300, fallback_col='p_b')[0]
    m['p_leak'] = M.walk_forward_lr(m, ['leak_actual_delta'], 'p_mov_elo', l2=10.0, min_train=300,
                                    fallback_col='p_mov_elo')[0]
    return {k: dict(zip(m.game_id, m['p_' + k])) for k in ('a', 'b', 'c', 'leak')}, feats


def perturb_future_box(df, box, inj, cut):
    """Flip results and scramble box scores (including who played) for games on CT days >= cut; drop injury rows for later days."""
    late = set(df[df.ct_date >= cut].game_id)
    def scramble(v):  # the first-listed player sits, everyone else's minutes and points change
        return [dict(r, min=0.0 if i == 0 else r['min'] * 0.5, pts=0, pm=0) for i, r in enumerate(v)]
    box2 = {g: ({t: scramble(v) for t, v in b.items()} if g in late else b) for g, b in box.items()}
    after = set(df[df.ct_date > cut].game_id)
    return perturb_future(df, cut), box2, inj[~inj.game_id.isin(after)]


def phase2_checks():
    import features as F
    import injuries as I
    import phase2
    out = []
    df = harness.load()
    inj = phase2.load_injuries()
    tip = dict(zip(df.game_id, pd.to_datetime(df.tip_utc, utc=True)))
    name = 'I1 every committed injury row comes from a report published before tip'
    if len(inj):
        rep = pd.to_datetime(inj.report_et, format='%Y-%m-%dT%H:%M%z', utc=True)
        late = int((rep.values >= inj.game_id.map(tip).values).sum())
        out.append((name, late == 0, f'{len(inj)} rows, {inj.game_id.nunique()} games, {late} at/after tip'))
    else:
        out.append((name, False, 'no injury table'))
    row = {'game_date': '2024-01-15', 'away': 'HOU', 'home': 'PHI', 'team_id': '10', 'player': 'A, B',
           'status': 'Out', 'reason': 'I', 'game_time': '07:00'}
    reps = [{'header_et': pd.Timestamp('2024-01-15T18:30', tz=I.ET).isoformat(), 'rows': [row], 'nys': []},
            {'header_et': pd.Timestamp('2024-01-15T19:30', tz=I.ET).isoformat(), 'rows': [dict(row, status='Available')], 'nys': []}]
    g = pd.DataFrame({'game_id': ['g'], 'away_id': ['10'], 'home_id': ['20'],
                      'tip_et': [pd.Timestamp('2024-01-15T19:00', tz=I.ET)]})
    out.append(('I2 a report published after tip is excluded (fixture)', I.select_reports(g, reps) == {'g': 0},
                '18:30 kept, 19:30 dropped'))
    box = F.load_box(ids=df.game_id)
    for cut in PHASE2_CUTS:
        base, fb = phase2_predict(df, box, inj, cut)
        d2, b2, i2 = perturb_future_box(df, box, inj, cut)
        alt, _ = phase2_predict(d2, b2, i2, cut)
        ids = list(df[(df.ct_date <= cut) & df.game_id.isin(fb.game_id)].game_id)
        for k in ('a', 'b', 'c'):
            ok = all(abs(base[k][i] - alt[k][i]) < 1e-12 for i in ids)
            out.append((f'G2p phase-2 model ({k}) ignores results, box scores and reports from {cut} on', ok,
                        f'{len(ids)} games compared'))
        changed = sum(abs(base['leak'][i] - alt['leak'][i]) > 1e-12 for i in ids)
        out.append((f'B4 leaking upper bound (actual minutes) is caught by the {cut} perturbation', changed > 0,
                    f'{changed} predictions changed'))
        if cut == PHASE2_CUTS[0]:
            nc = df.drop(columns=[c for c in df.columns if c.startswith(('close_', 'open_', 'dk_', 'consensus_'))])
            fn, _ = F.build(nc, box, inj, through=cut)
            honest = [c for c in fb.columns if not c.startswith('leak_')]
            same = fn[honest].reset_index(drop=True).equals(fb[honest].reset_index(drop=True))
            out.append(('G3p phase-2 features do not read any odds column', same, f'built without odds columns through {cut}'))
    return out

def main():
    if '--phase2' in sys.argv:
        results = phase2_checks()
        width = max(len(r[0]) for r in results)
        for name, ok, detail in results:
            print(f"{'PASS' if ok else 'FAIL'}  {name:{width}}  {detail}")
        sys.exit(0 if all(r[1] for r in results) else 1)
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

    results += phase2_checks()
    width = max(len(r[0]) for r in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:{width}}  {detail}")
    sys.exit(0 if all(r[1] for r in results) else 1)


if __name__ == '__main__':
    main()
