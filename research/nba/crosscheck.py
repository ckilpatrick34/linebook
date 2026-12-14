"""Cross-check the processed NBA table against two independent free archives.

  * Sportsbook Reviews Online (SBR) NBA season pages, 2020-21, 2021-22 and 2022-23 (partial):
    https://www.sportsbookreviewsonline.com/scoresoddsarchives/nba-odds-{season}/
    SBR lists each game as two rows (visitor, home) with a closing moneyline; the book is not named.
  * johnson-lee-v0/NBA-Games-Outcome (MIT), data/processed/odds_moneyline.csv.gz, 2023-24..2025-26,
    itself built from the same ESPN odds endpoint, so it checks our extraction, not ESPN.

Usage: python research/nba/crosscheck.py --sbr-dir DIR [--jl FILE]
DIR holds nba-2020-21.html etc. downloaded from the SBR URLs above. Nothing is committed from SBR.
"""
import argparse, html, re
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pandas as pd

SBR_TEAMS = {'Atlanta': 'ATL', 'Boston': 'BOS', 'Brooklyn': 'BKN', 'Charlotte': 'CHA', 'Chicago': 'CHI',
             'Cleveland': 'CLE', 'Dallas': 'DAL', 'Denver': 'DEN', 'Detroit': 'DET', 'GoldenState': 'GS',
             'Golden State': 'GS', 'Houston': 'HOU', 'Indiana': 'IND', 'LAClippers': 'LAC', 'LALakers': 'LAL',
             'Memphis': 'MEM', 'Miami': 'MIA', 'Milwaukee': 'MIL', 'Minnesota': 'MIN', 'NewOrleans': 'NO',
             'NewYork': 'NY', 'OklahomaCity': 'OKC', 'Orlando': 'ORL', 'Philadelphia': 'PHI', 'Phoenix': 'PHX',
             'Portland': 'POR', 'Sacramento': 'SAC', 'SanAntonio': 'SA', 'Toronto': 'TOR', 'Utah': 'UTAH',
             'Washington': 'WSH'}


class _Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.in_cell = [], None, '', False

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = []
        elif tag == 'td' and self.row is not None:
            self.in_cell, self.cell = True, ''

    def handle_endtag(self, tag):
        if tag == 'td' and self.in_cell:
            self.row.append(self.cell.strip()); self.in_cell = False
        elif tag == 'tr' and self.row is not None:
            if self.row:
                self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.in_cell:
            self.cell += data


def parse_sbr(path, season):
    p = _Rows()
    p.feed(Path(path).read_text(errors='ignore'))
    rows = [r for r in p.rows if len(r) == 13][1:]
    start = int(season[:4])
    out = []
    for i in range(0, len(rows) - 1, 2):
        a, b = rows[i], rows[i + 1]
        if a[2] == 'H' or b[2] == 'V':
            a, b = b, a
        mmdd = a[0].zfill(4)
        year = start if int(mmdd[:2]) >= 10 else start + 1
        out.append({'season': season, 'et_date': f'{year}-{mmdd[:2]}-{mmdd[2:]}',
                    'away': SBR_TEAMS.get(a[3]), 'home': SBR_TEAMS.get(b[3]),
                    'away_score_sbr': int(a[8]), 'home_score_sbr': int(b[8]),
                    'sbr_away_ml': int(a[11].replace('+', '')), 'sbr_home_ml': int(b[11].replace('+', ''))})
    return pd.DataFrame(out)


def novig(h, a):
    ih = np.where(h > 0, 100 / (h + 100), -h / (-h + 100))
    ia = np.where(a > 0, 100 / (a + 100), -a / (-a + 100))
    return ih / (ih + ia)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sbr-dir')
    ap.add_argument('--jl')
    ap.add_argument('--data', default=str(Path(__file__).parent / 'data' / 'nba_games.csv'))
    a = ap.parse_args()
    d = pd.read_csv(a.data, dtype={'game_id': str})
    if a.sbr_dir:
        for season in ('2020-21', '2021-22', '2022-23'):
            f = Path(a.sbr_dir) / f'nba-{season}.html'
            if not f.exists():
                continue
            s = parse_sbr(f, season)
            ours = d[d.season == season]
            m = s.merge(ours, on=['et_date', 'away', 'home'], how='left')
            matched = m[m.game_id.notna()]
            score_ok = ((matched.away_score_sbr == matched.away_score) & (matched.home_score_sbr == matched.home_score)).mean()
            ps = novig(matched.sbr_home_ml.values.astype(float), matched.sbr_away_ml.values.astype(float))
            po = novig(matched.close_home_ml.values.astype(float), matched.close_away_ml.values.astype(float))
            y = (matched.home_score > matched.away_score).values
            print(f'SBR {season}: sbr games {len(s)}, matched {len(matched)}, score agreement {score_ok:.4f}, '
                  f'mean |no-vig p diff| {np.abs(ps - po).mean():.4f}, exact ML pair {(ps == po).mean():.4f}, '
                  f'Brier SBR {np.mean((ps - y) ** 2):.4f} vs ours {np.mean((po - y) ** 2):.4f}')
    if a.jl:
        j = pd.read_csv(a.jl, dtype={'source_event_id': str})
        j = j[(j.snapshot == 'close') & (j.benchmark_eligible == True)]  # noqa: E712
        piv = {}
        for r in j.itertuples():
            piv.setdefault(r.source_event_id, {})[r.bookmaker] = (r.home_moneyline, r.away_moneyline)
        rows = []
        for gid, books in piv.items():
            for b in ('DraftKings', 'ESPN BET'):
                if b in books:
                    rows.append({'game_id': gid, 'jl_book': b, 'jl_home_ml': books[b][0], 'jl_away_ml': books[b][1]})
                    break
        j = pd.DataFrame(rows)
        m = d.merge(j, on='game_id', how='inner')
        same = (m.jl_home_ml == m.close_home_ml) & (m.jl_away_ml == m.close_away_ml)
        print(f'JL archive: joined {len(m)} games, identical closing ML pair {same.mean():.4f} ({same.sum()}/{len(m)})')
        diff = m[~same]
        if len(diff):
            print(diff.groupby(['season', 'close_book', 'jl_book']).size())


if __name__ == '__main__':
    main()
