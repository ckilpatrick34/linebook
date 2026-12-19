"""LB-R8. Historical NBA moneyline development only. Run from repo root with the R4 ZIP."""
import hashlib
import sys
import zipfile
from datetime import datetime, timezone

import numpy as np
from scipy.special import logit
from r4 import inputs, slate
from r6 import bands, forecast, report


def residual(raw, market):
    if not np.all((market > 0) & (market < 1)):
        raise ValueError('invalid market')
    # A missing reconstruction supplies no correction during warmup.
    return np.clip(logit(np.where(np.isnan(raw), market, raw))-logit(market), -1, 1)


def paired(w, y, p):
    y = y[:, None]
    losses = [(p-y)**2, -np.log(np.where(y, p, 1-p))]
    delta = np.column_stack([loss[:,2:4]-loss[:,4,None] for loss in losses])
    groups = np.unique(w)
    if len(groups) < 2:
        raise ValueError('insufficient weeks')
    blocks = np.array([[*delta[w==i].sum(0), sum(w==i)] for i in groups])
    rng = np.random.default_rng(808)
    sample = blocks[rng.integers(len(groups), size=(100000,len(groups)))].sum(1)
    alpha = .025/512
    ci = np.quantile(sample[:,:4]/sample[:,4,None], [alpha,1-alpha], axis=0)
    omit = blocks.sum(0)-blocks
    loo = omit[:,:4]/omit[:,4,None]
    print('Brier gains vs market/calibration, log gains vs market/calibration',delta.mean(0))
    print('bounds',ci,'leave-week-out range',loo.min(0),loo.max(0))
    print('largest week share',blocks[:,4].max()/len(w),'development gate',bool((ci[0]>0).all()))


def run(archive):
    games, rows = inputs(archive, with_prices=True)
    base = slate(games)
    t, ids, _, m, y, home, away = zip(*rows)
    t, m, y = map(np.array, (t,m,y))
    raw = np.array([base.get(i,np.nan) for i in ids])
    dates = [datetime.fromtimestamp(v/1000, timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    x = residual(raw,m)
    pred = forecast(t,months,m,y,x)
    keep = np.isfinite(pred[:,0])
    zero = forecast(t,months,m,y,np.zeros_like(x))
    np.testing.assert_allclose(zero[keep,2],pred[keep,1],atol=1e-7)
    print('games matched warmup scored missing raw',len(games),len(rows),sum(~keep),sum(keep),sum(np.isnan(raw)))
    p = np.c_[pred[:,0],raw,m,pred[:,1:]][keep]
    if not np.isfinite(p).all():
        raise ValueError('missing scored comparator')
    dog, price, sign = bands(m,home,away)
    p = np.where(dog[keep,None],p,1-p).clip(1e-10,1-1e-10)
    truth = np.where(dog,y,1-y)[keep]
    weeks = np.array([(d.toordinal()-1)//7 for d in dates])[keep]
    price = price[keep]
    long = sign[keep]!=0
    print('underdog orientation: baseline, Linebook, market, calibration, residual')
    paired(weeks,truth,p)
    for name,take in [('all',price>1),('long dogs',long),('raw signals',long & (p[:,1]*price>1)),
                      ('3 to <4',long & (price<4)),('4+',long & (price>=4)),
                      ('p<.2',long & (p[:,4]<.2)),('p>=.2',long & (p[:,4]>=.2))]:
        report(name,take,weeks,truth,p,price)


if __name__=='__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!='d06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('sample changed')
        with zipfile.ZipFile(f) as archive:
            run(archive)
