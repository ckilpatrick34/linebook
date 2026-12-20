"""LB-R10. Development on historical NBA quotes. Run python research/r10.py sample.zip."""
from r8 import paired
import hashlib
import sys
import zipfile
from datetime import datetime, timezone

import numpy as np
from scipy.special import logit
from r4 import inputs, slate
from r6 import bands, forecast, report



def pressure(m, home, away):
    """Signed excess implied mass of the paired median prices, per 5 percentage points."""
    h,a = np.asarray(home),np.asarray(away)
    if not np.all((m>0)&(m<1)&np.isfinite(h)&np.isfinite(a)&(h>1)&(a>1)):
        raise ValueError("invalid market or odds")
    return np.sign(m-.5)*np.clip((1/h+1/a-1)/.05,-2,2)


def run(archive):
    games, rows = inputs(archive, with_prices=True)
    base = slate(games)
    t, ids, _, m, y, home, away = zip(*rows)
    t, m, y = map(np.array, (t,m,y))
    raw = np.array([base.get(i,np.nan) for i in ids])
    dates = [datetime.fromtimestamp(v/1000, timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    x = pressure(m,home,away)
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
    print('underdog orientation: baseline, Linebook, market, calibration, pressure')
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
