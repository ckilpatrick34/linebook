"""QG29. Python 3.11+, pip install duckdb. Run with 27.parquet 28.parquet 29.parquet.
SmartStake CFB Mainlines, CC BY 4.0, https://huggingface.co/datasets/SmartStake/cfb-mainlines
kick_day=2026-08-DD/data.parquet. No results, execution claims or interpolation.
"""
import collections, hashlib, itertools, json, math, sys

BOOKS=set("pinnacle bookmaker betonline draftkings fanduel caesars fanatics".split())
DIGEST="5bf5ee3dfa7ee64d7173b8c69ae036049ee01aa2c7dfb44bdd0da0d1b62a1afa"


def pairs(rows, cutoff):
    latest={}
    for book,side,t,end,price,deleted in rows:
        if book not in BOOKS or side not in ('A','B') or t>cutoff:
            continue
        # A run spanning the cutoff cannot establish any intermediate updates.
        seen=end if end is not None and t<=end<=cutoff else t
        valid=(deleted is False and price is not None and math.isfinite(price)
               and price>1 and (end is None or end>=t))
        value=(seen, price) if valid else None
        key=book,side
        if key not in latest or latest[key][0]<t:
            latest[key]=t,{value}
        elif latest[key][0]==t:
            latest[key][1].add(value)
    result={}
    for b in BOOKS:
        sides=[latest.get((b,s),(0,set()))[1] for s in 'AB']
        if all(len(v)==1 and None not in v for v in sides):
            result[b]=tuple(next(iter(v))[0] for v in sides)
    return result


def audit(rows, t):
    initial=pairs(rows,t)
    second=pairs(rows,t+30000)
    fresh={k:v for k,v in initial.items() if min(v)>=t-60000}
    synchronized=[trio for trio in itertools.combinations(fresh,3)
                  if max(max(fresh[b]) for b in trio)-min(min(fresh[b]) for b in trio)<=30000]
    refreshed={b for b in second if min(second[b])>t}
    return dict(paired=len(initial),fresh=len(fresh),sync=bool(synchronized),
                renewed=any(set(group)<=refreshed for group in synchronized))


def main(paths):
    import duckdb
    hashes=[]
    for p in paths:
        with open(p,'rb') as f:
            hashes.append(hashlib.file_digest(f,'sha256').hexdigest())
    if hashlib.sha256(''.join(hashes).encode()).hexdigest()!=DIGEST:
        raise ValueError('Unexpected files or order')
    db=duckdb.connect()
    db.read_parquet(paths).create_view('ticks')
    games=db.execute("""select matchKey, min(start_ms), count(distinct
      (lower(home),lower(away),start_ms)) from ticks group by matchKey order by matchKey""").fetchall()
    if any(not key or n!=1 for key,_,n in games):
        raise ValueError('Ambiguous frozen schedule. Do not omit affected games.')
    data=collections.defaultdict(list)
    for key,*r in db.execute("""select matchKey,book,side,ts,ts_last,eff,del from ticks
        where market='Moneyline' and line=0 and contract='' """).fetchall():
        data[key].append(r)
    result={key:audit(data[key],start-900000) for key,start,_ in games}
    print(json.dumps(result,sort_keys=True))


if __name__=='__main__':
    main(sys.argv[1:])
