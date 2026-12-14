"""Walk-forward availability, rating and rest features for each NBA game.

For each CT day d (in order):
  1. Player ratings are refit on box scores from CT days < d (ratings.Rater.fit).
  2. Each game on d gets features from: those ratings, expected minutes from earlier appearances, the injury
     report selected by injuries.select_reports (header time < tip), status play-probabilities estimated from
     earlier days only, and the schedule (rest).
  3. Only then are day d's box scores and report outcomes added to the state used for later days.
Columns prefixed 'leak_' use the game's own box score (who actually played). They exist only for the clearly
labelled upper-bound diagnostic and must never feed an honest model.
"""
import datetime as dt
import json
import re
import unicodedata
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd

from ratings import Rater, RatingParams, game_score

STATUS_PRIOR = {'Out': 0.02, 'Doubtful': 0.15, 'Questionable': 0.55, 'Probable': 0.9, 'Available': 0.97}
PRIOR_WEIGHT = 20.0
ROSTER_GAMES = 25  # roster = players whose latest appearance was for this team within its last 25 games
EXPMIN_GAMES = 10
EXPMIN_DECAY = 0.8
RECENT_GAMES = 10
REST_CAP = 4
SUFFIX = re.compile(r'\b(jr|sr|ii|iii|iv|v)\b')


