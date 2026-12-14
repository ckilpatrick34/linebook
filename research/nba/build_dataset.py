"""Build the compact NBA games + closing-line table from the ESPN cache written by fetch.py.

Usage: python research/nba/build_dataset.py [--cache DIR] [--out research/nba/data/nba_games.csv]

Output columns (one row per completed NBA game between two real NBA teams):
  game_id, season (e.g. 2021-22), season_end, season_type (regular/playin/post), tip_utc,
  ct_date (America/Chicago calendar day, the Linebook "day"), et_date (US/Eastern day),
  home_id, away_id, home, away, home_score, away_score, neutral, cup_final,
  close_home_ml, close_away_ml, close_home_spread, close_total, close_book, close_field,
  open_home_ml, open_away_ml, dk_home_ml, dk_away_ml, consensus_home_ml, consensus_away_ml

Close selection (first available, both sides valid American moneylines with |ml| >= 100):
  1. DraftKings  provider "close" label      (provider id 40 before 2025-26, 100 after)
  2. ESPN BET    provider "close" label      (provider id 58)
  3. DraftKings  "current" (seasons before ESPN stored open/close labels)
  4. ESPN        "consensus" "current"       (provider id 1004)
  5. ESPN BET    "current"
Quality rule: a chosen pair whose overround (sum of raw implied probabilities - 1) is below
0.015 is treated as corrupt and replaced by the next candidate in the same order. This catches
four 2022 Finals games where ESPN's DraftKings "current" pair sums to < 1 (e.g. -140/+145)
while SBR and ESPN consensus show about -165/+140.

Spread: the home spread from the same book/field as the moneyline. Some ESPN BET "close"
spread fields hold the spread price (e.g. -110) instead of the line; if |spread| > 40 the
same book's "current" spread is used, and the row is left blank if that is also invalid.
Live-odds providers (names containing "Live") and model providers (accuscore, numberfire,
teamrankings, betegy) are never used.
"""
import argparse, csv, json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

CT, ET = ZoneInfo('America/Chicago'), ZoneInfo('America/New_York')
NBA = {'ATL', 'BKN', 'BOS', 'CHA', 'CHI', 'CLE', 'DAL', 'DEN', 'DET', 'GS', 'HOU', 'IND', 'LAC', 'LAL',
       'MEM', 'MIA', 'MIL', 'MIN', 'NO', 'NY', 'OKC', 'ORL', 'PHI', 'PHX', 'POR', 'SA', 'SAC', 'TOR', 'UTAH', 'WSH'}
TYPES = {'regular-season': 'regular', 'play-in-season': 'playin', 'post-season': 'post'}
FIELDS = ['game_id', 'season', 'season_end', 'season_type', 'tip_utc', 'ct_date', 'et_date', 'home_id', 'away_id',
          'home', 'away', 'home_score', 'away_score', 'neutral', 'cup_final', 'close_home_ml', 'close_away_ml',
          'close_home_spread', 'close_total', 'close_book', 'close_field', 'open_home_ml', 'open_away_ml',
          'dk_home_ml', 'dk_away_ml', 'consensus_home_ml', 'consensus_away_ml']


def ml(v):
    if v in (None, '', 'OFF', 'EVEN'):
        return 100 if v == 'EVEN' else None
    try:
        v = int(str(v).replace('+', ''))
    except ValueError:
        return None
    return v if abs(v) >= 100 else None


def num(v):
    if v in (None, '', 'pk', 'PK', 'EVEN'):
        return 0.0 if v in ('pk', 'PK', 'EVEN') else None
    try:
        return float(str(v).replace('+', ''))
    except ValueError:
        return None


def quotes(item):
    """Return {field: dict(home_ml, away_ml, home_spread)} for open/close/current of one provider."""
    out = {}
    h, a = item.get('home') or {}, item.get('away') or {}
    for k in ('open', 'close', 'current'):
        hk, ak = h.get(k) or {}, a.get(k) or {}
        out[k] = {'home_ml': ml(hk.get('ml')), 'away_ml': ml(ak.get('ml')), 'home_spread': num(hk.get('spread'))}
    # Older records carry the moneyline only at the top level of each side.
    if out['current']['home_ml'] is None and out['current']['away_ml'] is None:
        out['current']['home_ml'], out['current']['away_ml'] = ml(h.get('moneyLine')), ml(a.get('moneyLine'))
    return out


def providers(odds):
    out = {}
    for it in (odds or {}).get('items', []):
        name = (it.get('provider') or {}).get('name') or ''
        if 'live' in name.lower():
            continue
        key = 'DraftKings' if name == 'DraftKings' else name
        # Keep the first record per provider name; duplicates with identical names are rare.
        out.setdefault(key, (quotes(it), it))
    return out


