"""Offline QG30 timing audit, Python 3.11+ and DuckDB.
python research/qg30.py march.parquet
SmartStake MLB Lineup Reactions, CC BY 4.0, mon=2026-03/part-000.parquet
https://huggingface.co/datasets/SmartStake/mlb-lineup-reactions
Only published tick times. No inference about receipt, fills or outcomes.
"""
from collections import defaultdict
from itertools import combinations
import hashlib
import json
import sys

DIGEST = "5243c5ff693964ade65d639ec9236ed299e9305f69449ad6b50d47c7c6a1d46a"
BOOKS = "draftkings caesars fanduel fanatics betmgm betonline pinnacle bet365 betrivers bookmaker".split()


def snapshots(db):
    # Rank before discarding suspensions. Never resurrect an earlier active price.
    return db.execute("""
    WITH raw AS (
      SELECT event_id,game_id,player_id,market,line,book,engine,side,
             epoch_us(ts)-epoch_us(tweet_ts) AS age_us,odds,is_alt,is_suspended
      FROM ticks WHERE book IN (SELECT unnest(?)) AND side IN ('over','under')
        AND event_id<>'' AND game_id<>'' AND player_id IS NOT NULL AND isfinite(line)
        AND ts<=tweet_ts+INTERVAL 30 SECOND
    ), chosen AS (
      SELECT *,age_us>0 AS after_post FROM raw
      QUALIFY dense_rank() OVER (
        PARTITION BY event_id,game_id,player_id,market,line,book,side,(age_us>0)
        ORDER BY age_us DESC)=1
    ), pairs AS (
      SELECT event_id,game_id,player_id,market,line,book,after_post,
             min(engine) AS eng,min(age_us) AS earliest,max(age_us) AS latest
      FROM chosen GROUP BY event_id,game_id,player_id,market,line,book,after_post
      HAVING count(DISTINCT side)=2 AND count(DISTINCT (side,odds))=2
        AND count(DISTINCT engine)=1
        AND bool_and(coalesce(engine<>'' AND isfinite(odds) AND odds>1.02
                              AND NOT is_alt AND NOT is_suspended,false))
    )
    SELECT event_id,game_id,player_id,market,line,book,eng,earliest,latest,after_post
    FROM pairs
    """,[BOOKS]).fetchall()


def classify(items):
    before,after={},set()
    for book,engine,lo,hi,later in items:
        if later:
            after.add((book,engine))
        else:
            before[book,engine]=(lo,hi)
    paired=len({e for b,e in before})>=3
    fresh=[k for k,(lo,hi) in before.items() if lo>=-60000000]
    sync=renewed=False
    for group in combinations(fresh,3):
        if len({e for b,e in group})!=3:
            continue
        if max(before[k][1] for k in group)-min(before[k][0] for k in group)>30000000:
            continue
        sync=True
        if after.issuperset(group):
            renewed=True
            break
    return paired,sync,renewed


def run(path):
    import duckdb
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=DIGEST:
            raise ValueError('Unexpected partition')
    db=duckdb.connect()
    db.read_parquet(path).create_view('ticks')
    posts=db.execute('select count(distinct event_id) from ticks').fetchone()[0]
    markets=db.execute('select distinct market from ticks order by market').fetchall()
    groups=defaultdict(list)
    for *key,book,engine,lo,hi,later in snapshots(db):
        groups[tuple(key)].append((book,engine,lo,hi,later))
    report={}
    for (market,) in markets:
        matches=[[],[],[]]
        for key,items in groups.items():
            if key[3]!=market:
                continue
            for i,passed in enumerate(classify(items)):
                if passed:
                    matches[i].append(key)
        report[market]={'posts':posts}
        for label,keys in zip(('paired','sync','renewed'),matches):
            report[market][label]=dict(posts=len({k[0] for k in keys}),
                                       games=len({k[1] for k in keys}),contracts=len(keys))
    return report


if __name__=='__main__':
    print(json.dumps(run(sys.argv[1]),sort_keys=True))
