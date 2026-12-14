"""Offline QG31. python research/qg31.py march.parquet april.parquet (DuckDB).
SmartStake MLB Lineup Reactions (CC BY 4.0), mon=2026-03 and mon=2026-04
https://huggingface.co/datasets/SmartStake/mlb-lineup-reactions
Post-relative ticks only. No grades or fills. Reported prices are decimal.
"""
from collections import Counter, defaultdict
from itertools import combinations
import hashlib
import json
import math
import sys
from qg30 import DIGEST, snapshots, classify

APRIL = 'da3a0bf675b824a33d31e126501c1144a904e4cca5cc371bcd7824bf3f8ec734'
MARKETS = ('bases','hits','hits + runs + rbis','rbis','runs','strikeouts')


def freeze(items):
    before = {(b,e):(lo,hi) for b,e,lo,hi,later in items
              if not later and -60000000 <= lo <= hi <= 0}
    candidates = set()
    for trio in combinations(before,3):
        if len({e for b,e in trio}) != 3:
            continue
        if max(before[k][1] for k in trio)-min(before[k][0] for k in trio) <= 30000000:
            candidates.update(trio)
    return min(candidates,key=lambda k:(-before[k][0],k),default=None)


def assess(engine,rows):
    latest = {}
    for side,t,eng,price,alt,suspended in rows:
        if side not in ('over','under') or t > 30000000:
            continue
        k = side,t>0
        if k not in latest or latest[k][0] < t:
            latest[k] = t,set()
        if latest[k][0] == t:
            latest[k][1].add((eng,price,alt,suspended))
    def read(side,later):
        values = latest.get((side,later),(None,set()))[1]
        if not values:
            return 'absent',None
        if len(values)!=1:
            return 'conflict',None
        eng,p,alt,flag = next(iter(values))
        if eng!=engine:
            return 'invalid',None
        if flag is True:
            return 'flagged',None
        if alt is not False or flag is not False or p is None or not math.isfinite(p) or p<=1.02:
            return 'invalid',None
        return 'valid',p
    old = [read(s,False) for s in ('over','under')]
    if any(state!='valid' for state,p in old):
        raise ValueError('Inconsistent decision pair')
    new = [read(s,True) for s in ('over','under')]
    states = [s for s,p in new]
    for reason in ('conflict','flagged','invalid'):
        if reason in states:
            return reason,[]
    if 'absent' in states:
        return ('silent' if states.count('absent')==2 else 'partial'),[]
    return 'paired',[(a,b,min(a,b)) for (_,a),(_,b) in zip(old,new)]


def run(path,digest):
    import duckdb
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
            raise ValueError('Unexpected input')
    db = duckdb.connect()
    db.read_parquet(path).create_view('ticks')
    groups = defaultdict(list)
    for *key,b,e,lo,hi,later in snapshots(db):
        groups[tuple(key)].append((b,e,lo,hi,later))
    locks = {}
    for key,items in groups.items():
        pick = freeze(items)
        if pick:
            locks[(*key,pick[0])] = pick[1]
    db.execute('create temp table locked as select event_id,game_id,player_id,market,line,book from ticks limit 0')
    if locks:
        db.executemany('insert into locked values (?,?,?,?,?,?)',sorted(locks))
    legs = defaultdict(list)
    for *key,s,t,e,p,a,h in db.execute("""
        select event_id,game_id,player_id,market,line,book,side,
               epoch_us(ts)-epoch_us(tweet_ts),engine,odds,is_alt,is_suspended
        from ticks join locked using(event_id,game_id,player_id,market,line,book)
        where ts<=tweet_ts+interval 30 second
    """).fetchall():
        legs[tuple(key)].append((s,t,e,p,a,h))
    report = {}
    for market in MARKETS:
        count = Counter()
        posts,games = set(),set()
        for key,engine in sorted(locks.items()):
            if key[3]!=market:
                continue
            posts.add(key[0])
            games.add(key[1])
            count['contracts']+=1
            count['trio']+=int(classify(groups[key[:-1]])[2])
            reason,prices = assess(engine,legs[key])
            count[reason]+=1
            for a,b,worse in prices:
                count['lower' if worse<a else 'same' if b==a else 'higher']+=1
        report[market]=dict(count,posts=len(posts),games=len(games))
    n,posts,first,last = db.execute('select count(*),count(distinct event_id),min(tweet_ts),max(tweet_ts) from ticks').fetchone()
    return dict(rows=n,posts=posts,first=str(first),last=str(last),markets=report,
                lock_hash=hashlib.sha256(json.dumps(sorted(locks.items())).encode()).hexdigest())


if __name__=='__main__':
    if len(sys.argv)!=3:
        raise SystemExit('Expected March and April files')
    print(json.dumps([run(sys.argv[1],DIGEST),run(sys.argv[2],APRIL)],sort_keys=True))
