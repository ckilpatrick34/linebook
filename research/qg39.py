"""SmartStake CFB Mainlines (2026), CC BY 4.0, adapted to a timing audit.
https://huggingface.co/datasets/SmartStake/cfb-mainlines/tree/1e72f5fd4804a0fa086162d0ddf99a40ab3e6c7a
From the dataset directory run python /path/to/research/qg39.py > timing.json
Use all September and October kick_day=YYYY-MM-DD/data.parquet partitions.
No grades. Counts describe documented timestamps, not actual availability.
"""
import collections
import hashlib
import json
from pathlib import Path

from qg29 import BOOKS, audit, pairs

DIGEST = '2387fe116aabb9561148c3f6218f089c7bc368dfe7748737e756c5bfc53dee26'


def census(paths):
    import duckdb
    digest = hashlib.sha256()
    for path in paths:
        with path.open('rb') as file:
            digest.update(hashlib.file_digest(file, 'sha256').hexdigest().encode())
    if len(paths) != 37 or digest.hexdigest() != DIGEST:
        raise ValueError('Incomplete or changed QG-39 sample')
    db = duckdb.connect(config={'threads': 2, 'memory_limit': '700MB'})
    db.read_parquet([str(p) for p in paths], filename=True).create_view('ticks')
    games = db.execute("""
        SELECT matchKey, min(filename), min(start_ms), lower(min(home)), lower(min(away)),
               count(distinct (lower(home),lower(away),start_ms,filename)), count(*)
        FROM ticks GROUP BY matchKey
    """).fetchall()
    identities = collections.Counter((t,h,a) for _,_,t,h,a,_,_ in games)
    result = {}
    for path in paths:
        # Keep the whole game population even where no winner price exists.
        rows = collections.defaultdict(list)
        for key, *row in db.execute("""
            SELECT matchKey,book,side,ts,ts_last,eff,del FROM read_parquet(?)
            WHERE market='Moneyline' AND line=0 AND contract='' AND ts<=start_ms-870000
        """, [str(path)]).fetchall():
            if row[0] in BOOKS:
                rows[key].append(row)
        for key, filename, t, h, a, versions, count in games:
            if filename != str(path):
                continue
            valid = bool(key and h and a and h != a and t and versions == 1
                         and identities[t,h,a] == 1)
            data = rows[key] if valid else []
            cutoff = t - 900000
            stats = audit(data, cutoff)
            stats.update(day=path.parent.name.split('=')[1], valid=valid, rows=count,
                         five=sum(min(v) >= cutoff-300000 for v in pairs(data, cutoff).values()))
            result[key] = stats
    db.close()
    if len(result) != len(games):
        raise ValueError('Partition mismatch')
    return result


if __name__ == '__main__':
    files = sorted(path for month in ('09','10') for path in
                   Path('.').glob(f'kick_day=2026-{month}-*/data.parquet'))
    print(json.dumps(census(files), sort_keys=True))
