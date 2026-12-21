"""NBA development only. Run python research/r12.py sample.zip from repository root."""
import hashlib, sys, zipfile
from datetime import datetime, timezone
import numpy as np
from r4 import inputs, slate
from r6 import forecast, bands, report
from r8 import paired

DAY = 86400000


def surprise(t, months, teams, market, wins):
    """Freeze each team's decayed residual at each UTC month boundary."""
    t, market, wins = map(np.asarray, (t, market, wins))
    if not (np.all(np.isfinite(t)) and np.all((market>0)&(market<1))
            and np.all(np.isin(wins,[0,1])) and len(t)==len(teams)==len(months)):
        raise ValueError('invalid rows')
    out = np.zeros(len(t))
    for month in sorted(set(months)):
        test = np.flatnonzero(months==month)
        anchor = t[test].min()
        stats = {}
        for i in np.flatnonzero(t < anchor-DAY):
            w = np.exp2((t[i]-anchor)/(30*DAY))
            for team, sign in zip(teams[i], (1,-1)):
                num, den = stats.get(team,(0.,10.))
                stats[team] = num + sign*w*(wins[i]-market[i]), den+w
        def score(team):
            num, den = stats.get(team,(0.,10.))
            return num/den
        for i in test:
            h,a = teams[i]
            if not h or not a or h==a:
                raise ValueError('invalid matchup')
            out[i] = np.clip(10*(score(h)-score(a)),-2,2)
    return out


def run(z):
    games,rows = inputs(z,with_prices=True)
    raw = slate(games)
    t,ids,_,m,y,home,away = zip(*rows)
    t,m,y = map(np.asarray,(t,m,y))
    dates = [datetime.fromtimestamp(v/1000,timezone.utc) for v in t]
    months = np.array([d.strftime('%Y-%m') for d in dates])
    teams = [(games[i]['h'],games[i]['a']) for i in ids]
    x = surprise(t,months,teams,m,y)
    pred = forecast(t,months,m,y,x)
    keep = np.isfinite(pred[:,0])
    null = forecast(t,months,m,y,np.zeros_like(x))
    np.testing.assert_allclose(null[keep,2],pred[keep,1],atol=1e-7)
    for month in set(months[keep]):
        b = months==month
        fake = np.where(months>=month,1-y,y)
        altered = forecast(t,months,m,fake,surprise(t,months,teams,m,fake))
        np.testing.assert_allclose(pred[b],altered[b])
    print('matched warmup scored',len(t),sum(~keep),sum(keep))
    p = np.c_[pred[:,0],[raw.get(i,np.nan) for i in ids],m,pred[:,1:]][keep]
    if not np.isfinite(p).all():
        raise ValueError('missing comparator')
    dog,price,sign = bands(m,home,away)
    p = np.where(dog[keep,None],p,1-p).clip(1e-10,1-1e-10)
    truth = np.where(dog,y,1-y)[keep]
    weeks = np.array([(d.toordinal()-1)//7 for d in dates])[keep]
    price = price[keep]
    long = sign[keep]!=0
    print('underdog: league Linebook market calibration team')
    for name,take in [('all',price>1),('long dogs',long),('raw signals',long & (p[:,1]*price>1)),
                      ('3 to <4',long & (price<4)),('4+',long & (price>=4)),
                      ('p<.2',long & (p[:,4]<.2)),('p>=.2',long & (p[:,4]>=.2))]:
        report(name,take,weeks,truth,p,price)
        if name in ('all','long dogs','raw signals') and len(set(weeks[take]))>=2:
            paired(weeks[take],truth[take],p[take])
    for month in sorted(set(months[keep])):
        take = months[keep]==month
        report(month,take,weeks,truth,p,price)


if __name__=='__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!='d06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('sample changed')
        with zipfile.ZipFile(f) as archive:
            run(archive)
