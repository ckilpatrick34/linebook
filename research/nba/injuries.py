"""Official NBA injury reports: fetch the PDFs, parse them, and pick the last report before each tip.

Usage (from the repo root):
  python research/nba/injuries.py fetch   [--cache /workspace/nba-data/injury]   # downloads PDFs (polite, resumable)
  python research/nba/injuries.py build   [--cache ...]                          # parse + select -> data/nba_injuries.csv.gz

Source: https://ak-static.cms.nba.com/referee/injury/Injury-Report_<slot>.pdf (free, no key).
  * Until 2025-12-21 files are hourly, named YYYY-MM-DD_HHAM/PM; the PDF header says HH:30 of that hour.
  * From 2025-12-22 files are every 15 minutes, named YYYY-MM-DD_HH_MMAM/PM; the header says HH:MM.
  * All times are US Eastern. The header time printed inside the PDF ("Injury Report: 12/12/26 06:30 PM")
    is the report's as-of time used everywhere below; the file name is only used to locate it.

Leakage rule: a game uses only the latest report whose header time is strictly before the game's tip
(select_reports). Raw PDFs and text stay in the cache, outside the repo; only the compact per-game table of
the selected report's rows is committed.
"""
import argparse, concurrent.futures as cf, datetime as dt, gzip, json, re, subprocess, sys, time, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo('America/New_York')
BASE = 'https://ak-static.cms.nba.com/referee/injury/Injury-Report_{}.pdf'
NEW_FORMAT_FROM = dt.date(2025, 12, 22)
HERE = Path(__file__).parent
DATA = HERE / 'data' / 'nba_games.csv'
OUT = HERE / 'data' / 'nba_injuries.csv.gz'
STATUSES = ('Out', 'Doubtful', 'Questionable', 'Probable', 'Available')

# NBA abbreviation, ESPN team id, names used in the report
TEAMS = [
    ('ATL', '1', 'Atlanta Hawks'), ('BOS', '2', 'Boston Celtics'), ('BKN', '17', 'Brooklyn Nets'),
    ('CHA', '30', 'Charlotte Hornets'), ('CHI', '4', 'Chicago Bulls'), ('CLE', '5', 'Cleveland Cavaliers'),
    ('DAL', '6', 'Dallas Mavericks'), ('DEN', '7', 'Denver Nuggets'), ('DET', '8', 'Detroit Pistons'),
    ('GSW', '9', 'Golden State Warriors'), ('HOU', '10', 'Houston Rockets'), ('IND', '11', 'Indiana Pacers'),
    ('LAC', '12', 'LA Clippers'), ('LAL', '13', 'Los Angeles Lakers'), ('MEM', '29', 'Memphis Grizzlies'),
    ('MIA', '14', 'Miami Heat'), ('MIL', '15', 'Milwaukee Bucks'), ('MIN', '16', 'Minnesota Timberwolves'),
    ('NOP', '3', 'New Orleans Pelicans'), ('NYK', '18', 'New York Knicks'), ('OKC', '25', 'Oklahoma City Thunder'),
    ('ORL', '19', 'Orlando Magic'), ('PHI', '20', 'Philadelphia 76ers'), ('PHX', '21', 'Phoenix Suns'),
    ('POR', '22', 'Portland Trail Blazers'), ('SAC', '23', 'Sacramento Kings'), ('SAS', '24', 'San Antonio Spurs'),
    ('TOR', '28', 'Toronto Raptors'), ('UTA', '26', 'Utah Jazz'), ('WAS', '27', 'Washington Wizards'),
]
ABBR_TO_ID = {a: i for a, i, _ in TEAMS}
ABBR_TO_ID.update({'GS': '9', 'NO': '3', 'NY': '18', 'SA': '24', 'UTAH': '26', 'WSH': '27', 'PHO': '21', 'BRK': '17'})
NAME_TO_ID = {n: i for _, i, n in TEAMS}
NAME_TO_ID.update({'Los Angeles Clippers': '12'})
TEAM_RE = re.compile('|'.join(sorted(map(re.escape, NAME_TO_ID), key=len, reverse=True)))
HEADER_RE = re.compile(r'Injury Report:\s+(\d\d/\d\d/\d\d)\s+(\d\d:\d\d\s*[AP]M)')
DATE_RE = re.compile(r'\b(\d\d/\d\d/\d{4})\b')
TIME_RE = re.compile(r'\b(\d\d:\d\d)\s*\(ET\)')
MATCH_RE = re.compile(r'\b([A-Z]{2,4})@([A-Z]{2,4})\b')
ROW_RE = re.compile(r'^\s*(?P<name>[^\s,][^,]*?,\s*\S.*?)\s{2,}(?P<status>' + '|'.join(STATUSES) + r')\b(?P<rest>.*)$')


