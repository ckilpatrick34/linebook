"""Tests for NBA phase 2: injury report parsing and selection, ratings, features and models."""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent))
import features as F  # noqa: E402
import injuries as I  # noqa: E402
import models as M  # noqa: E402
from ratings import Rater, RatingParams, game_score  # noqa: E402

ET = I.ET

LAYOUT = """                                         Injury Report: 01/15/24 05:30 PM

Game Date    Game Time    Matchup   Team                         Player Name             Current Status   Reason

                                                                                                          Injury/Illness - Left Lower Leg; Injury
01/15/2024   01:00 (ET)   HOU@PHI   Houston Rockets              Eason, Tari             Out
                                                                                                          Management
                                                                 Hinton, Nate            Out              G League - Two-Way
                                    Philadelphia 76ers           Embiid, Joel            Questionable     Injury/Illness - Left Knee; Inflammation
                                                                 Lofton Jr., Kenneth     Doubtful         Rest
                                                        Page 1 of 2
\x0c                            Injury Report: 01/15/24 05:30 PM
             07:30 (ET)   GSW@MEM   Golden State Warriors        Curry, Stephen          Available        -
                                    Memphis Grizzlies            NOT YET SUBMITTED
"""


def ts(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=ET)


# ------------------------------------------------------------------ injuries
def test_parse_header_and_rows():
    assert I.parse_header(LAYOUT) == ts('2024-01-15T17:30')
    rows, nys, bad = I.parse_report_text(LAYOUT)
    assert bad == []
    assert [(r['player'], r['status'], r['team_id'], r['reason']) for r in rows] == [
        ('Eason, Tari', 'Out', '10', '-'), ('Hinton, Nate', 'Out', '10', 'G'),
        ('Embiid, Joel', 'Questionable', '20', 'I'), ('Lofton Jr., Kenneth', 'Doubtful', '20', 'O'),
        ('Curry, Stephen', 'Available', '9', '-')]
    # date and matchup carry over a page break; the time updates
    assert rows[-1]['game_date'] == '2024-01-15' and (rows[-1]['away'], rows[-1]['home']) == ('GSW', 'MEM')
    assert rows[-1]['game_time'] == '07:30'
    assert nys == [{'game_date': '2024-01-15', 'away': 'GSW', 'home': 'MEM', 'team_id': '29'}]


def test_candidate_slots_hourly_and_quarter_hour():
    old = [I.slot_name(t) for t in I.candidate_slots(ts('2024-01-15T19:30'), n=2)]
    assert old == ['2024-01-15_06PM', '2024-01-15_05PM']  # 07PM file is as of 07:30, not before tip
    assert I.slot_header_time(ts('2024-01-15T18:00')) == ts('2024-01-15T18:30')
    new = [I.slot_name(t) for t in I.candidate_slots(ts('2026-12-12T19:00'), n=2)]
    assert new == ['2026-12-12_06_45PM', '2026-12-12_06_30PM']
    assert I.slot_name(ts('2025-12-21T17:00')) == '2025-12-21_05PM'
    assert I.slot_name(ts('2025-12-22T17:00')) == '2025-12-22_05_00PM'
    for t in I.candidate_slots(ts('2024-03-01T12:00'), n=10):  # never crosses into the previous day
        assert t.date() == dt.date(2024, 3, 1)


def _rep(header, rows):
    return {'file': 'x', 'header_et': header.isoformat(), 'rows': rows, 'nys': [], 'bad': []}


def test_select_reports_excludes_report_at_or_after_tip():
    row = {'game_date': '2024-01-15', 'away': 'HOU', 'home': 'PHI', 'team_id': '10', 'player': 'A, B',
           'status': 'Out', 'reason': 'I', 'game_time': '07:00'}
    reports = [_rep(ts('2024-01-15T17:30'), [row]), _rep(ts('2024-01-15T18:30'), [row]),
               _rep(ts('2024-01-15T19:00'), [row]), _rep(ts('2024-01-15T19:30'), [row])]
    games = pd.DataFrame({'game_id': ['g1'], 'away_id': ['10'], 'home_id': ['20'],
                          'tip_et': [pd.Timestamp('2024-01-15T19:00', tz=ET)]})
    sel = I.select_reports(games, reports)
    assert sel == {'g1': 1}  # 18:30 chosen; 19:00 (= tip) and 19:30 (after tip) excluded
    games2 = games.assign(tip_et=[pd.Timestamp('2024-01-15T17:00', tz=ET)])
    assert I.select_reports(games2, reports) == {}  # every report is after this tip


def test_committed_injury_table_is_pregame():
    p = Path(__file__).parent / 'data' / 'nba_injuries.csv.gz'
    if not p.exists():
        pytest.skip('injury table not built')
    inj = pd.read_csv(p, dtype={'game_id': str}, keep_default_na=False)
    games = pd.read_csv(Path(__file__).parent / 'data' / 'nba_games.csv', dtype={'game_id': str})
    tip = dict(zip(games.game_id, pd.to_datetime(games.tip_utc, utc=True)))
    rep = pd.to_datetime(inj.report_et, format='%Y-%m-%dT%H:%M%z', utc=True)
    assert (rep.values < inj.game_id.map(tip).values).all()
    assert set(inj.status) <= set(I.STATUSES) | {'NOT_YET_SUBMITTED'}


