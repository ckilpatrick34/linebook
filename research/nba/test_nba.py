"""Tests for the NBA walk-forward harness. Run: python -m pytest research/nba -q  (or python -m unittest)."""
import math, shutil, subprocess, sys, unittest
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import build_dataset as bd  # noqa: E402
import harness  # noqa: E402
import sanity  # noqa: E402
from elo import elo_predictions, expected  # noqa: E402
from linebook_model import anchor_ms, day, fit_linebook, history_for_day, train  # noqa: E402
from metrics import brier, calibration, implied, log_loss, no_vig_home, paired_bootstrap, paper_bets  # noqa: E402


def synth(n_days=60, seed=1, start='2022-11-01'):
    """Small synthetic league: 6 teams, 3 games per day, random scores."""
    rng = np.random.default_rng(seed)
    teams = [str(i) for i in range(1, 7)]
    rows, gid = [], 0
    for k, d in enumerate(pd.date_range(start, periods=n_days)):
        order = rng.permutation(teams)
        for j in range(3):
            a, h = order[2 * j], order[2 * j + 1]
            hs, as_ = int(rng.integers(90, 130)), int(rng.integers(90, 130))
            if hs == as_:
                hs += 1
            gid += 1
            tip = pd.Timestamp(d) + pd.Timedelta(hours=24 + j)
            rows.append({'game_id': str(gid), 'season': '2022-23', 'season_type': 'regular', 'ct_date': d.strftime('%Y-%m-%d'),
                         't': int(tip.timestamp() * 1000), 'home_id': h, 'away_id': a, 'home_score': hs,
                         'away_score': as_, 'neutral': 0, 'close_home_ml': -120, 'close_away_ml': 100})
    return pd.DataFrame(rows)


