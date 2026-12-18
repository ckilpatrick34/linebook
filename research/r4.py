"""Development only. From repo root: python research/r4.py sample.zip
QG-13 sample, Python 3.11+, NumPy, SciPy and Node. No fills or live labels.
"""
import csv, io, json, sys, hashlib, subprocess, zipfile
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
from scipy.special import expit, logit
from scipy.optimize import minimize
from movement import epoch

def inputs(z, *, with_prices=False, with_book_probs=False):
    def read(name):
        with z.open(name+'.csv') as f:
            yield from csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig'))
    games={}
    unique=set()
    for r in read('matches'):
        i=r['match_id']
        t=epoch(r['tipoff_utc'])
        h,a=r['home_team_id'],r['away_team_id']
        assert h and a and h!=a and i and i not in games and (t,h,a) not in unique
        unique.add((t,h,a))
        games[i]=dict(t=t*1000,h=h,a=a,x=int(r['away_score']),y=int(r['home_score']))
    quotes={i:({}, {}) for i in games}
    for r in read('odds_moneyline'):
        if r['phase']!='prematch':continue
        i=r['match_id']
        book=r['bookmaker'].strip().casefold()
        try:
            stamp=epoch(r['quote_time_utc'])
            h,a=float(r['home_odds']),float(r['away_odds'])
            seq=int(r['sequence'])
        except ValueError:continue
        if not book or not (1<h<float('inf') and 1<a<float('inf')):continue
        for cutoff,d in zip((60,15),quotes[i]):
            if stamp+60>games[i]['t']/1000-cutoff*60:continue
            key=stamp,seq
            if book not in d or key>d[book][0]:d[book]=(key,a/(a+h),h,a)
            elif key==d[book][0] and d[book][2:]!=(h,a):raise ValueError('ambiguous update')
    rows=[]
    for i,g in games.items():
        x,y=quotes[i]
        names=sorted(x.keys()&y.keys())
        if len(names)>=3 and g['x']!=g['y']:
            rows.append((g['t'],i,*(np.median([d[b][1] for b in names]) for d in (x,y)),int(g['y']>g['x'])))
            if with_prices:
                rows[-1]+=tuple(np.median([y[b][j] for b in names]) for j in (2,3))
            if with_book_probs:
                rows[-1]+=(tuple(y[b][1] for b in names),)
    return games,sorted(rows)

def slate(games):
    src=Path('api/slate.mjs').read_text()
    assert hashlib.sha256(src.encode()).hexdigest() in ('b21b946154c2b567bc19a5ed118d1540eefb69b4038fb4a88c4940e486d18788', '079456d042612623631c314effc45d8e9cb10f7593d7ef1ddce33a90793ee772', '2f7a1440602258803bb85f0a22b340f9c7ea93c6f9924a1a39fb53ea20e99309', '5185582c0bcc0e87fff3d1a3e15fa911e72963f2fefbb787cad35a9f96989ee4', '2d67c38c7b313f6e92a4e09e1d5f25ae29b6278266caed5c358f22c7b6c41d56', '0dda9913dac6354cb194399d9f24cff1296a76dab4ba2168537a6c6a19419daf', 'ed4d7c43897d793766ae107602630d28e7c638737176d0e20767b70249f6fcd8')
    js="""const D=86400000,sum=a=>a.reduce((s,x)=>s+x,0),day=t=>new Date(t).toISOString().slice(0,10)
    """+src[src.index('function train('):src.index('async function supplement')]+"""
    function fit(games,anchor,soccer=false){
    """+src[src.index('const cutoff='):src.index(' for(const g of today)models')]+"""
    return model}
    const games=JSON.parse(require('fs').readFileSync(0,'utf8')),out={}
    const all=Object.values(games).sort((a,b)=>a.t-b.t)
    for(const [id,g] of Object.entries(games)){
      const history=all.filter(x=>x.t<g.t-D)
      if(history.length>=20)out[id]=fit(history,g.t)({h:g.h,a:g.a}).p
    }
    console.log(JSON.stringify(out))"""
    return json.loads(subprocess.check_output(['node','-e',js],input=json.dumps(games).encode()))

def model(X,z,y,train,test):
    def obj(w):
        u=z[train]+X[train]@w
        return np.sum(np.logaddexp(0,u)-y[train]*u)+12.5*w@w,X[train].T@(expit(u)-y[train])+25*w
    fit=minimize(obj,np.zeros(X.shape[1]),jac=True,method='L-BFGS-B')
    if not fit.success:raise RuntimeError(fit.message)
    return expit(z[test]+X[test]@fit.x)

def run(z):
    games,rows=inputs(z)
    base=slate(games)
    t,ids,early,m,y=zip(*rows)
    t=np.array(t)/1000
    y=np.array(y)
    m=np.array(m)
    z=logit(m)
    X=np.c_[np.ones(len(t)),z,np.clip(z-logit(early),-1,1)]
    dates=[datetime.fromtimestamp(v,timezone.utc) for v in t]
    months=np.array([d.strftime('%Y-%m') for d in dates])
    pred=np.full((len(t),5),np.nan)
    for month in sorted(set(months)):
        b=months==month
        a=t<t[b].min()-86400
        if a.sum()<200:continue
        pred[b,0]=y[a].mean()
        pred[b,1]=[base[ids[i]] for i in np.where(b)[0]]
        pred[b,2]=m[b]
        for k in (2,3):
            pred[b,k+1]=model(X[:,:k],z,y,a,b)
            np.testing.assert_allclose(pred[b,k+1],model(X[:,:k],z,np.where(b,1-y,y),a,b))
    use=np.isfinite(pred[:,0])
    weeks=np.array([(d.toordinal()-1)//7 for d in dates])[use]
    p=pred[use].clip(1e-10,1-1e-10)
    truth=y[use,None]
    bs=(p-truth)**2
    ll=-truth*np.log(p)-(1-truth)*np.log1p(-p)
    print('games, matched, scored, weeks',len(games),len(rows),sum(use),len(set(weeks)))
    print('home, slate, market, calibration, movement')
    print('Brier',bs.mean(0),'log loss',ll.mean(0))
    diff=bs[:,2:4]-bs[:,4,None]
    block=np.array([[*(diff[weeks==w].sum(0)),sum(weeks==w)] for w in sorted(set(weeks))])
    draws=block[np.random.default_rng(73).integers(len(block),size=(10000,len(block)))].sum(1)
    print('gains',diff.mean(0),'adjusted intervals',np.quantile(draws[:,:2]/draws[:,2,None],[.025/8,1-.025/8],axis=0))
    loo=block.sum(0)-block
    print('leave-week-out range',np.ptp(loo[:,:2]/loo[:,2,None],axis=0))
    for lo,hi in zip([0,.2,.4,.6,.8],[.2,.4,.6,.8,1]):
        b=(p[:,2]>=lo)&(p[:,2]<hi)
        if b.any():print('market bin',lo,sum(b),p[b,4].mean(),truth[b].mean())
if __name__=='__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!='d06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('sample changed')
        with zipfile.ZipFile(f) as z:run(z)
