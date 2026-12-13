"""QG-13. Run python research/movement.py sample.zip (Python 3.11+).
Free input: https://www.kaggle.com/datasets/archangel0x01/basketball-nba-sample
Only counts publication events. No evidence of availability or execution.
"""
import csv, hashlib, io, math, sys, zipfile
from collections import Counter
from datetime import datetime, timezone

def epoch(s):
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        raise ValueError("Missing timezone")
    return t.timestamp()

def coverage(matches, odds):
    starts, counts = {}, Counter()
    for r in matches:
        key = r['match_id']
        if not key or key in starts:
            raise ValueError("Duplicate or missing match")
        starts[key] = epoch(r['tipoff_utc'])
    end = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
    groups = {i: {m:set() for m in (60,15,5,'before15')} for i,t in starts.items() if t < end}
    for r in odds:
        i = r['match_id']
        if i not in starts:
            raise ValueError("Unmatched odds")
        if i not in groups:
            continue
        counts['rows'] += 1
        name = r['bookmaker'].strip().casefold()
        if r['phase'] != 'prematch':
            counts['otherPhase'] += 1
            continue
        try:
            prices = [float(r[k]) for k in ('home_odds','away_odds')]
            lead = starts[i] - epoch(r['quote_time_utc'])
            if not name or not all(math.isfinite(x) and x>1 for x in prices):
                raise ValueError()
        except (ValueError,TypeError):
            counts['invalid'] += 1
            continue
        counts['paired'] += 1
        # Entire 60-second bucket must precede cutoff. No forward filling.
        for m in (60,15,5):
            if lead == (m+1)*60:
                groups[i][m].add(name)
        if lead >= 960:
            groups[i]['before15'].add(name)
    print('games',len(groups),'later excluded',len(starts)-len(groups),dict(counts))
    for m in (60,15,5,'before15'):
        print(m,'games by name count (3 means 3+)',dict(Counter(min(3,len(g[m])) for g in groups.values())))
    return groups

if __name__ == '__main__':
    with open(sys.argv[1],'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest() != 'd06359f27102b9d7e972df2b734df469b51aec5372c15ad6f04431310bf18079':
            raise ValueError('Unregistered sample')
        with zipfile.ZipFile(f) as z:
            def read(name):
                with z.open(name+'.csv') as raw:
                    yield from csv.DictReader(io.TextIOWrapper(raw,encoding='utf-8-sig'))
            coverage(read('matches'),read('odds_moneyline'))
