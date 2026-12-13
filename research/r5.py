"""LB-R5 development replay. python research/r5.py sample.zip schedule_directory
Use the eight NBA_2021_games-{month}.html pages from Basketball Reference
saved with lowercase month names (december through july, no extension).
"""
import csv, hashlib, io, re, sys, zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from r4 import inputs, model, slate, epoch

ET = ZoneInfo('America/New_York')

def day(ms):
    return datetime.fromtimestamp(ms / 1000, ET).date()

def audit(z, folder):
    expected = Counter()
    for month in 'december january february march april may june july'.split():
        page = (Path(folder) / month).read_text()
        for row in page.split('</tr>'):
            if 'Box Score</a>' not in row:
                continue
            def field(key):
                cell = re.search('data-stat="' + key + '"[^>]*>(.*?)</t[dh]>', row)
                return re.sub('<[^>]+>', '', cell[1]).strip()
            date = datetime.strptime(field('date_game'), '%a, %b %d, %Y').date()
            expected[date, field('home_team_name'), field('visitor_team_name')] += 1
    observed = Counter()
    teams = {}
    with z.open('matches.csv') as f:
        for g in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig')):
            for side in ['home_team', 'away_team']:
                if teams.setdefault(g[side+'_id'], g[side]) != g[side]:
                    raise ValueError('Team identity changed')
            observed[day(epoch(g['tipoff_utc'])*1000), g['home_team'], g['away_team']] += 1
    print('schedule', expected.total(), observed.total(), 'differences',
          (expected-observed).total(), (observed-expected).total())
    if expected != observed or observed.total() != 1171 or len(set(teams.values())) != 30 or len(teams) != 30:
        raise ValueError((list((expected-observed))[:5], list((observed-expected))[:5]))
    print('schedule SHA256', hashlib.sha256(repr(sorted(expected.items())).encode()).hexdigest())

def rest(games):
    last, result = {}, {}
    for i, g in sorted(games.items(), key=lambda pair: pair[1]['t']):
        d = day(g['t'])
        flags = []
        for team in [g['a'], g['h']]:
            if not team or last.get(team) == d:
                raise ValueError('Invalid or duplicate team-day')
            flags.append(None if team not in last else int((d-last[team]).days == 1))
            last[team] = d
        result[i] = None if None in flags else flags[0]-flags[1]
    return result

def run(z, folder):
    audit(z, folder)
    games, rows = inputs(z)
    short, base = rest(games), slate(games)
    times, ids, _, market, labels = zip(*rows)
    t = np.array(times) / 1000
    y = np.array(labels)
    odds = np.log(np.array(market)/(1-np.array(market)))
    feature = np.array([short[i] or 0 for i in ids])
    X = np.c_[np.ones(len(t)), odds, feature]
    dates = [datetime.fromtimestamp(v, timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    pred = np.full((len(t), 5), np.nan)
    for month in sorted(set(months)):
        test = months == month
        train = t < t[test].min()-86400
        if train.sum() < 200:
            continue
        pred[test, 0] = y[train].mean()
        pred[test, 1] = [base[ids[i]] for i in np.where(test)[0]]
        pred[test, 2] = np.array(market)[test]
        for k in (2, 3):
            pred[test, k+1] = model(X[:, :k], odds, y, train, test)
            np.testing.assert_allclose(pred[test, k+1],
                model(X[:, :k], odds, np.where(test, 1-y, y), train, test))
    use = np.isfinite(pred[:, 0])
    weeks = np.array([(d.toordinal()-1)//7 for d in dates])[use]
    p = pred[use].clip(1e-10, 1-1e-10)
    truth = y[use, None]
    bs = (p-truth)**2
    ll = -truth*np.log(p)-(1-truth)*np.log1p(-p)
    print('matched, scored, weeks', len(rows), sum(use), len(set(weeks)))
    print('rest all / scored', Counter(short.values()), Counter(short[i] for i in np.array(ids)[use]))
    print('home, slate, consensus, calibration, rest')
    print('Brier', bs.mean(0), 'log loss', ll.mean(0))
    diff = np.c_[bs[:, 2:4]-bs[:, 4,None], ll[:, 2:4]-ll[:, 4,None]]
    block = np.array([[*(diff[weeks==w].sum(0)), sum(weeks==w)] for w in sorted(set(weeks))])
    draws = block[np.random.default_rng(73).integers(len(block), size=(10000,len(block)))].sum(1)
    print('paired Brier then log gains', diff.mean(0))
    print('adjusted Brier intervals', np.quantile(draws[:,:2]/draws[:,4,None],[.0025,.9975],axis=0))
    loo = block.sum(0)-block
    gains = loo[:,:4]/loo[:,4,None]
    print('omit one week min/max', gains.min(0), gains.max(0))
    for j in [2,4]:
        for n in range(5):
            b = (p[:,j]>=n/5)&(p[:,j]<(n+1)/5)
            if b.any():
                print('market' if j==2 else 'rest', n/5, b.sum(), p[b,4].mean(), truth[b].mean())
    for v in (-1,0,1):
        b = feature[use]==v
        if b.any():
            print('rest flag', v, b.sum(), diff[b].mean(0))

if __name__ == '__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest() != 'd06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('Unexpected sample')
        with zipfile.ZipFile(f) as z:
            run(z, sys.argv[2])
