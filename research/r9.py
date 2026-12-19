"""LB-R9 NBA development only. Run python research/r9.py sample.zip from root."""
import csv
import hashlib
import io
import sys
import zipfile
from datetime import datetime, timezone
from statistics import median

import numpy as np
from scipy.special import logit
from movement import epoch
from r4 import inputs, slate
from r6 import bands, forecast, report
from r8 import paired


def spreads(records, games, lag):
    latest = {i: {} for i in games}
    for row in records:
        if row['phase'] != 'prematch' or row['line_slot'] != '1':
            continue
        i = row['match_id']
        book = row['bookmaker'].strip().casefold()
        stamp = epoch(row['quote_time_utc'])
        if not book or stamp + lag > games[i]['t']/1000 - 900:
            continue
        key = stamp, int(row['sequence'])
        prices = tuple(row[k] for k in ('line','home_odds','away_odds'))
        old = latest[i].get(book)
        if old and key == old[0] and prices != old[1]:
            raise ValueError('conflicting spread')
        if not old or key > old[0]:
            latest[i][book] = key, prices
    out = {}
    for i, books in latest.items():
        lines = []
        for _, prices in books.values():
            try:
                line, h, a = map(float, prices)
            except ValueError:
                continue
            if np.isfinite([line,h,a]).all() and min(h,a)>1:
                lines.append(line)
        if len(lines)>=3:
            out[i] = median(lines)
    return out


def run(z):
    games, rows = inputs(z, with_prices=True)
    base = slate(games)
    times, ids, _, m, y, home, away = zip(*rows)
    t,m,y = map(np.array,(times,m,y))
    dates = [datetime.fromtimestamp(v/1000, timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    dog, price, sign = bands(m,home,away)
    zero = forecast(t,months,m,y,np.zeros_like(m))
    keep = np.isfinite(zero[:,0])
    weeks = np.array([(d.toordinal()-1)//7 for d in dates])[keep]
    truth = np.where(dog,y,1-y)[keep]
    for lag in (60,300):
        with z.open('odds_spread.csv') as f:
            lines = spreads(csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig')),games,lag)
        x = np.array([np.clip(-lines[i]/7.5-logit(q),-1,1) if i in lines else 0
                      for i,q in zip(ids,m)])
        pred = forecast(t,months,m,y,x)
        np.testing.assert_allclose(zero[keep,2],pred[keep,1],atol=1e-7)
        p = np.c_[pred[:,0],[base.get(i,np.nan) for i in ids],m,pred[:,1:]][keep]
        if not np.isfinite(p).all():
            raise ValueError('missing comparator')
        p = np.where(dog[keep,None],p,1-p).clip(1e-10,1-1e-10)
        print('lag, matched, scored, missing spread',lag,len(rows),sum(keep),
              sum(i not in lines for i in np.array(ids)[keep]))
        paired(weeks,truth,p)
        long = sign[keep]!=0
        for name,take in [('all',price[keep]>1),('long dogs',long),
                          ('signals',long & (p[:,1]*price[keep]>1)),
                          ('3-4',long & (price[keep]<4)),('4+',long & (price[keep]>=4)),
                          ('below20',long & (p[:,4]<.2)),('20+',long & (p[:,4]>=.2))]:
            report(name,take,weeks,truth,p,price[keep])


if __name__ == '__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!='d06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('sample changed')
        with zipfile.ZipFile(f) as archive:
            run(archive)
