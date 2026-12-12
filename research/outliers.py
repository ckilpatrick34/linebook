"""Run python research/outliers.py --offline after research/replay.py has cached the NBA files.
Backtests the engine.mjs rule on NBA moneylines: back a book whose price beats the median of the other books.
Open and close are labels without timestamps, so a listed price may not have been bettable.
"""
import csv,gzip,collections,numpy as np,pandas as pd
from pathlib import Path
C=Path.home()/'.cache/linebook-replays'
dec=lambda v:1+v/100 if v>0 else 1-100/v
res={r['game_id']:(r['game_date'],int(r['season_start']),int(r['home_score'])>int(r['away_score'])) for r in csv.DictReader(gzip.open(C/'odds_event_crosswalk.csv.gz','rt')) if r['join_status']=='verified'}
q=collections.defaultdict(dict)
for r in csv.DictReader(gzip.open(C/'odds_moneyline.csv.gz','rt')):
    if r['benchmark_eligible']=='True' and r['score_verified']=='True' and r['game_id'] in res:
        q[r['game_id'],r['snapshot']][r['bookmaker']]=(dec(float(r['home_moneyline'])),dec(float(r['away_moneyline'])))
def boot(d):
    z=d.groupby('wk').pnl.agg(['sum','size']).values;i=np.random.default_rng(1).choice(len(z),(5000,len(z)));return np.round(np.quantile(z[i,0].sum(1)/z[i,1].sum(1),[.025,.975])*100,1)
for snap in ['open','close']:
  for minbooks,lo in [(5,.03),(5,.015),(3,.03),(3,.015)]:
    bets=[]
    for (gid,s),books in q.items():
        if s!=snap or len(books)<minbooks:continue
        date,year,homewin=res[gid];nv={k:(1/h)/(1/h+1/a) for k,(h,a) in books.items()}
        close=q.get((gid,'close'),{});cm=np.median([(1/h)/(1/h+1/a) for h,a in close.values()]) if close else np.nan
        best=None
        for k,(h,a) in books.items():
            others=[v for j,v in nv.items() if j!=k];m=np.median(others)
            for side,price,p,win,cp in [(0,h,m,homewin,cm),(1,a,1-m,not homewin,1-cm)]:
                ev=p*price-1;sup=np.mean([(o if side==0 else 1-o)*price>1 for o in others])
                if p<.1 or ev<lo or ev>.2 or sup<.75 or (best and ev<=best[0]):continue
                best=(ev,price*win-1,cp*price-1,date,year)
        if best:bets.append(best)
    d=pd.DataFrame(bets,columns=['ev','pnl','clv','date','year']);d['wk']=pd.to_datetime(d.date).dt.to_period('W').astype(str)
    print(f'{snap:5s} books>={minbooks} edge>={lo}: bets {len(d)}, claimed edge {d.ev.mean()*100:.1f}%, ROI {d.pnl.mean()*100:.1f}% 95% {boot(d)}, value vs closing consensus {d.clv.mean()*100:.1f}%, seasons',sorted(d.year.unique()))
