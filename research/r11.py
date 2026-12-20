"""LB-R11. Development on historical NBA quotes. Run python research/r11.py sample.zip."""
from r8 import paired
import hashlib
import sys
import zipfile
from datetime import datetime, timezone

import numpy as np
from scipy.special import logit
from r4 import inputs, slate
from r6 import bands, forecast, report



def tilt(updates, tip_ms, lag):
    """Isolate recency from simple averaging. No extrapolation of unavailable quotes."""
    if len(updates)<3:
        return 0.
    stamps, probs = np.asarray(updates,dtype=float).T
    if not (np.isfinite(stamps).all() and np.all((0<probs)&(probs<1))
            and np.all(stamps+lag<=tip_ms/1000-900)):
        raise ValueError("invalid or late quote")
    weights = np.exp2((stamps-stamps.max())/300)
    return np.clip((np.average(probs,weights=weights)-probs.mean())/.01,-2.,2.)


def run(archive):
    games, rows = inputs(archive, with_prices=True)
    base = slate(games)
    t, ids, _, m, y, home, away = zip(*rows)
    t, m, y = map(np.array, (t,m,y))
    raw = np.array([base.get(i,np.nan) for i in ids])
    dates = [datetime.fromtimestamp(v/1000, timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    for lag in (60,300):
        _, updates = inputs(archive,with_updates=True,lag=lag)
        features = {i:tilt(u,tip,lag) for tip,i,_,_,_,u in updates}
        x = np.array([features.get(i,0.) for i in ids])
        print('feature lag, missing, nonzero',lag,sum(i not in features for i in ids),sum(abs(x)>1e-10))
        evaluate(t,months,m,y,x,raw,dates,home,away)


def evaluate(t,months,m,y,x,raw,dates,home,away):
    pred = forecast(t,months,m,y,x)
    keep = np.isfinite(pred[:,0])
    zero = forecast(t,months,m,y,np.zeros_like(x))
    np.testing.assert_allclose(zero[keep,2],pred[keep,1],atol=1e-7)
    print('matched warmup scored missing raw',len(t),sum(~keep),sum(keep),sum(np.isnan(raw)))
    p = np.c_[pred[:,0],raw,m,pred[:,1:]][keep]
    if not np.isfinite(p).all():
        raise ValueError('missing scored comparator')
    dog, price, sign = bands(m,home,away)
    p = np.where(dog[keep,None],p,1-p).clip(1e-10,1-1e-10)
    truth = np.where(dog,y,1-y)[keep]
    weeks = np.array([(d.toordinal()-1)//7 for d in dates])[keep]
    price = price[keep]
    long = sign[keep]!=0
    print('underdog orientation: baseline, Linebook, market, calibration, recency')
    paired(weeks,truth,p)
    for name,take in [('all',price>1),('long dogs',long),('raw signals',long & (p[:,1]*price>1)),
                      ('3 to <4',long & (price<4)),('4+',long & (price>=4)),
                      ('p<.2',long & (p[:,4]<.2)),('p>=.2',long & (p[:,4]>=.2))]:
        report(name,take,weeks,truth,p,price)
        if name in ('long dogs','raw signals') and len(set(weeks[take]))>=2:
            paired(weeks[take],truth[take],p[take])


if __name__=='__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!='d06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('sample changed')
        with zipfile.ZipFile(f) as archive:
            run(archive)
