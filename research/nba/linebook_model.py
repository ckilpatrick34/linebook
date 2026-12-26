"""Faithful Python port of the Linebook score model in api/slate.mjs (origin/main 7f1acdd).

Ported pieces, with the JavaScript line numbers they mirror:
  api/slate.mjs:5-6    day(): calendar day in America/Chicago, formatted YYYYMMDD
  api/slate.mjs:32-59  train(): recency-weighted (90-day half-life, line 35) iterative
                       offense/defense ratings with margin capping, then a logistic win curve
  api/slate.mjs:101    anchor = requested CT day at 18:00Z
  api/slate.mjs:119-125 history = completed games from the previous 365 daily feeds with CT day < date
  api/slate.mjs:130-144 ridge and win-curve selection on an earlier validation slice

Known deviation, documented: the live endpoint requests ESPN scoreboards by CT date string, and
ESPN buckets games by US/Eastern date, so the live history window can differ by the late games of
one boundary day. The port uses CT days directly. Parity with the JavaScript is checked by
parity_check.py, which runs the extracted JavaScript on identical inputs.
"""
import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

D = 86400000
CT = ZoneInfo('America/Chicago')


def day(t_ms):
    return datetime.fromtimestamp(t_ms / 1000, tz=timezone.utc).astimezone(CT).strftime('%Y%m%d')


def anchor_ms(ct_day):
    """api/slate.mjs:101 for a CT day given as 'YYYY-MM-DD' or 'YYYYMMDD'."""
    s = ct_day.replace('-', '')
    return int(datetime(int(s[:4]), int(s[4:6]), int(s[6:]), 18, tzinfo=timezone.utc).timestamp() * 1000)


def _sign(x):
    return (x > 0) - (x < 0)


def train(games, at, soccer=False, ridge=6, k=2.13):
    games = list(games)
    seen = {}
    for g in games:
        for i in (g['h'], g['a']):
            seen[i] = seen.get(i, 0) + 1
    kept = [g for g in games if seen[g['h']] > 2 and seen[g['a']] > 2]
    if len(kept) >= 20:
        games = kept
    w = [2 ** (-(at - g['t']) / (D * (365 if soccer else 90))) for g in games]
    weight = sum(w)

    def avg(f):
        return sum(w[i] * f(g) for i, g in enumerate(games)) / weight

    base = avg(lambda g: (g['x'] + g['y']) / 2)
    raw = sum(0 if g['neutral'] else w[i] * (g['y'] - g['x']) for i, g in enumerate(games)) / (
        60 + sum(0 if g['neutral'] else w[i] for i, g in enumerate(games)))
    cap = 2 * math.sqrt(avg(lambda g: (g['y'] - g['x'] - (0 if g['neutral'] else raw)) ** 2))
    teams, home = {}, raw

    def team(i):
        return teams.get(i) or {'o': 0, 'd': 0, 'n': 0}

    for _ in range(9):
        nxt = {}

        def update(i, opp, scored, allowed, adv, wt):
            r = nxt.get(i) or {'o': 0, 'd': 0, 'n': 0}
            other = team(opp)
            r['o'] += wt * (scored - base - adv - other['d'])
            r['d'] += wt * (allowed - base + adv - other['o'])
            r['n'] += wt
            nxt[i] = r

        for i, g in enumerate(games):
            v = 0 if g['neutral'] else home / 2
            m = g['y'] - g['x']
            c = (m - _sign(m) * min(abs(m), cap)) / 2
            x, y = g['x'] + c, g['y'] - c
            update(g['h'], g['a'], y, x, v, w[i])
            update(g['a'], g['h'], x, y, -v, w[i])
        for r in nxt.values():
            r['o'] /= r['n'] + ridge
            r['d'] /= r['n'] + ridge
        teams = nxt
        home = sum(0 if g['neutral'] else w[i] * (g['y'] - g['x'] - team(g['h'])['o'] - team(g['a'])['d']
                                                  + team(g['a'])['o'] + team(g['h'])['d'])
                   for i, g in enumerate(games)) / (60 + sum(0 if g['neutral'] else w[i] for i, g in enumerate(games)))

    def predict(g):
        h, a = team(g['h']), team(g['a'])
        v = 0 if g['neutral'] else home / 2
        return max(.1, base + a['o'] + h['d'] - v), max(.1, base + h['o'] + a['d'] + v), min(a['n'], h['n'])

    sd = max(.5, math.sqrt(avg(lambda g: ((g['y'] - g['x']) - (predict(g)[1] - predict(g)[0])) ** 2)) * 1.12)

    def model(g):
        x, y, n = predict(g)
        margin = y - x
        p = 1 / (1 + math.exp(-k * margin / sd))
        return {'x': x, 'y': y, 'n': n, 'p': p, 'sd': sd, 'home': home}
    return model


def _stable_min(pairs):
    # JavaScript Array.prototype.sort is stable; ties keep the earlier candidate.
    best = pairs[0]
    for p in pairs[1:]:
        if p[0] < best[0]:
            best = p
    return best[1]


def fit_linebook(games, anchor, soccer=False):
    """Mirror of api/slate.mjs:130-144. games must be sorted by t. Returns (model, ridge, curve)."""
    cutoff = games[int(len(games) * .8)]['t']
    prior = [g for g in games if day(g['t']) < day(cutoff)]
    ridge, curve = 6, 2.13
    if len(prior) >= 45:
        split = day(prior[int(len(prior) * .7)]['t'])
        early = [g for g in prior if day(g['t']) < split]
        valid = [g for g in prior if day(g['t']) >= split]
        if len(early) >= 20 and len(valid) >= 100:
            scores = []
            for kk in (.5, 2, 6, 16):
                m = train(early, valid[0]['t'], soccer, kk)
                scores.append((sum(abs(g['y'] - g['x'] - m(g)['y'] + m(g)['x'])
                                   + .5 * abs(g['x'] + g['y'] - m(g)['x'] - m(g)['y']) for g in valid), kk))
            ridge = _stable_min(scores)
            m = train(early, valid[0]['t'], soccer, ridge)
            decided = [g for g in valid if g['y'] != g['x']]
            cs = []
            for kk in (1.2, 1.6, 1.85, 2.13, 2.4, 2.8):
                cs.append((sum((1 / (1 + math.exp(-kk * (m(g)['y'] - m(g)['x']) / m(g)['sd'])) - (g['y'] > g['x'])) ** 2
                               for g in decided), kk))
            curve = _stable_min(cs)
    return train(games, anchor, soccer, ridge, curve), ridge, curve


def history_for_day(all_games, ct_day):
    """Completed games with CT day in [ct_day-365, ct_day-1], mirroring api/slate.mjs:119-125."""
    target = ct_day.replace('-', '')
    t_anchor = anchor_ms(ct_day)
    first = day(t_anchor - 365 * D)
    return [g for g in all_games if first <= day(g['t']) < target]