# ---------------------------------------------------------------- slots
def slot_name(t):
    """File slot for an ET datetime already aligned to the format's grid."""
    if t.date() < NEW_FORMAT_FROM:
        return t.strftime('%Y-%m-%d_%I%p')
    return t.strftime('%Y-%m-%d_%I_%M%p')


def slot_header_time(t):
    """Expected header (as-of) time of the file for grid time t: hourly files say HH:30."""
    return t + dt.timedelta(minutes=30) if t.date() < NEW_FORMAT_FROM else t


def candidate_slots(tip_et, n=4):
    """Latest n slot grid times whose expected header time is strictly before tip_et, newest first."""
    tip_et = tip_et.astimezone(ET)
    out = []
    if tip_et.date() < NEW_FORMAT_FROM:
        t = (tip_et - dt.timedelta(minutes=30, seconds=1)).replace(minute=0, second=0, microsecond=0)
        step = dt.timedelta(hours=1)
    else:
        x = tip_et - dt.timedelta(seconds=1)
        t = x.replace(minute=15 * (x.minute // 15), second=0, microsecond=0)
        step = dt.timedelta(minutes=15)
    while len(out) < n:
        if t.date() == tip_et.date():
            out.append(t)
        t -= step
        if t.date() < tip_et.date():
            break
    return out


# ---------------------------------------------------------------- parse
def parse_header(text):
    m = HEADER_RE.search(text)
    if not m:
        return None
    return dt.datetime.strptime(m.group(1) + ' ' + m.group(2).replace(' ', ''), '%m/%d/%y %I:%M%p').replace(tzinfo=ET)


def reason_code(rest):
    r = rest.strip()
    if r.startswith('G League'):
        return 'G'
    if r.startswith('Injury/Illness'):
        return 'I'
    if not r or r == '-':
        return '-'
    return 'O'  # rest, personal, suspension, league suspension, not with team, health and safety protocols...


def parse_report_text(text):
    """Rows {game_date, game_time, away, home, team_id, player, status, reason} from pdftotext -layout output.
    Also returns teams marked NOT YET SUBMITTED and lines that looked like rows but could not be parsed."""
    rows, nys, bad = [], [], []
    date = gtime = away = home = team = None
    for raw in text.splitlines():
        line = raw.replace('\x0c', '')
        if not line.strip() or 'Injury Report:' in line or re.search(r'Page \d+ of \d+', line) or line.lstrip().startswith('Game Date'):
            continue
        m = DATE_RE.search(line)
        if m:
            date = dt.datetime.strptime(m.group(1), '%m/%d/%Y').date().isoformat()
            line = line[:m.start()] + ' ' * (m.end() - m.start()) + line[m.end():]
        m = TIME_RE.search(line)
        if m:
            gtime = m.group(1)
            line = line[:m.start()] + ' ' * (m.end() - m.start()) + line[m.end():]
        m = MATCH_RE.search(line)
        if m:
            away, home = m.group(1), m.group(2)
            team = None
            line = line[:m.start()] + ' ' * (m.end() - m.start()) + line[m.end():]
        m = TEAM_RE.search(line)
        if m:
            team = NAME_TO_ID[m.group(0)]
            line = line[:m.start()] + ' ' * (m.end() - m.start()) + line[m.end():]
        if 'NOT YET SUBMITTED' in line:
            nys.append({'game_date': date, 'away': away, 'home': home, 'team_id': team})
            continue
        m = ROW_RE.match(line)
        if m and team is not None:
            rows.append({'game_date': date, 'game_time': gtime, 'away': away, 'home': home, 'team_id': team,
                         'player': re.sub(r'\s+', ' ', m.group('name').strip()), 'status': m.group('status'),
                         'reason': reason_code(m.group('rest'))})
        elif any(re.search(r'\s' + s + r'(\s|$)', line) for s in STATUSES) and ',' in line:
            bad.append(raw.strip())
    return rows, nys, bad


def pdf_text(path):
    return subprocess.run(['pdftotext', '-layout', str(path), '-'], capture_output=True, text=True, timeout=60).stdout


# ---------------------------------------------------------------- games
def load_games(min_season='2021-22'):
    df = pd.read_csv(DATA, dtype={'game_id': str, 'home_id': str, 'away_id': str})
    df = df[df.season >= min_season].copy()
    df['tip_et'] = pd.to_datetime(df.tip_utc, utc=True).dt.tz_convert(ET)
    return df


def fetch(cache, workers=2, pause=0.35, min_season='2021-22'):
    cache = Path(cache)
    (cache / 'pdf').mkdir(parents=True, exist_ok=True)
    miss_path = cache / 'missing_slots.json'
    missing = set(json.loads(miss_path.read_text())) if miss_path.exists() else set()
    games = load_games(min_season)
    tips = sorted(set(games.tip_et))

    def get(slot):
        p = cache / 'pdf' / f'Injury-Report_{slot}.pdf'
        if p.exists() and p.stat().st_size > 1000:
            return 'have'
        if slot in missing:
            return 'missing'
        for i in range(3):
            try:
                req = urllib.request.Request(BASE.format(slot), headers={'User-Agent': 'Mozilla/5.0 (linebook research)'})
                data = urllib.request.urlopen(req, timeout=30).read()
                p.write_bytes(data)
                time.sleep(pause)
                return 'fetched'
            except urllib.error.HTTPError as ex:
                if ex.code in (403, 404):
                    missing.add(slot)
                    time.sleep(pause)
                    return 'missing'
                time.sleep(3 + 5 * i)
            except Exception:
                time.sleep(3 + 5 * i)
        return 'error'

    def per_tip(tip):
        for t in candidate_slots(tip.to_pydatetime()):
            r = get(slot_name(t))
            if r in ('have', 'fetched'):
                return r
        return 'none'

    stats = {}
    with cf.ThreadPoolExecutor(workers) as ex:
        for i, r in enumerate(ex.map(per_tip, tips)):
            stats[r] = stats.get(r, 0) + 1
            if i % 200 == 0:
                print(i, 'of', len(tips), stats, flush=True)
                miss_path.write_text(json.dumps(sorted(missing)))
    miss_path.write_text(json.dumps(sorted(missing)))
    print('distinct tip times', len(tips), stats, flush=True)


def parse_all(cache):
    """Parse every cached PDF (memoised as JSON next to it). Returns list of report dicts."""
    cache = Path(cache)
    reports = []
    for p in sorted((cache / 'pdf').glob('*.pdf')):
        j = p.with_suffix('.json')
        if j.exists() and j.stat().st_mtime >= p.stat().st_mtime:
            rep = json.loads(j.read_text())
        else:
            text = pdf_text(p)
            hdr = parse_header(text)
            rows, nys, bad = parse_report_text(text)
            rep = {'file': p.name, 'header_et': hdr.isoformat() if hdr else None, 'rows': rows, 'nys': nys, 'bad': bad}
            j.write_text(json.dumps(rep))
        reports.append(rep)
    return reports


def select_reports(games, reports):
    """For each game, the latest parsed report with header time < tip that lists the game.
    Returns {game_id: report index}. A report published at or after tip is never chosen."""
    by_game_key = {}
    for k, rep in enumerate(reports):
        if not rep.get('header_et'):
            continue
        h = dt.datetime.fromisoformat(rep['header_et'])
        keys = {(r['game_date'], ABBR_TO_ID.get(r['away']), ABBR_TO_ID.get(r['home'])) for r in rep['rows'] + rep['nys']}
        for key in keys:
            by_game_key.setdefault(key, []).append((h, k))
    out = {}
    for g in games.itertuples():
        tip = g.tip_et.to_pydatetime() if hasattr(g.tip_et, 'to_pydatetime') else g.tip_et
        key = (tip.astimezone(ET).date().isoformat(), g.away_id, g.home_id)
        cands = [(h, k) for h, k in by_game_key.get(key, []) if h < tip]
        if cands:
            out[g.game_id] = max(cands)[1]
    return out


def build(cache, out=OUT):
    games = load_games()
    reports = parse_all(cache)
    sel = select_reports(games, reports)
    recs, cov = [], []
    tipmap = dict(zip(games.game_id, games.tip_et))
    for g in games.itertuples():
        k = sel.get(g.game_id)
        if k is None:
            cov.append({'game_id': g.game_id, 'season': g.season, 'has_report': 0})
            continue
        rep = reports[k]
        key = (g.tip_et.date().isoformat(), g.away_id, g.home_id)
        mine = [r for r in rep['rows'] if (r['game_date'], ABBR_TO_ID.get(r['away']), ABBR_TO_ID.get(r['home'])) == key]
        nys = [r['team_id'] for r in rep['nys'] if (r['game_date'], ABBR_TO_ID.get(r['away']), ABBR_TO_ID.get(r['home'])) == key]
        h = dt.datetime.fromisoformat(rep['header_et'])
        cov.append({'game_id': g.game_id, 'season': g.season, 'has_report': 1,
                    'minutes_before_tip': (tipmap[g.game_id] - h).total_seconds() / 60,
                    'nys_teams': len(set(nys))})
        for r in mine:
            recs.append({'game_id': g.game_id, 'report_et': h.strftime('%Y-%m-%dT%H:%M%z'), 'team_id': r['team_id'],
                         'player': r['player'], 'status': r['status'], 'reason': r['reason']})
        for t in set(nys):
            recs.append({'game_id': g.game_id, 'report_et': h.strftime('%Y-%m-%dT%H:%M%z'), 'team_id': t,
                         'player': '', 'status': 'NOT_YET_SUBMITTED', 'reason': ''})
    df = pd.DataFrame(recs)
    df.to_csv(out, index=False, compression='gzip')
    cov = pd.DataFrame(cov)
    bad = sum(len(r['bad']) for r in reports)
    nohdr = sum(1 for r in reports if not r.get('header_et'))
    summary = {'reports_parsed': len(reports), 'reports_without_header': nohdr, 'unparsed_row_lines': bad,
               'rows': int(len(df)), 'per_season': {}}
    for s, sub in cov.groupby('season'):
        has = sub[sub.has_report == 1]
        summary['per_season'][s] = {'games': int(len(sub)), 'with_report': int(len(has)),
                                    'median_min_before_tip': float(has.minutes_before_tip.median()) if len(has) else None,
                                    'games_with_nys_team': int((has.nys_teams > 0).sum())}
    (HERE / 'results').mkdir(exist_ok=True)
    (HERE / 'results' / 'injury_coverage.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return df, cov, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['fetch', 'build'])
    ap.add_argument('--cache', default='/workspace/nba-data/injury')
    ap.add_argument('--workers', type=int, default=2)
    a = ap.parse_args()
    if a.cmd == 'fetch':
        fetch(a.cache, a.workers)
    else:
        build(a.cache)


if __name__ == '__main__':
    main()