ORDER = [('DraftKings', 'close'), ('ESPN BET', 'close'), ('DraftKings', 'current'),
         ('consensus', 'current'), ('ESPN BET', 'current')]
MIN_OVERROUND = 0.015


def raw_implied(m):
    return 100 / (m + 100) if m > 0 else -m / (-m + 100)


def overround(q):
    return raw_implied(q['home_ml']) + raw_implied(q['away_ml']) - 1


def pick_close(prov):
    for book, field in ORDER:
        if book in prov:
            q = prov[book][0].get(field) or {}
            if q.get('home_ml') is not None and q['away_ml'] is not None and overround(q) >= MIN_OVERROUND:
                return book, field, q
    return None, None, None


def pick_spread(prov, book, field):
    if book not in prov:
        return None
    for f in (field, 'current'):
        v = prov[book][0][f]['home_spread']
        if v is not None and abs(v) <= 40:
            return v
    return None


def build(cache):
    cache = Path(cache)
    events = {}
    for p in sorted((cache / 'sb').glob('*.json')):
        for e in json.loads(p.read_text()).get('events', []):
            events[e['id']] = e
    rows, skipped = [], {'preseason': 0, 'not_final': 0, 'not_nba_teams': 0, 'season_before_2021': 0, 'tie': 0}
    for gid, e in events.items():
        c = e['competitions'][0]
        slug = e['season'].get('slug')
        if slug not in TYPES:
            skipped['preseason'] += 1; continue
        if e['season']['year'] < 2021:
            skipped['season_before_2021'] += 1; continue
        if c['status']['type'].get('name') != 'STATUS_FINAL':
            skipped['not_final'] += 1; continue
        home = next(x for x in c['competitors'] if x['homeAway'] == 'home')
        away = next(x for x in c['competitors'] if x['homeAway'] == 'away')
        if home['team']['abbreviation'] not in NBA or away['team']['abbreviation'] not in NBA:
            skipped['not_nba_teams'] += 1; continue
        hs, as_ = int(home['score']), int(away['score'])
        if hs == as_:
            skipped['tie'] += 1; continue
        tip = datetime.fromisoformat(e['date'].replace('Z', '+00:00'))
        op = cache / 'odds' / f'{gid}.json'
        odds = json.loads(op.read_text()) if op.exists() else None
        if odds and '_err' in odds:
            odds = None
        prov = providers(odds)
        book, field, q = pick_close(prov)
        notes = ' '.join((n.get('headline') or '') for n in c.get('notes', []) or [])
        end = e['season']['year']

        def pair(b, f):
            if b in prov:
                z = prov[b][0][f]
                if z['home_ml'] is not None and z['away_ml'] is not None:
                    return z['home_ml'], z['away_ml']
            return None, None
        dk = pair('DraftKings', 'close') if pair('DraftKings', 'close')[0] is not None else pair('DraftKings', 'current')
        cons = pair('consensus', 'current')
        opn = (None, None)
        if book in prov:
            z = prov[book][0]['open']
            opn = (z['home_ml'], z['away_ml'])
        rows.append({
            'game_id': gid, 'season': f'{end - 1}-{str(end)[2:]}', 'season_end': end, 'season_type': TYPES[slug],
            'tip_utc': tip.strftime('%Y-%m-%dT%H:%MZ'), 'ct_date': tip.astimezone(CT).strftime('%Y-%m-%d'),
            'et_date': tip.astimezone(ET).strftime('%Y-%m-%d'),
            'home_id': home['team']['id'], 'away_id': away['team']['id'],
            'home': home['team']['abbreviation'], 'away': away['team']['abbreviation'],
            'home_score': hs, 'away_score': as_, 'neutral': int(bool(c.get('neutralSite'))),
            'cup_final': int('Championship' in notes and ('Cup' in notes or 'In-Season' in notes)),
            'close_home_ml': q['home_ml'] if q else None, 'close_away_ml': q['away_ml'] if q else None,
            'close_home_spread': pick_spread(prov, book, field) if q else None,
            'close_total': num((prov[book][1]).get('overUnder')) if book else None,
            'close_book': book, 'close_field': field,
            'open_home_ml': opn[0], 'open_away_ml': opn[1],
            'dk_home_ml': dk[0], 'dk_away_ml': dk[1], 'consensus_home_ml': cons[0], 'consensus_away_ml': cons[1],
        })
    rows.sort(key=lambda r: (r['tip_utc'], r['game_id']))
    return rows, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', default=str(Path.home() / '.cache' / 'linebook-nba'))
    ap.add_argument('--out', default=str(Path(__file__).parent / 'data' / 'nba_games.csv'))
    a = ap.parse_args()
    rows, skipped = build(a.cache)
    with open(a.out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ('' if r[k] is None else r[k]) for k in FIELDS})
    print('rows', len(rows), 'skipped', skipped)


if __name__ == '__main__':
    main()
