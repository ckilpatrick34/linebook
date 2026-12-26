"""Download free ESPN NBA scoreboards and per-game odds into a local cache (not committed).

Usage: python research/nba/fetch.py [--cache DIR] [--from-month 202010] [--to-month 202612]

Sources (public, no key):
  scoreboard: https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?limit=1000&dates=YYYYMM
  odds:       https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{id}/competitions/{cid}/odds?limit=100

Raw odds responses are compacted to the fields used by build_dataset.py (provider, moneyline
open/close/current, spread open/close/current, total). Nothing here needs or reads an API key.
"""
import argparse, concurrent.futures as cf, json, os, sys, time, urllib.request
from pathlib import Path

SB = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?limit=1000&dates={}'
ODDS = 'https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{}/competitions/{}/odds?limit=100'


def get(url, tries=4):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            return json.load(urllib.request.urlopen(req, timeout=30))
        except Exception as ex:  # network hiccup: back off and retry
            err = ex
            time.sleep(1 + 2 * i)
    return {'_err': str(err)}


def months(a, b):
    y, m = int(a[:4]), int(a[4:])
    while (y, m) <= (int(b[:4]), int(b[4:])):
        yield f'{y}{m:02d}'
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def side(s):
    if not s:
        return None
    out = {'moneyLine': s.get('moneyLine')}
    for k in ('open', 'close', 'current'):
        v = s.get(k)
        if v:
            out[k] = {'ml': (v.get('moneyLine') or {}).get('american'),
                      'spread': (v.get('pointSpread') or {}).get('american'),
                      'spreadOdds': (v.get('spread') or {}).get('american')}
    return out


def compact(o):
    if '_err' in o:
        return o
    return {'count': o.get('count'), 'items': [
        {'provider': {'id': (it.get('provider') or {}).get('id'), 'name': (it.get('provider') or {}).get('name')},
         'details': it.get('details'), 'spread': it.get('spread'), 'overUnder': it.get('overUnder'),
         'away': side(it.get('awayTeamOdds')), 'home': side(it.get('homeTeamOdds'))}
        for it in o.get('items', [])]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', default=str(Path.home() / '.cache' / 'linebook-nba'))
    ap.add_argument('--from-month', default='202010')
    ap.add_argument('--to-month', default=time.strftime('%Y%m'))
    ap.add_argument('--refresh-scoreboards', action='store_true', help='re-download monthly scoreboards')
    a = ap.parse_args()
    cache = Path(a.cache)
    (cache / 'sb').mkdir(parents=True, exist_ok=True)
    (cache / 'odds').mkdir(parents=True, exist_ok=True)
    games = {}
    for ym in months(a.from_month, a.to_month):
        p = cache / 'sb' / f'{ym}.json'
        if a.refresh_scoreboards or not p.exists() or ym == time.strftime('%Y%m'):
            d = get(SB.format(ym))
            if '_err' in d:
                sys.exit(f'scoreboard {ym} failed: {d["_err"]}')
            p.write_text(json.dumps(d))
        for e in json.loads(p.read_text()).get('events', []):
            c = e['competitions'][0]
            if e['season'].get('slug') == 'preseason' or not c['status']['type'].get('completed'):
                continue
            games[e['id']] = c['id']
    print('completed non-preseason games:', len(games))

    def job(gid):
        p = cache / 'odds' / f'{gid}.json'
        if p.exists():
            try:
                if '_err' not in json.loads(p.read_text()):
                    return 0
            except Exception:
                pass
        p.write_text(json.dumps(compact(get(ODDS.format(gid, games[gid])))))
        return 1

    with cf.ThreadPoolExecutor(10) as ex:
        fetched = sum(ex.map(job, sorted(games)))
    bad = sum('_err' in json.loads((cache / 'odds' / f'{g}.json').read_text()) for g in games)
    print('odds fetched now:', fetched, 'odds files with errors:', bad)


if __name__ == '__main__':
    main()
