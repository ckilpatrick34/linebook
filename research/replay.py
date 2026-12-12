"""Run python research/replay.py from repo root with Python 3.11+, numpy, pandas and Node 22+.
Only the checked-out Linebook code is executed. Downloaded inputs are CSV data.
Use --offline to replay cached files. Compare SHA-256 digests for revisions.
"""
import collections,csv,gzip,hashlib,json,subprocess,sys,urllib.request
from pathlib import Path
import numpy as np
import pandas as pd
cache=Path.home()/'.cache'/'linebook-replays'
cache.mkdir(exist_ok=True,parents=True)
def read(repo,path):
 f=cache/Path(path).name
 if not f.exists() and '--offline' not in sys.argv:
  with urllib.request.urlopen('https://raw.githubusercontent.com/'+repo+'/HEAD/'+path,timeout=90) as response:
   f.write_bytes(response.read())
 raw=f.read_bytes()
 print(f.name,hashlib.sha256(raw).hexdigest())
 if path.endswith('.gz'): raw=gzip.decompress(raw)
 return csv.DictReader(raw.decode('utf-8-sig').splitlines())
rows=[]
def val(x):return float(x) if x else None
for r in read('nflverse/nfldata','data/games.csv'):
 if not (2016<=int(r['season'])<=2025 and r['home_score'] and r['away_score']):continue
 prices={alias:val(r[key]) for alias,key in zip('hm am line ho ao total over under'.split(),'home_moneyline away_moneyline spread_line home_spread_odds away_spread_odds total_line over_odds under_odds'.split())}
 rows.append(dict(l='NFL',year=int(r['season']),date=r['gameday'],h=r['home_team'],a=r['away_team'],y=int(r['home_score']),x=int(r['away_score']),neutral=r['location']=='Neutral',**prices))
nba='johnson-lee-v0/NBA-Games-Outcome'
quotes=collections.defaultdict(dict)
for r in read(nba,'data/processed/odds_moneyline.csv.gz'):
 if r['benchmark_eligible']=='True' and r['score_verified']=='True':quotes[r['game_id'],r['snapshot']][r['bookmaker']]=[val(r['home_moneyline']),val(r['away_moneyline'])]
for r in read(nba,'data/processed/odds_event_crosswalk.csv.gz'):
 if r['join_status']!='verified' or int(r['season_start']) not in (2023,2024,2025):continue
 def pick(label):
  b=quotes[r['game_id'],label]
  return next((b[k] for k in ['DraftKings','ESPN BET','MGM'] if k in b),[None,None])
 hm,am=pick('close')
 rows.append(dict(l='NBA',year=int(r['season_start']),date=r['game_date'],a=r['away_abbr'],h=r['home_abbr'],x=int(r['away_score']),y=int(r['home_score']),neutral=False,hm=hm,am=am,op=pick('open')))
source=Path('api/slate.mjs').read_text(encoding='utf8')
train=source[source.index('function train('):source.index('async function supplement')]
tune=source[source.index('const cutoff='):source.index(' for(const g of today)models')]
js="""const D=86400000,sum=a=>a.reduce((s,x)=>s+x,0),day=t=>new Date(t).toISOString().slice(0,10)
"""+train+'function fit(games,anchor,soccer=false){'+tune+"""
 return model
}
const data=JSON.parse(require('fs').readFileSync(0,'utf8')),out=[]
for(const league of ['NFL','NBA']){
 const rows=data.filter(g=>g.l===league).map(g=>({...g,t:Date.parse(g.date+'T18:00Z')})).sort((a,b)=>a.t-b.t)
 for(const t of new Set(rows.map(g=>g.t))){
  const hist=rows.filter(g=>g.t<t&&g.t>=t-120*D)
  if(hist.filter(g=>g.t>=t-35*D).length<20)continue
  const predict=fit(hist,t)
  for(const g of rows.filter(g=>g.t===t)){
   const f=predict({h:g.h,a:g.a,neutral:g.neutral})
   out.push({...g,p:f.p,margin:f.y-f.x,tot:f.y+f.x})
  }
 }
}
console.log(JSON.stringify(out))"""
result=json.loads(subprocess.check_output(['node','-e',js],input=json.dumps(rows).encode()))
def decimal(x):return np.where(x>0,1+x/100,1-100/x)
def report(d,pnl):
 if not len(d):return
 z=pd.DataFrame(dict(week=pd.to_datetime(d.date).dt.to_period('W'),profit=pnl)).groupby('week').profit.agg(['sum','size']).values
 a=np.random.default_rng(42).choice(len(z),(5000,len(z)))
 print('N, ROI %, weekly 95% interval',len(d),round(pnl.mean()*100,2),np.round(np.quantile(z[a,0].sum(1)/z[a,1].sum(1),[.025,.975])*100,2))
for league in ['NFL','NBA']:
 ratings={};last={};pred={};nfl=league=='NFL'
 for dt,batch in pd.DataFrame([r for r in rows if r['l']==league]).groupby('date'):
  changes=collections.Counter()
  for g in batch.itertuples():
   for team in (g.h,g.a):
    if last.get(team)!=g.year:ratings[team]=ratings.get(team,0)*.65;last[team]=g.year
   adv=0 if g.neutral else (48 if nfl else 65)
   p=1/(1+10**(-(ratings[g.h]-ratings[g.a]+adv)/400))
   pred[dt,g.h,g.a]=p
   delta=(32 if nfl else 18)*((1 if g.y>g.x else 0 if g.y<g.x else .5)-p)
   changes[g.h]+=delta;changes[g.a]-=delta
  for t,v in changes.items():ratings[t]+=v
 for snapshot in (['archive'] if nfl else ['close','open']):
  d=pd.DataFrame([r for r in result if r['l']==league]);print(league,snapshot)
  if snapshot=='open':d[['hm','am']]=pd.DataFrame(d.op.tolist(),index=d.index)
  d=d[(d.hm.abs()>=100)&(d.am.abs()>=100)&(d.x!=d.y)].copy()
  h,b=decimal(d.hm),decimal(d.am);m=b/(b+h);y=(d.y>d.x).astype(int)
  elo=np.array([pred[g.date,g.h,g.a] for g in d.itertuples()])
  for name,p in [('market',m),('model',d.p),('elo',elo),('blend',.8*m+.2*d.p),('mix',.5*(d.p+elo))]:
   print(name,len(d),'Brier',round(((p-y)**2).mean(),5),'correct',round(((p>.5)==y).mean(),4))
   if name=='market':continue
   use=np.maximum(p*h,(1-p)*b)>=1.03
   pnl=np.where(p*h>(1-p)*b,h*y,b*(1-y))-1
   report(d[use],pnl[use])
   if name=='model':print(pd.DataFrame(dict(year=d.year[use],profit=pnl[use])).groupby('year').profit.agg(['size','mean']))
  if nfl:
   for name,obs,model,book,up,down in [('spread',d.y-d.x,d.margin,d.line,d.ho,d.ao),('total',d.y+d.x,d.tot,d.total,d.over,d.under)]:
    keep=book.notna()&(up.abs()>=100)&(down.abs()>=100)&((model-book).abs()>1e-8)
    print(name,'model and market MAE',(obs[keep]-model[keep]).abs().mean(),(obs[keep]-book[keep]).abs().mean())
    profit=np.where(obs==book,0,np.where((model-book)*(obs-book)>0,np.where(model>book,decimal(up),decimal(down))-1,-1))
    report(d[keep],profit[keep])