def norm_name(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    s = re.sub(r"[.'\-]", '', s)
    s = SUFFIX.sub(' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def report_name(s):
    """'Brown Jr., Troy' -> normalised 'troy brown'."""
    if ',' in s:
        last, first = s.split(',', 1)
        s = first.strip() + ' ' + last.strip()
    return norm_name(s)


def expected_minutes(mins):
    """Recency-weighted mean of the most recent appearances (newest last)."""
    if not mins:
        return 0.0
    m = np.asarray(list(mins)[::-1], float)
    w = EXPMIN_DECAY ** np.arange(len(m))
    return float((m * w).sum() / w.sum())


def team_strength(entries, replacement):
    """entries: list of (expected_minutes, rating or None, weight). 5 * minute-weighted mean rating."""
    num = den = 0.0
    for m, b, a in entries:
        num += a * m * (replacement if b is None else b)
        den += a * m
    return replacement * 5 if den <= 0 else 5 * num / den


def rest_days(prev_day, day):
    return REST_CAP if prev_day is None else min(REST_CAP, day - prev_day)


class PlayProb:
    def __init__(self):
        self.n = defaultdict(float)
        self.k = defaultdict(float)

    def p(self, status):
        prior = STATUS_PRIOR.get(status, 1.0)
        return (self.k[status] + prior * PRIOR_WEIGHT) / (self.n[status] + PRIOR_WEIGHT)

    def update(self, status, played):
        self.n[status] += 1
        self.k[status] += 1.0 if played else 0.0


def load_box(cache='/workspace/nba-data/box', ids=None):
    out = {}
    for gid in ids:
        p = Path(cache) / f'{gid}.json'
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        if '_err' in d or not d.get('teams'):
            continue
        out[gid] = {t['team_id']: t['players'] for t in d['teams']}
    return out


class State:
    def __init__(self):
        self.mins = defaultdict(lambda: deque(maxlen=EXPMIN_GAMES))
        self.last_team, self.last_day, self.name = {}, {}, {}
        self.team_names = defaultdict(dict)    # team -> norm name -> pid (anyone who ever played for team)
        self.global_names = defaultdict(set)   # norm name -> pids
        self.recent = defaultdict(lambda: deque(maxlen=RECENT_GAMES))  # team -> [(pid, minutes)]
        self.prev_game_day = {}
        self.team_games = defaultdict(int)
        self.last_idx = {}

    def match(self, team, player):
        n = report_name(player)
        pid = self.team_names[team].get(n)
        if pid is None and len(self.global_names.get(n, ())) == 1:
            pid = next(iter(self.global_names[n]))
        return pid

    def roster(self, team, day):
        """Counted in team games, not days, so a season opener still sees last season's roster.
        Limitation: off-season signings stay with their old team until they first play for the new one."""
        n = self.team_games[team]
        return [p for p, t in self.last_team.items() if t == team and n - self.last_idx[p] < ROSTER_GAMES]

    def add_box(self, team, day, players):
        played = []
        self.team_games[team] += 1
        for r in players:
            pid = r['id']
            n = norm_name(r['name'])
            self.name[pid] = r['name']
            self.team_names[team][n] = pid
            self.global_names[n].add(pid)
            if r['min'] > 0:
                self.mins[pid].append(r['min'])
                self.last_team[pid] = team
                self.last_day[pid] = day
                self.last_idx[pid] = self.team_games[team]
                played.append((pid, r['min']))
        self.recent[team].append(played)
        self.prev_game_day[team] = day


def side_features(st, team, day, statuses, ratings, repl, nys):
    """statuses: pid -> status from the selected report (empty if none / not submitted)."""
    pp = st._pp
    roster = set(st.roster(team, day)) | {p for p in statuses if p in st.mins}
    full, avail = [], []
    lost_out = 0.0
    for pid in roster:
        m = expected_minutes(st.mins[pid])
        b = ratings.get(pid)
        a = pp.p(statuses[pid]) if pid in statuses else 1.0
        full.append((m, b, 1.0))
        avail.append((m, b, a))
        if pid in statuses and statuses[pid] in ('Out', 'Doubtful'):
            lost_out += m * ((repl if b is None else b))
    recent = [team_strength([(m, ratings.get(p), 1.0) for p, m in g], repl) for g in st.recent[team] if g]
    s_full = team_strength(full, repl)
    s_avail = team_strength(avail, repl)
    s_recent = float(np.mean(recent)) if recent else s_full
    return {'s_full': s_full, 's_avail': s_avail, 's_recent': s_recent, 'lost_out_min_rating': lost_out / 48,
            'roster_n': len(roster)}


def build(df, box, inj, params=None, start_season='2021-22', progress=None, through=None):
    """df: harness.load() frame. box: {game_id: {team_id: players}}. inj: committed injury table.
    Returns (features DataFrame, diagnostics dict)."""
    rater = Rater(params or RatingParams())
    st = State()
    st._pp = PlayProb()
    inj_by_game = {g: sub for g, sub in inj.groupby('game_id')} if len(inj) else {}
    rows, diag = [], {'listed': 0, 'matched': 0, 'listed_out_doubt': 0, 'matched_out_doubt': 0,
                      'unmatched_examples': [], 'play_prob': {}, 'rating_info': {}}
    df = df.sort_values(['t', 'game_id'])
    days = sorted(df.ct_date.unique())
    for di, d in enumerate(days):
        if through is not None and d > through:
            break
        dord = dt.date.fromisoformat(d).toordinal()
        todays = df[df.ct_date == d]
        need = (todays.season >= start_season).any()
        ratings, info = rater.fit(dord) if need else ({}, {'replacement': 0.0})
        repl = info['replacement']
        matched_today = {}
        for g in todays.itertuples():
            ir = inj_by_game.get(g.game_id)
            stat = {g.home_id: {}, g.away_id: {}}
            nys = {g.home_id: 0, g.away_id: 0}
            unmatched = 0
            if ir is not None:
                for r in ir.itertuples():
                    if r.status == 'NOT_YET_SUBMITTED':
                        nys[r.team_id] = 1
                        continue
                    pid = st.match(r.team_id, r.player)
                    if need:
                        diag['listed'] += 1
                        diag['listed_out_doubt'] += r.status in ('Out', 'Doubtful')
                    if pid is None:
                        unmatched += 1
                        if need and len(diag['unmatched_examples']) < 40 and r.reason != 'G':
                            diag['unmatched_examples'].append(f'{d} {r.team_id} {r.player} {r.status}')
                        continue
                    if need:
                        diag['matched'] += 1
                        diag['matched_out_doubt'] += r.status in ('Out', 'Doubtful')
                    stat.setdefault(r.team_id, {})[pid] = r.status
            matched_today[g.game_id] = stat
            if not need or g.season < start_season:
                continue
            rec = {'game_id': g.game_id, 'has_report': int(ir is not None), 'nys_home': nys[g.home_id],
                   'nys_away': nys[g.away_id], 'unmatched': unmatched}
            for side, team in (('h', g.home_id), ('a', g.away_id)):
                f = side_features(st, team, dord, stat.get(team, {}), ratings, repl, nys[team])
                for k, v in f.items():
                    rec[f'{k}_{side}'] = v
                prev = st.prev_game_day.get(team)
                rec[f'rest_{side}'] = rest_days(prev, dord)
                b = box.get(g.game_id, {}).get(team)
                rec[f'leak_s_actual_{side}'] = team_strength([(r['min'], ratings.get(r['id']), 1.0) for r in b if r['min'] > 0], repl) if b else np.nan
            rec['p_play_q'] = st._pp.p('Questionable')
            rows.append(rec)
        # ---- after predicting the whole day: learn from its results
        for g in todays.itertuples():
            b = box.get(g.game_id)
            if not b:
                for team in (g.home_id, g.away_id):
                    st.prev_game_day[team] = dord
                continue
            hp = [(r['id'], r['min'], game_score(r)) for r in b.get(g.home_id, [])]
            ap = [(r['id'], r['min'], game_score(r)) for r in b.get(g.away_id, [])]
            rater.add_game(dord, g.home_score - g.away_score, bool(g.neutral), hp, ap)
            for team in (g.home_id, g.away_id):
                played = {r['id'] for r in b.get(team, []) if r['min'] > 0}
                for pid, s in matched_today[g.game_id].get(team, {}).items():
                    st._pp.update(s, pid in played)
                st.add_box(team, dord, b.get(team, []))
        if need and d[5:] in ('01-01', '04-01', '11-15'):
            diag['rating_info'][d] = info
            diag['play_prob'][d] = {s: round(st._pp.p(s), 3) for s in STATUS_PRIOR}
        if progress and di % 100 == 0:
            progress(f'{di}/{len(days)} {d}')
    diag['play_prob']['final'] = {s: {'p': round(st._pp.p(s), 4), 'n': int(st._pp.n[s])} for s in STATUS_PRIOR}
    out = pd.DataFrame(rows)
    out['inj_delta'] = (out.s_avail_h - out.s_recent_h) - (out.s_avail_a - out.s_recent_a)
    out['inj_lost'] = (out.s_full_h - out.s_avail_h) - (out.s_full_a - out.s_avail_a)
    out['s_avail_diff'] = out.s_avail_h - out.s_avail_a
    out['leak_actual_delta'] = (out.leak_s_actual_h - out.s_recent_h) - (out.leak_s_actual_a - out.s_recent_a)
    out['b2b_h'] = (out.rest_h == 1).astype(int)
    out['b2b_a'] = (out.rest_a == 1).astype(int)
    out['home_b2b_away_rested'] = ((out.rest_h == 1) & (out.rest_a >= 2)).astype(int)
    out['rest_diff'] = out.rest_h - out.rest_a
    return out, diag