# ------------------------------------------------------------------ ratings
def test_game_score():
    r = dict(pts=20, fgm=8, fga=15, ftm=4, fta=5, oreb=1, dreb=5, stl=1, ast=4, blk=1, pf=2, tov=3)
    assert game_score(r) == pytest.approx(20 + 3.2 - 10.5 - 0.4 + 0.7 + 1.5 + 1 + 2.8 + 0.7 - 0.8 - 3)


def _toy_rater(n_days=120, seed=1):
    """Team A has star 's' worth +10 per 48 when he plays; he plays only on even days."""
    rng = np.random.default_rng(seed)
    R = Rater(RatingParams(lam=5.0, prior_minutes=50.0))
    for d in range(n_days):
        star = d % 2 == 0
        home = [('s', 36.0 if star else 0.0, 15.0)] + [(f'a{i}', 34.0 if star else 40.0, 10.0) for i in range(6)]
        away = [(f'b{i}', 40.0, 10.0) for i in range(6)]
        margin = (10 * 36 / 48 if star else 0) + rng.normal(0, 3)
        R.add_game(1000 + d, margin, False, home, away)
    return R


def test_rater_uses_only_earlier_days_and_finds_star():
    R = _toy_rater()
    r1, info = R.fit(1100)
    assert info['n_games'] == 100
    others = np.mean([r1[f'a{i}'] for i in range(6)])
    assert r1['s'] - others > 4
    R.add_game(1120, 500.0, False, [('s', 48.0, 0.0)], [('b0', 48.0, 0.0)])
    r2, _ = R.fit(1120)  # a game on the fit day itself must not be used
    r3, _ = _toy_rater().fit(1120)
    assert r2 == r3
    with pytest.raises(ValueError):
        R.add_game(1000, 1.0, False, [], [])


# ------------------------------------------------------------------ features
def test_name_helpers_and_small_functions():
    assert F.report_name('Lofton Jr., Kenneth') == F.norm_name('Kenneth Lofton Jr.') == 'kenneth lofton'
    assert F.report_name("O'Neale, Royce") == 'royce oneale'
    assert F.report_name('Jokić, Nikola') == 'nikola jokic'
    assert F.expected_minutes([10, 30]) == pytest.approx((30 + 0.8 * 10) / 1.8)
    assert F.team_strength([(30, 2.0, 1.0), (10, None, 1.0)], -2.0) == pytest.approx(5 * (60 - 20) / 40)
    assert F.team_strength([(30, 2.0, 0.0)], -2.0) == -10.0
    assert F.rest_days(None, 10) == F.REST_CAP and F.rest_days(9, 10) == 1
    pp = F.PlayProb()
    assert pp.p('Questionable') == pytest.approx(F.STATUS_PRIOR['Questionable'])
    for _ in range(80):
        pp.update('Questionable', True)
    assert pp.p('Questionable') > 0.9


def _toy_world(n_days=40):
    """Two teams; team 1's star 's' (big minutes, big +/-) is listed Out for the last game."""
    rows, box, inj = [], {}, []
    for d in range(n_days):
        gid = f'g{d}'
        day = (dt.date(2021, 10, 1) + dt.timedelta(days=2 * d)).isoformat()
        rows.append({'game_id': gid, 'season': '2021-22', 'ct_date': day, 'tip_utc': day + 'T23:00Z',
                     'home_id': '1', 'away_id': '2', 'home_score': 110 + (8 if d < n_days - 1 else 0),
                     'away_score': 110, 'neutral': 0})
        def pl(pid, name, m, pts):
            return dict(id=pid, name=name, min=m, pts=pts, fgm=pts // 2, fga=pts // 2 + 3, ftm=0, fta=0, oreb=0,
                        dreb=3, ast=2, stl=0, blk=0, tov=1, pf=2, starter=True, dnp=False, reason=None, pm=0)
        home = [pl('s', 'Star Player', 36, 30)] + [pl(f'h{i}', f'Home {i}', 34, 10) for i in range(6)]
        away = [pl(f'a{i}', f'Away {i}', 40, 10) for i in range(6)]
        if d == n_days - 1:
            home[0] = dict(home[0], min=0.0)
        box[gid] = {'1': home, '2': away}
    inj.append({'game_id': f'g{n_days - 1}', 'report_et': 'x', 'team_id': '1', 'player': 'Player, Star',
                'status': 'Out', 'reason': 'I'})
    df = pd.DataFrame(rows)
    df['y'] = (df.home_score > df.away_score).astype(int)
    df['t'] = [int(pd.Timestamp(x).timestamp() * 1000) for x in df.tip_utc]
    return df, box, pd.DataFrame(inj)


