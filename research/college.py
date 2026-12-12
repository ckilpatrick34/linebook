"""Season-forward college evaluation. Run with Python 3.12 and numpy."""
import datetime as dt, json, os, urllib.request, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import numpy as np

def get(url):
    for delay in (0,1,3):
        time.sleep(delay)
        try:
            with urllib.request.urlopen(url,timeout=12) as r:
                return json.load(r)
        except Exception:
            if delay==3: raise

def report(*a):
    print(*a,flush=True)
    if 'GITHUB_STEP_SUMMARY' in os.environ:
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f: print(*a,file=f,end='\n\n')

def sigmoid(x): return 1/(1+np.exp(-np.clip(x,-25,25)))

def replay(league):
    fb=league=='college-football'
    sport='football' if fb else 'basketball'
    base=f'https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard'
    def day(d):
        out=[]
        for e in get(f'{base}?dates={d:%Y%m%d}&groups={80 if fb else 50}&limit=400')['events']:
            c=e['competitions'][0]
            if not c['status']['type']['completed']: continue
            h,a=sorted(c['competitors'],key=lambda t:t['homeAway']=='away')
            m=int(h['score'])-int(a['score'])
            if m: out.append((e['id'],h['id'],a['id'],int(not c.get('neutralSite')),m))
        return out
    ratings=defaultdict(lambda:np.zeros(4))
    seen=set()
    for season in (2024,2025):
        start=dt.date(season,8 if fb else 11,1)
        end=dt.date(season+1,2 if fb else 5,1)
        dates=[start+dt.timedelta(days=j) for j in range((end-start).days)]
        for v in ratings.values(): v*=np.array([.65,.85,.55,.7])
        last={}; rows=[]
        with ThreadPoolExecutor(5) as pool:
            for d,games in zip(dates,pool.map(day,dates)):
                changes=[]
                for eid,h,a,home,m in games:
                    if eid in seen: continue
                    seen.add(eid)
                    diff=ratings[h]-ratings[a]
                    p=sigmoid((diff+home*60)*np.log(10)/400)
                    rest=lambda t:min(14 if fb else 6,(d-last[t]).days) if t in last else (7 if fb else 4)
                    rows.append([home,*diff/100,(rest(h)-rest(a))/3,p[0],int(m>0)])
                    scale=min(2.5,np.log1p(abs(m))/2)
                    delta=(int(m>0)-p)*[24,32*scale,75*scale,45]
                    changes.append((h,a,delta))
                for h,a,delta in changes:
                    ratings[h]+=delta; ratings[a]-=delta; last[h]=last[a]=d
        z=np.array(rows); X=z[:,:-2]; y=z[:,-1]
        assert len(y)>(500 if fb else 3000)
        if season==2024:
            beta=np.zeros(X.shape[1]); reg=10*np.eye(len(beta))
            for _ in range(15):
                p=sigmoid(X@beta)
                beta+=np.linalg.solve((X.T*(p*(1-p)))@X+reg,X.T@(y-p)-reg@beta)
            report(league,'training',len(y),'weights',beta.round(5).tolist())
        else:
            for name,p in [('base',z[:,-2]),('stack',sigmoid(X@beta))]:
                report(league,name,len(y),'accuracy',round(np.mean((p>.5)==y),5),'Brier',round(np.mean((p-y)**2),6))

for league in ['college-football','mens-college-basketball','womens-college-basketball']:
    replay(league)
