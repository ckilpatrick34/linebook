"""LB-R7. From repo root: python research/r7.py sample.zip (same input as R4).
Historical diagnostic only. Named feeds do not establish independent offers.
"""
import hashlib
import sys
import zipfile
from datetime import datetime, timezone

import numpy as np
from r4 import inputs, slate
from r6 import bands, forecast, report


def disagreement(probs):
    values = np.asarray(probs, dtype=float)
    if values.ndim != 1 or len(values) < 3 or not np.all((0 < values) & (values < 1)):
        raise ValueError('incomplete market')
    m = np.median(values)
    return np.sign(.5-m) * min(3., 100*np.median(abs(values-m)))


def paired(weeks, truth, p):
    y = truth[:, None]
    losses = [(p-y)**2, -np.log(np.where(y, p, 1-p))]
    gains = np.column_stack([a[:,2:4]-a[:,4,None] for a in losses])
    block = np.array([[*gains[weeks==w].sum(0), sum(weeks==w)] for w in np.unique(weeks)])
    if len(block) < 2:
        raise ValueError('insufficient weeks')
    rng = np.random.default_rng(707)
    draws = block[rng.integers(len(block),size=(100000,len(block)))].sum(1)
    alpha = .025/256
    bounds = np.quantile(draws[:,:4]/draws[:,4,None], [alpha,1-alpha], axis=0)
    loo = block.sum(0)-block
    drop = loo[:,:4]/loo[:,4,None]
    print('Brier vs market/calibration, log vs market/calibration', gains.mean(0))
    print('adjusted intervals', bounds)
    print('drop week', drop.min(0), drop.max(0), 'largest share', block[:,4].max()/len(p))
    print('development gate', bool(np.all(bounds[0]>0) and np.all(gains.mean(0)>0)))


def run(archive):
    games, rows = inputs(archive, with_prices=True, with_book_probs=True)
    base = slate(games)
    times, ids, _, m, y, home, away, books = zip(*rows)
    t, m, y = map(np.array, (times,m,y))
    dog, price, sign = bands(m, home, away)
    dates = [datetime.fromtimestamp(v/1000,timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    x = np.array([disagreement(v) for v in books])
    pred = forecast(t,months,m,y,x)
    keep = np.isfinite(pred[:,0])
    zero = forecast(t,months,m,y,np.zeros_like(x))
    np.testing.assert_allclose(zero[keep,2],pred[keep,1],atol=1e-7)
    print('games matched warmup scored zero-feature',len(games),len(rows),sum(~keep),sum(keep),sum(x[keep]==0))
    p = np.c_[pred[:,0], [base.get(i,np.nan) for i in ids], m, pred[:,1:]][keep]
    if not np.isfinite(p).all():
        raise ValueError('missing comparator')
    p = np.where(dog[keep,None],p,1-p).clip(1e-10,1-1e-10)
    truth = np.where(dog,y,1-y)[keep]
    weeks = np.array([(d.toordinal()-1)//7 for d in dates])[keep]
    price = price[keep]
    long = sign[keep]!=0
    print('home rate, Linebook, market, calibrated, dispersion (underdog orientation)')
    paired(weeks,truth,p)
    for name,take in [('all',price>1),('long dogs',long),('raw signals',long & (p[:,1]*price>1)),
                      ('3 to <4',long & (price<4)),('4+',long & (price>=4)),
                      ('p<.2',long & (p[:,4]<.2)),('p>=.2',long & (p[:,4]>=.2))]:
        report(name,take,weeks,truth,p,price)


if __name__ == '__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest() != 'd06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('sample changed')
        with zipfile.ZipFile(f) as archive:
            run(archive)
