import numpy as np
from datetime import datetime, timezone
from qg32 import months, collapse, consensus, design, fit, predict, select, train_mask, valid, walk_forward


def test_disagreeing_skins_drop_the_brand():
    q = collapse([('Caesars Sportsbook (New Jersey)', (1.9, 2.0)), ('Caesars Sportsbook (Tennessee)', (1.95, 2.0)),
                  ('Unibet', (1.8, 2.1)), ('SugarHouse', (1.8, 2.1)), ('DraftKings', (1.85, 2.05))])
    assert set(q) == {'kambi', 'draftkings'}


def test_consensus_removes_margin_and_rejects_bad_books():
    q = valid({'a': (1.8, 2.0), 'b': (1.9, 1.9), 'c': (1.5, 1.5)})
    assert set(q) == {'a', 'b'}
    assert abs(consensus(q).sum()-1) < 1e-12


def test_training_window_is_strictly_past():
    ts = np.array([0., 86400*30, 86400*31-1, 86400*31])
    assert train_mask(ts, 86400*32).tolist() == [True, True, True, False]


def test_market_generated_outcomes_keep_identity():
    rng = np.random.default_rng(0)
    p = rng.uniform(.05, .95, 4000)
    events = [dict(p1=np.array([q, 1-q]), league='X') for q in p]
    y = (rng.uniform(size=len(p)) > p).astype(int)
    X = np.array([design(e, 'C3', ['X'])[0] for e in events])
    off = np.log(np.array([e['p1'] for e in events]))
    w = fit(X, off, y, np.full(X.shape[2], 25.))
    assert np.abs(w).max() < .3 and abs(w.mean()) < .1


def test_walk_forward_ignores_future_labels():
    rng = np.random.default_rng(1)
    n = 900
    p = rng.uniform(.2, .8, n)
    events = [dict(t=float(i*86400), y=int(rng.uniform() > q), p1=np.array([q, 1-q]), league='X') for i, q in enumerate(p)]
    a = walk_forward(events, ['C2'], ['X'])['C2']
    for e in events[577:]:  # 1971-08-01, a month start
        e['y'] = 1-e['y']
    b = walk_forward(events, ['C2'], ['X'])['C2']
    starts = {m: datetime.strptime(m+'-01', '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp() for m in set(months([e['t'] for e in events]))}
    early = np.array([starts[m] <= events[577]['t'] for m in months([e['t'] for e in events])])
    assert np.isfinite(a[early]).any() and np.allclose(a[early], b[early], equal_nan=True)


def test_selection_needs_long_price_and_edge():
    e = dict(median=np.array([1.5, 3.2]))
    assert select([e], np.array([[.6, .33]])) == [(0, 1)]
    assert select([e], np.array([[.7, .30]])) == []
