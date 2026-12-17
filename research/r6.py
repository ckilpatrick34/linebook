"""LB-R6 development only. From root run python research/r6.py sample.zip (R4 source)."""
import hashlib
import sys
import zipfile
from datetime import datetime, timezone

import numpy as np
from scipy.special import logit
from r4 import inputs, model, slate


def bands(m, home, away):
    dog = m < .5
    price = np.where(dog, home, away)
    if not np.all(np.isfinite(price) & (price > 1)):
        raise ValueError("missing paired price")
    return dog, price, np.sign(.5-m) * (price >= 3)


def forecast(t, months, m, y, sign):
    z = logit(m)
    X = np.c_[np.ones(len(t)), z, sign]
    out = np.full((len(t), 3), np.nan)
    for month in sorted(set(months)):
        test = months == month
        train = t < t[test].min() - 86400000
        if train.sum() < 200:
            continue
        out[test, 0] = y[train].mean()
        for k in (2, 3):
            out[test, k-1] = model(X[:, :k], z, y, train, test)
    return out


def report(name, take, weeks, truth, p, price):
    w, y, f, odds = weeks[take], truth[take], p[take], price[take]
    print(name, len(w), len(set(w)))
    if not len(w):
        return
    b = (f-y[:, None])**2
    loss = -np.log(np.where(y[:, None], f, 1-f))
    print('observed', y.mean(), 'means', f.mean(0))
    print('Brier', b.mean(0), 'logloss', loss.mean(0))
    # Quoted payout identity. No price availability or execution assumption.
    print('quoted raw EV, market EV, outcome minus market',
          (odds*f[:,1]-1).mean(), (odds*f[:,2]-1).mean(), (odds*(y-f[:,2])).mean())
    if name != 'long' or len(set(w)) < 2:
        return
    delta = b[:,2:4]-b[:,4,None]
    block = np.array([[*(delta[w==i].sum(0)), sum(w==i)] for i in sorted(set(w))])
    rng = np.random.default_rng(606)
    draw = block[rng.integers(len(block), size=(100000,len(block)))].sum(1)
    loo = block.sum(0)-block
    gains = loo[:,:2]/loo[:,2,None]
    print('paired Brier gain', delta.mean(0), 'log gain', loss[:,2:4].mean(0)-loss[:,4].mean())
    print('adjusted', np.quantile(draw[:,:2]/draw[:,2,None], [.025/128,1-.025/128],axis=0))
    print('drop week', gains.min(0), gains.max(0), 'max week share', block[:,2].max()/len(w))


def run(archive):
    games, rows = inputs(archive, with_prices=True)
    base = slate(games)
    t, ids, _, m, y, home, away = zip(*rows)
    t, m, y = map(np.array, (t,m,y))
    dog, price, sign = bands(m, home, away)
    dates = [datetime.fromtimestamp(v/1000,timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    pred = forecast(t, months, m, y, sign)
    keep = np.isfinite(pred[:,0])
    print('games matched warmup', len(games), len(rows), sum(~keep))
    print('home rate / Linebook / consensus / calibrated / band, oriented to dog')
    p = np.c_[pred[:,0], [base.get(i,np.nan) for i in ids], m, pred[:,1:]][keep]
    if not np.isfinite(p).all():
        raise ValueError('missing comparator')
    p = np.where(dog[keep,None],p,1-p).clip(1e-10,1-1e-10)
    truth = np.where(dog,y,1-y)[keep]
    weeks = np.array([(d.toordinal()-1)//7 for d in dates])[keep]
    price = price[keep]
    long = sign[keep]!=0
    for name, take in [('all',price>1),('long',long),('raw signal',long & (p[:,1]*price>1)),
                       ('3 to <4',long & (price<4)),('4+',long & (price>=4)),
                       ('p<.2',long & (p[:,4]<.2)),('p>=.2',long & (p[:,4]>=.2))]:
        report(name,take,weeks,truth,p,price)


if __name__ == '__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest() != 'd06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('sample changed')
        with zipfile.ZipFile(f) as archive:
            run(archive)
