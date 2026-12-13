"""College football scan audit only. Python 3.11+.
python research/qg19.py week8.json scans.csv
https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?limit=400&dates=2026&seasontype=2&week=8&groups=80
https://theoddsgap.com/api/odds-export.csv?sport=americanfootball_ncaaf
No scores, closing summaries, stitching scans or verified fills.
"""
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

BOOKS = {'draftkings','fanduel','betmgm','caesars','betrivers','bet365','pinnacle'}
EAST = ZoneInfo('America/New_York')
MINUTE = timedelta(minutes=1)


def stamp(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError('Unknown time zone')
    return t.astimezone(timezone.utc)


def key(home, away, start):
    names = [re.sub('[^a-z0-9]', '', s.casefold()) for s in (home, away)]
    if not all(names) or names[0] == names[1]:
        raise ValueError('Unusable teams')
    return (*names, stamp(start))


def schedule(events):
    games = {}
    for e in events:
        c, = e['competitions']
        teams = {x['homeAway']:x['team']['displayName'] for x in c['competitors']}
        k = key(teams['home'], teams['away'], e['date'])
        if not '2026-10-19' <= k[2].astimezone(EAST).date().isoformat() <= '2026-10-25':
            raise ValueError('Unexpected schedule week')
        if k in games or e['id'] in games.values() or len(c['competitors']) != 2:
            raise ValueError('Ambiguous event')
        games[k] = e['id']
    if not games:
        raise ValueError('Missing schedule')
    return games


def collect(rows):
    identities = defaultdict(dict)
    scans = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(set))))
    for r in rows:
        if r['market'] != 'ml' or r['sport'] != 'americanfootball_ncaaf':
            continue
        gid = r['game_id'].strip()
        if not gid:
            raise ValueError('Missing ID')
        k = key(r['home'], r['away'], r['commence_time'])
        t = stamp(r['snapshot_ts'])
        identities[gid][k] = min(t, identities[gid].get(k, t))
        if t >= k[2]:
            continue
        scan = scans[gid, k][t]
        book = r['book'].strip().casefold()
        if book not in BOOKS:
            continue
        try:
            price = int(r['american_odds'])
        except ValueError:
            price = 0
        scan[book][r['side']].add(price if abs(price)>=100 and not r['line'].strip() else None)
    return identities, scans


def paired(scan):
    return {b for b, sides in scan.items() if set(sides)=={'home','away'}
            and all(len(v)==1 and None not in v for v in sides.values())}


def screen(start, scans):
    cutoff = start - 15*MINUTE
    times = sorted(t for t in scans if t <= cutoff)
    if not times:
        return {'reason':'no prior scan'}
    eligible = [t for t in times if len(paired(scans[t])) >= 3]
    latest = times[-1]
    age = (cutoff-latest).total_seconds()
    record = dict(age=age, latest=len(paired(scans[latest])), earlier=bool(eligible))
    if age > 60:
        return dict(record, reason='no scan in minute')
    if not eligible or cutoff-eligible[-1] > MINUTE:
        return dict(record, reason='too few pairs')
    t = eligible[-1]
    shared = paired(scans[t]) & paired(scans.get(cutoff+timedelta(seconds=30), {}))
    return dict(record, reason='scan proxy', common_at_recheck=len(shared))


def audit(games, identities, scans):
    for k, event in games.items():
        cutoff = k[2] - 15*MINUTE
        reverse = defaultdict(list)
        for i, keys in identities.items():
            for candidate, first in keys.items():
                if first <= cutoff:
                    reverse[candidate].append(i)
        ids = reverse.get(k, [])
        if not ids:
            yield event, {'reason':'start mismatch' if any(j[:2]==k[:2] for j in reverse) else 'name or game missing'}
        elif len(ids)!=1 or sum(t <= cutoff for t in identities[ids[0]].values()) != 1:
            yield event, {'reason':'ambiguous ID or changed start'}
        else:
            yield event, screen(k[2], scans[ids[0], k])


if __name__ == '__main__':
    for filename, digest in zip(sys.argv[1:], [
        '8f831eb4c8e161224e8ebdc2af4b4993d139104b1ebb59f7fbb2f1c6fb549f7c',
        '735439fbe38e85d76e5a0e05224c9ad3299cd4c883be2385b4adb8a0419f7b94']):
        with open(filename, 'rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest()!=digest:
                raise ValueError('Input changed')
    with open(sys.argv[1]) as f:
        games = schedule(json.load(f)['events'])
    with open(sys.argv[2]) as f:
        result = dict(audit(games, *collect(csv.DictReader(f))))
    print(json.dumps(result, sort_keys=True))
    print(Counter(r['reason'] for r in result.values()))
    print('total, latest >=3, ever >=3, exact recheck >=1',
          len(result), sum(r.get('latest',0)>=3 for r in result.values()),
          sum(r.get('earlier',False) for r in result.values()),
          sum(r.get('common_at_recheck',0)>0 for r in result.values()))
