"""Download ESPN NBA box scores (player minutes and stats) into a local cache (not committed).

Usage: python research/nba/fetch_boxscores.py [--cache /workspace/nba-data/box] [--workers 4]

Source (public, no key): https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={id}
Each response is compacted to the per-player fields the ratings need. Box scores are post-game data:
they are only ever used for games on CT days strictly before the day being predicted (ratings.py).
"""
import argparse, concurrent.futures as cf, csv, json, sys, time, urllib.request
from pathlib import Path

URL = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={}'
DATA = Path(__file__).parent / 'data' / 'nba_games.csv'


def get(url, tries=4):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            return json.load(urllib.request.urlopen(req, timeout=30))
        except Exception as ex:
            err = ex
            time.sleep(2 + 3 * i)
    return {'_err': str(err)}


def to_int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def parse_minutes(x):
    if x in (None, '', '--'):
        return 0.0
    if ':' in str(x):
        m, s = str(x).split(':', 1)
        return int(m) + int(s) / 60
    try:
        return float(x)
    except ValueError:
        return 0.0


def compact(d):
    """Keep team id, and per player: id, name, starter, didNotPlay, reason, minutes and box stats."""
    if '_err' in d:
        return d
    out = []
    for t in (d.get('boxscore') or {}).get('players') or []:
        team = t.get('team') or {}
        rows = []
        for st in t.get('statistics') or []:
            keys = st.get('keys') or []
            for a in st.get('athletes') or []:
                s = dict(zip(keys, a.get('stats') or []))
                fg = (s.get('fieldGoalsMade-fieldGoalsAttempted') or '0-0').split('-')
                tp = (s.get('threePointFieldGoalsMade-threePointFieldGoalsAttempted') or '0-0').split('-')
                ft = (s.get('freeThrowsMade-freeThrowsAttempted') or '0-0').split('-')
                ath = a.get('athlete') or {}
                rows.append({'id': str(ath.get('id')), 'name': ath.get('displayName'), 'starter': bool(a.get('starter')),
                             'dnp': bool(a.get('didNotPlay')), 'reason': a.get('reason'),
                             'min': parse_minutes(s.get('minutes')), 'pts': to_int(s.get('points')) or 0,
                             'fgm': to_int(fg[0]) or 0, 'fga': to_int(fg[-1]) or 0, 'tpm': to_int(tp[0]) or 0,
                             'ftm': to_int(ft[0]) or 0, 'fta': to_int(ft[-1]) or 0,
                             'oreb': to_int(s.get('offensiveRebounds')) or 0, 'dreb': to_int(s.get('defensiveRebounds')) or 0,
                             'ast': to_int(s.get('assists')) or 0, 'stl': to_int(s.get('steals')) or 0,
                             'blk': to_int(s.get('blocks')) or 0, 'tov': to_int(s.get('turnovers')) or 0,
                             'pf': to_int(s.get('fouls')) or 0, 'pm': to_int(s.get('plusMinus'))})
        out.append({'team_id': str(team.get('id')), 'abbr': team.get('abbreviation'), 'players': rows})
    return {'teams': out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', default='/workspace/nba-data/box')
    ap.add_argument('--workers', type=int, default=4)
    a = ap.parse_args()
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)
    ids = [r['game_id'] for r in csv.DictReader(open(DATA))]

    def job(gid):
        p = cache / f'{gid}.json'
        if p.exists():
            try:
                if '_err' not in json.loads(p.read_text()):
                    return 0
            except Exception:
                pass
        p.write_text(json.dumps(compact(get(URL.format(gid)))))
        time.sleep(0.15)
        return 1

    done = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, n in enumerate(ex.map(job, ids)):
            done += n
            if i % 500 == 0:
                print(i, 'of', len(ids), 'fetched now', done, flush=True)
    bad = [g for g in ids if '_err' in json.loads((cache / f'{g}.json').read_text())]
    empty = [g for g in ids if g not in bad and not json.loads((cache / f'{g}.json').read_text()).get('teams')]
    print('games', len(ids), 'fetched now', done, 'errors', len(bad), 'empty', len(empty), flush=True)


if __name__ == '__main__':
    sys.exit(main())
