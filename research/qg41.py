"""QG-41. Run from QG-39 directory with QG-40 JSON path as sole argument.
SmartStake CFB Mainlines CC BY 4.0, same source and transformations as QG-39.
https://huggingface.co/datasets/SmartStake/cfb-mainlines/tree/1e72f5fd4804a0fa086162d0ddf99a40ab3e6c7a
Side A only. No assertion about team orientation, fills or outcomes.
Run python -m doctest research/qg41.py from repo root.
"""
import hashlib
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from qg29 import BOOKS, pairs
from qg39 import DIGEST

MAP = 'd0be7be664317a745204e4020018343510a2bc05e63c342c5cc1bce2285e2d34'


def screen(rows, t):
    """
    >>> a = ('pinnacle','A',0,None,3.,False)
    >>> b = ('pinnacle','B',0,500000,1.5,False)
    >>> screen([a,b,a,('pinnacle','A',1,None,2.,False)],0)
    {'pinnacle': (0.3333333333333333, 0)}
    >>> screen([a,b,('pinnacle','A',0,None,2.,False)],0)
    {}
    >>> screen([a,b,('pinnacle','A',1,None,None,True)],1)
    {}
    >>> screen([a],0)
    {}
    >>> screen([],0)
    {}
    """
    times = pairs(rows, t)
    prices = {}
    for book, side, start, _, price, _ in rows:
        if book in times and side in ('A','B') and start <= t:
            key = book, side
            if key not in prices or start > prices[key][0]:
                prices[key] = start, price
    result = {}
    for book in sorted(times):
        a, b = (prices[book,s][1] for s in 'AB')
        result[book] = b/(a+b), t-min(times[book])
    return result


def shifts(values):
    """
    >>> shifts([.25,.5,.75])
    (0.5, None)
    >>> shifts([.25,.5,.5,.75])
    (0.5, 0.0)
    """
    center = statistics.median(values)
    worst = max(abs(statistics.median(values[:i]+values[i+1:])-center)
                for i in range(len(values))) if len(values)>3 else None
    return center, worst


def main(mapping):
    import duckdb
    raw = Path(mapping).read_bytes()
    if hashlib.sha256(raw).hexdigest() != MAP:
        raise ValueError('QG-40 map mismatch')
    games = {k:v for k,v in json.loads(raw).items() if v['carried'] and v['status']=='matched'}
    if len(games)!=496 or len({v['event'] for v in games.values()})!=496:
        raise ValueError('Candidate mismatch')
    paths = sorted(p for m in ('09','10') for p in Path('.').glob(f'kick_day=2026-{m}-*/data.parquet'))
    digest = hashlib.sha256()
    for path in paths:
        with path.open('rb') as f:
            digest.update(hashlib.file_digest(f,'sha256').hexdigest().encode())
    if digest.hexdigest()!=DIGEST:
        raise ValueError('QG-39 source mismatch')
    db = duckdb.connect(config={'threads':2,'memory_limit':'700MB'})
    results = {}
    for path in paths:
        grouped = defaultdict(list)
        for key,t,*row in db.execute("""
            SELECT matchKey,start_ms-900000,book,side,ts,ts_last,eff,del
            FROM read_parquet(?) WHERE market='Moneyline' AND line=0 AND contract=''
            AND ts<=start_ms-900000
        """,[str(path)]).fetchall():
            if key in games and row[0] in BOOKS:
                grouped[key,t].append(row)
        for (key,t), rows in grouped.items():
            quotes = screen(rows,t)
            p, drop = shifts([x for x,_ in quotes.values()])
            young = [x for x,age in quotes.values() if age<=300000]
            if key in results or len(quotes)<3 or (len(young)>=3)!=games[key]['five']:
                raise ValueError('QG-40 reconciliation failure')
            results[key] = (len(young),abs(statistics.median(young)-p) if len(young)>=3 else None,drop)
    if results.keys()!=games.keys():
        raise ValueError('Missing fixtures')
    for month in ('2026-09','2026-10','all'):
        rows = [r for k,r in results.items() if month=='all' or games[k]['month']==month]
        print(month,len(rows),sorted(Counter(r[0] for r in rows).items()))
        for i,label in enumerate(('age','omit'),1):
            d = sorted(r[i] for r in rows if r[i] is not None)
            print(label,len(d),statistics.median(d),d[math.ceil(.95*len(d))-1],max(d),sum(x>.02 for x in d))


if __name__=='__main__':
    main(sys.argv[1])