def test_feature_builder_out_player_and_leak_column():
    df, box, inj = _toy_world()
    feats, diag = F.build(df, box, inj, RatingParams(lam=5.0, prior_minutes=50.0, min_games=10))
    last = feats[feats.game_id == 'g39'].iloc[0]
    assert diag['matched'] == 1 and last.has_report == 1
    assert last.s_avail_h < last.s_full_h          # losing the star lowers availability-adjusted strength
    assert last.inj_lost > 0 and last.inj_delta < 0
    prev = feats[feats.game_id == 'g38'].iloc[0]
    assert prev.s_avail_h == pytest.approx(prev.s_full_h)
    assert last.rest_h == 2 and last.b2b_h == 0
    # the leak column uses the game's own minutes (star played 0): it differs from honest features
    assert last.leak_s_actual_h < last.s_full_h


def test_feature_builder_ignores_future_games():
    df, box, inj = _toy_world()
    f1, _ = F.build(df, box, inj, RatingParams(lam=5.0, prior_minutes=50.0, min_games=10))
    df2 = df.copy()
    late = df2.ct_date >= df2.ct_date.iloc[30]
    df2.loc[late, ['home_score', 'away_score']] = df2.loc[late, ['away_score', 'home_score']].values
    box2 = {g: ({k: [dict(r, min=r['min'] * 0.5, pts=0) for r in v] for k, v in b.items()} if int(g[1:]) >= 30 else b)
            for g, b in box.items()}
    f2, _ = F.build(df2, box2, inj.iloc[0:0], RatingParams(lam=5.0, prior_minutes=50.0, min_games=10))
    cols = [c for c in f1.columns if not c.startswith('leak_') and c not in ('game_id',)]
    a = f1[f1.game_id.isin([f'g{i}' for i in range(31)])][cols].reset_index(drop=True)
    b = f2[f2.game_id.isin([f'g{i}' for i in range(31)])][cols].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)


# ------------------------------------------------------------------ models
def test_fit_logit_recovers_coefficients():
    rng = np.random.default_rng(3)
    x = rng.normal(size=20000)
    y = (rng.random(20000) < M.sigmoid(0.3 + 0.8 * x)).astype(float)
    beta = M.fit_logit(np.column_stack([np.ones_like(x), x]), y, l2=0.0)
    assert beta == pytest.approx([0.3, 0.8], abs=0.06)


def test_walk_forward_lr_never_uses_same_or_later_days():
    rng = np.random.default_rng(4)
    n = 900
    f = pd.DataFrame({'ct_date': [f'2022-{1 + i // 300:02d}-{1 + (i % 300) // 12:02d}' for i in range(n)],
                      'x': rng.normal(size=n)})
    f['y'] = (rng.random(n) < M.sigmoid(f.x)).astype(int)
    p1, _ = M.walk_forward_lr(f, ['x'], min_train=100)
    g = f.copy()
    last = g.ct_date == g.ct_date.max()
    g.loc[last, 'y'] = 1 - g.loc[last, 'y']
    p2, _ = M.walk_forward_lr(g, ['x'], min_train=100)
    assert np.allclose(p1.values, p2.values, equal_nan=True)
    assert p1.isna().sum() > 0  # early days lack training data and no fallback was given


def test_inj_adjust_and_disagreement_slope():
    assert M.inj_adjust([0.5], [0.0], 0.2)[0] == pytest.approx(0.5)
    assert M.inj_adjust([0.5], [5.0], 0.2)[0] == pytest.approx(M.sigmoid(1.0))
    rng = np.random.default_rng(5)
    pm = rng.uniform(0.3, 0.7, 20000)
    truth = np.clip(pm + rng.normal(0, 0.08, 20000), 0.01, 0.99)
    y = (rng.random(20000) < truth).astype(float)
    good = M.disagreement_slope(truth, pm, y)
    noise = M.disagreement_slope(np.clip(pm + rng.normal(0, 0.08, 20000), 0.01, 0.99), pm, y)
    assert good['slope'] == pytest.approx(1.0, abs=0.15)
    assert abs(noise['slope']) < 0.15


def test_roster_survives_offseason_gap():
    st = F.State()
    p = dict(id='x', name='X Y', min=30.0)
    st.add_box('1', 100, [p])
    assert st.roster('1', 300) == ['x']            # 200 days later (an off-season) he is still on the roster
    for d in range(F.ROSTER_GAMES):
        st.add_box('1', 301 + d, [dict(p, id='z', name='Z Q')])
    assert st.roster('1', 400) == ['z']            # dropped after ROSTER_GAMES team games without playing
    st.add_box('2', 401, [p])
    assert 'x' in st.roster('2', 402) and 'x' not in st.roster('1', 402)


def test_disagreement_slope_handles_empty_and_constant():
    assert M.disagreement_slope([], [], [])['slope'] is None
    assert M.disagreement_slope([0.5, 0.5, 0.5], [0.5, 0.5, 0.5], [1, 0, 1])['slope'] is None