class MetricsTest(unittest.TestCase):
    def test_implied_and_no_vig(self):
        self.assertAlmostEqual(float(implied(-200)), 2 / 3)
        self.assertAlmostEqual(float(implied(150)), 0.4)
        self.assertTrue(math.isnan(float(implied(0))))
        # -110/-110 is a coin flip after proportional vig removal
        self.assertAlmostEqual(float(no_vig_home(-110, -110)), 0.5)
        p = float(no_vig_home(-200, 170))
        self.assertAlmostEqual(p, (2 / 3) / (2 / 3 + 100 / 270))

    def test_scores(self):
        self.assertAlmostEqual(brier([0.5, 0.5], [1, 0]), 0.25)
        self.assertAlmostEqual(log_loss([0.5, 0.5], [1, 0]), math.log(2))
        self.assertAlmostEqual(brier([1.0], [1]), 0.0)

    def test_calibration_bins(self):
        rows = calibration([0.05, 0.95, 1.0], [0, 1, 1], bins=10)
        self.assertEqual([r['n'] for r in rows], [1, 2])
        self.assertEqual(rows[-1]['bin'], '[0.9,1.0]')

    def test_bootstrap_paired(self):
        rng = np.random.default_rng(0)
        a = rng.random(500)
        r = paired_bootstrap(a, a, n_boot=200)
        self.assertEqual((r['diff'], r['lo'], r['hi']), (0.0, 0.0, 0.0))
        b = a - 0.1
        r = paired_bootstrap(a, b, n_boot=500)
        self.assertAlmostEqual(r['diff'], 0.1)
        self.assertLessEqual(r['lo'], 0.1)
        self.assertGreaterEqual(r['hi'], 0.1)
        c = paired_bootstrap(a, b, groups=np.arange(500) // 5, n_boot=500)
        self.assertAlmostEqual(c['diff'], 0.1)

    def test_paper_bets_use_vigged_prices(self):
        # Model says 50/50 but prices are -110/-110: no positive-EV bet exists.
        self.assertEqual(len(paper_bets([0.5], [1], [-110], [-110])), 0)
        # Model 60% on home at +100 pays +1 if home wins.
        pr = paper_bets([0.6], [1], [100], [-120])
        self.assertEqual(list(pr), [1.0])
        pr = paper_bets([0.6], [0], [100], [-120])
        self.assertEqual(list(pr), [-1.0])


class DatasetTest(unittest.TestCase):
    def test_ml_parsing(self):
        self.assertEqual(bd.ml('+150'), 150)
        self.assertEqual(bd.ml(-230), -230)
        self.assertEqual(bd.ml('EVEN'), 100)
        for bad in (None, '', 'OFF', 0, 50):
            self.assertIsNone(bd.ml(bad))

    def test_close_priority_and_quality_rule(self):
        def item(close=None, current=None):
            q = {}
            if close:
                q['close'] = {'home_ml': close[0], 'away_ml': close[1], 'home_spread': -3.5}
            if current:
                q['current'] = {'home_ml': current[0], 'away_ml': current[1], 'home_spread': -3.5}
            return q
        prov = {'DraftKings': (item(close=(-150, 130)), {}), 'ESPN BET': (item(close=(-160, 140)), {})}
        self.assertEqual(bd.pick_close(prov)[:2], ('DraftKings', 'close'))
        prov = {'DraftKings': (item(current=(-150, 130)), {}), 'ESPN BET': (item(close=(-160, 140)), {})}
        self.assertEqual(bd.pick_close(prov)[:2], ('ESPN BET', 'close'))
        # Corrupt DraftKings pair summing to < 1 (2022 Finals case) falls through to consensus.
        prov = {'DraftKings': (item(current=(-140, 145)), {}), 'consensus': (item(current=(-164, 139)), {})}
        self.assertEqual(bd.pick_close(prov)[:2], ('consensus', 'current'))
        self.assertEqual(bd.pick_close({}), (None, None, None))

    def test_live_providers_excluded_and_spread_repair(self):
        odds = {'items': [
            {'provider': {'name': 'ESPN Bet - Live Odds'}, 'home': {'current': {'ml': '-5000'}}, 'away': {}},
            {'provider': {'name': 'ESPN BET'}, 'home': {'close': {'ml': '+120', 'spread': '-105'},
                                                      'current': {'ml': '+120', 'spread': '+2.5'}},
             'away': {'close': {'ml': '-145'}, 'current': {'ml': '-145'}}}]}
        prov = bd.providers(odds)
        self.assertEqual(list(prov), ['ESPN BET'])
        self.assertEqual(bd.pick_spread(prov, 'ESPN BET', 'close'), 2.5)

    def test_committed_dataset_invariants(self):
        d = pd.read_csv(bd.Path(__file__).parent / 'data' / 'nba_games.csv', dtype={'game_id': str})
        self.assertFalse(d.game_id.duplicated().any())
        self.assertTrue((d.home_score != d.away_score).all())
        self.assertTrue((d.close_home_ml.abs() >= 100).all() and (d.close_away_ml.abs() >= 100).all())
        ov = implied(d.close_home_ml) + implied(d.close_away_ml) - 1
        self.assertGreaterEqual(float(np.min(ov)), bd.MIN_OVERROUND)
        self.assertTrue((d.close_home_spread.dropna().abs() <= 40).all())
        tip = pd.to_datetime(d.tip_utc, utc=True)
        self.assertTrue((tip.dt.tz_convert('America/Chicago').dt.strftime('%Y-%m-%d') == d.ct_date).all())
        self.assertTrue((tip.dt.tz_convert('America/New_York').dt.strftime('%Y-%m-%d') == d.et_date).all())
        self.assertGreaterEqual(d.season.nunique(), 5)
        # No team plays twice on the same CT day (doubleheader guard for day-batched updates).
        long = pd.concat([d[['ct_date', 'home_id']].rename(columns={'home_id': 't'}),
                          d[['ct_date', 'away_id']].rename(columns={'away_id': 't'})])
        self.assertFalse(long.duplicated().any())


class LinebookPortTest(unittest.TestCase):
    def test_day_is_chicago_calendar(self):
        # 03:30Z on March 2 is still March 1 in Chicago (UTC-6).
        t = int(pd.Timestamp('2025-03-02T03:30Z').timestamp() * 1000)
        self.assertEqual(day(t), '20250301')
        # 05:30Z is 23:30 previous day in CST... 05:30Z = 23:30 CST previous day.
        self.assertEqual(day(int(pd.Timestamp('2025-03-02T05:30Z').timestamp() * 1000)), '20250301')
        self.assertEqual(day(int(pd.Timestamp('2025-03-02T06:30Z').timestamp() * 1000)), '20250302')
        self.assertEqual(anchor_ms('2025-03-01'), int(pd.Timestamp('2025-03-01T18:00Z').timestamp() * 1000))

    def test_history_excludes_same_day_and_old_games(self):
        df = synth(n_days=400, start='2021-10-01')
        games = [{'id': r.game_id, 't': r.t, 'ct_date': r.ct_date} for r in df.itertuples()]
        target = sorted(df.ct_date.unique())[380]
        h = history_for_day(games, target)
        self.assertTrue(all(g['ct_date'] < target for g in h))
        self.assertTrue(all(g['ct_date'] >= day(anchor_ms(target) - 365 * 86400000)[:4] + '-' +
                            day(anchor_ms(target) - 365 * 86400000)[4:6] + '-' + day(anchor_ms(target) - 365 * 86400000)[6:]
                            for g in h))

    def test_train_home_advantage_direction(self):
        df = synth(n_days=80)
        games = [{'id': r.game_id, 't': r.t, 'h': r.home_id, 'a': r.away_id, 'x': r.away_score, 'y': r.home_score,
                  'neutral': False} for r in df.itertuples()]
        m = train(games, games[-1]['t'] + 86400000)
        p_home = m({'h': '1', 'a': '1x', 'neutral': False})['p']
        p_neutral = m({'h': '1', 'a': '1x', 'neutral': True})['p']
        self.assertGreaterEqual(p_home, p_neutral)
        self.assertTrue(0 < p_home < 1)

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_parity_with_javascript(self):
        out = subprocess.check_output([sys.executable, str(HERE / 'parity_check.py'), '--days', '6'], cwd=HERE.parents[1])
        import json
        r = json.loads(out.decode().strip().splitlines()[-1])
        self.assertGreater(r['predictions'], 10)
        self.assertLess(r['max_abs_diff'], 1e-9)
        self.assertEqual(r['ridge_or_curve_mismatches'], 0)


class EloTest(unittest.TestCase):
    def _games(self, df):
        return [{'id': r.game_id, 'ct_date': r.ct_date, 'season': r.season, 'h': r.home_id, 'a': r.away_id,
                 'home_score': r.home_score, 'away_score': r.away_score, 'neutral': bool(r.neutral)}
                for r in df.itertuples()]

    def test_first_game_is_home_advantage_only(self):
        df = synth(n_days=1)
        p = elo_predictions(self._games(df))
        self.assertAlmostEqual(p[df.game_id.iloc[0]], expected(100.0))

    def test_same_day_results_do_not_change_same_day_predictions(self):
        df = synth(n_days=30)
        base = elo_predictions(self._games(df), mov=True)
        cut = sorted(df.ct_date.unique())[20]
        alt = sanity.perturb_future(df, cut)
        other = elo_predictions(self._games(alt), mov=True)
        ids = df[df.ct_date <= cut].game_id
        self.assertTrue(all(abs(base[i] - other[i]) < 1e-12 for i in ids))
        later = df[df.ct_date > cut].game_id
        self.assertTrue(any(abs(base[i] - other[i]) > 1e-9 for i in later))

    def test_leaky_in_sample_elo_is_detected(self):
        df = synth(n_days=30)
        self.assertFalse(sanity.future_perturbation_ok(lambda d, t: sanity.leaky_in_sample_elo(d), df, [sorted(df.ct_date.unique())[20]]))


class HarnessTest(unittest.TestCase):
    def test_leak_flags(self):
        y = np.array([1, 0, 1, 1, 0, 0, 1, 0] * 20)
        self.assertTrue(harness.leakage_flags(np.where(y == 1, 0.99, 0.01), y))
        self.assertTrue(harness.leakage_flags(np.where(y == 1, 0.8, 0.2), y))
        self.assertFalse(harness.leakage_flags(np.full(len(y), 0.55), y))

    def test_market_as_model_equals_benchmark(self):
        d = harness.load()
        ev = harness.evaluation_rows(d, '2021-22')
        pm = no_vig_home(ev.close_home_ml, ev.close_away_ml)
        r = paired_bootstrap((pm - ev.y.values) ** 2, (no_vig_home(ev.close_home_ml, ev.close_away_ml) - ev.y.values) ** 2,
                             n_boot=100)
        self.assertEqual(r['diff'], 0.0)
        self.assertGreater(len(ev), 6000)

    def test_linebook_history_never_contains_target_day(self):
        d = harness.load()
        games = [{'id': r.game_id, 't': int(r.t), 'ct_date': r.ct_date} for r in d.itertuples()]
        for target in ('2023-01-15', '2024-06-10', '2026-12-10'):
            h = history_for_day(games, target)
            self.assertTrue(h)
            self.assertLess(max(g['ct_date'] for g in h), target)


if __name__ == '__main__':
    unittest.main()
