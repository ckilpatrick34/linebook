"""QG-40 schedule identity audit. No grades or execution claims.
SmartStake CFB Mainlines 2026 (CC BY 4.0), same partitions as qg39.py.
https://huggingface.co/datasets/SmartStake/cfb-mainlines
Run from the partition directory with Python 3.11+ and DuckDB:
python /path/to/qg40.py --schedule
python /path/to/qg40.py timing.json schedule.json > matches.json
Use the exact QG-39 output. Changes to schedule metadata require a new audit.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

SCHEDULE = 'e5189f3eb5068d6aa8eef4c4039e8f0b83205922fa8d08393b94779fa0a06854'
SUMMARY = '4c20d91d7c1c6dde9b26bce04d857705ace45cf4bf17e273c8a56270f7aa5e34'
IDENTITIES = '8c4bbede7080642a331aeba3d6991c8c03765c3d26bda98ce2d995bd05f9123c'
OUTPUT = 'd0be7be664317a745204e4020018343510a2bc05e63c342c5cc1bce2285e2d34'


def frozen(raw, digest):
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Frozen metadata mismatch')
    return json.loads(raw)


def project(data, week):
    # Only schedule fields can leave this function.
    events = data['events']
    if (data['season']['year'] != 2026 or data['season']['type'] != 2
            or data['week']['number'] != week or not 0 < len(events) < 400):
        raise ValueError('Invalid week')
    rows = []
    for event in events:
        game, = event['competitions']
        teams = {}
        for side in game['competitors']:
            names = [side['team'].get(k) for k in
                     ('location','displayName','shortDisplayName','abbreviation')]
            if not side['id']:
                raise ValueError('Missing team ID')
            teams[side['homeAway']] = [str(side['id']), *names]
        if len(game['competitors']) != 2 or set(teams) != {'home','away'}:
            raise ValueError('Unexpected teams')
        rows.append([event['id'],game['id'],game['date'],teams['home'],teams['away']])
    return rows


def week_rows(week):
    url = ('https://site.api.espn.com/apis/site/v2/sports/football/college-football/'
           f'scoreboard?limit=400&dates=2026&seasontype=2&week={week}&groups=80')
    data = json.loads(subprocess.check_output(['curl','-fsSL','--retry','2','--max-time','30',url]))
    return project(data,week)


def compact(rows):
    return json.dumps(rows,separators=(',',':')).encode()


def schedule_file():
    with ThreadPoolExecutor(3) as pool:
        rows = sum(pool.map(week_rows,range(1,11)),[])
    raw = compact(sorted(rows))
    frozen(raw,SCHEDULE)
    with open('schedule.json','xb') as output:
        output.write(raw)


if __name__ == '__main__' and sys.argv[1:] == ['--schedule']:
    schedule_file()
    sys.exit(0)


def norm(value):
    return re.sub('[^a-z0-9]', '', (value or '').casefold())


def identify(aliases, games, home, away, start):
    x, y = aliases[norm(home)], aliases[norm(away)]
    if not x or not y:
        return 'unknown name', None
    if len(x)!=1 or len(y)!=1 or x==y:
        return 'ambiguous name', None
    pair = next(iter(x)), next(iter(y))
    exact = [eid for ts,eid in games[pair] if ts==start]
    if len(exact)==1:
        return 'matched', exact[0]
    if exact:
        return 'duplicate schedule', None
    if any(ts==start for ts,_ in games[pair[::-1]]):
        return 'reversed', None
    return ('kickoff mismatch' if games[pair] else 'no fixture'), None


def match(schedule, identities, summary):
    aliases = defaultdict(set)
    games = defaultdict(list)
    events = set()
    for eid, cid, iso, home, away in schedule:
        dt = datetime.fromisoformat(iso)
        if not eid or not cid or eid in events or dt.tzinfo is None or home[0] == away[0]:
            raise ValueError('Invalid event identity or kickoff')
        events.add(eid)
        for team in (home, away):
            if not team[0]:
                raise ValueError('Missing team ID')
            for name in team[1:]:
                if norm(name):
                    aliases[norm(name)].add(team[0])
        games[home[0], away[0]].append((int(dt.timestamp()*1000),eid))
    if len(identities) != len(summary) or {r[0] for r in identities} != set(summary):
        raise ValueError('Unmatched input population')
    result = {}
    for key, h, a, t, versions in identities:
        row = summary[key]
        status, eid = ('unstable', None)
        if row['valid'] and versions == 1:
            status, eid = identify(aliases,games,h,a,t)
        result[key] = dict(status=status, event=eid, month=row['day'][:7],
                           carried=row['paired']>=3, five=row['five']>=3, strict=row['sync'])
    counts = Counter(r['event'] for r in result.values())
    for r in result.values():
        if r['event'] and counts[r['event']]>1:
            r.update(event=None,status='duplicate source')
    return result


if __name__ == '__main__':
    import duckdb
    summary = frozen(Path(sys.argv[1]).read_bytes().rstrip(b'\n'), SUMMARY)
    schedule = frozen(Path(sys.argv[2]).read_bytes(), SCHEDULE)
    paths = sorted(str(p) for m in ('09','10') for p in Path('.').glob(f'kick_day=2026-{m}-*/data.parquet'))
    rows = duckdb.connect(config={'threads':3}).execute("""
        SELECT matchKey,min(lower(home)),min(lower(away)),min(start_ms),
          count(distinct (lower(home),lower(away),start_ms))
        FROM read_parquet(?) GROUP BY matchKey ORDER BY matchKey
    """,[paths]).fetchall()
    result = match(schedule, frozen(compact(rows),IDENTITIES), summary)
    raw = json.dumps(result,sort_keys=True)+'\n'
    frozen(raw.encode(),OUTPUT)
    for month in ('2026-09','2026-10'):
        selected = [r for r in result.values() if r['month']==month]
        for field in (None,'carried','five','strict'):
            print(month,field,Counter(r['status'] for r in selected if not field or r[field]),file=sys.stderr)
    sys.stdout.write(raw)
