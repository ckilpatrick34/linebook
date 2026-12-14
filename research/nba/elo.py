"""Simple NBA Elo baselines with fixed, untuned constants.

Plain Elo: logistic expectation, home advantage in Elo points, constant K.
Margin-of-victory (MOV) Elo: FiveThirtyEight-style multiplier
    mult = ((|margin| + 3) ** 0.8) / (7.5 + 0.006 * elo_diff_winner)
where elo_diff_winner is the pregame Elo difference from the winner's perspective
(including home advantage), which damps updates for blowouts by heavy favourites.
Between seasons each rating reverts a fixed fraction toward the league mean (1500).

Walk-forward rule: games are processed by America/Chicago calendar day. Every game on a
day is predicted from ratings as of the end of the previous day; the day's results are
applied together afterwards. No result from the same CT day can influence a prediction.
"""
from collections import defaultdict

DEFAULTS = dict(k=20.0, home_adv=100.0, revert=0.25, mov=False)


def expected(diff):
    return 1 / (1 + 10 ** (-diff / 400))


def elo_predictions(games, k=20.0, home_adv=100.0, revert=0.25, mov=False):
    """games: dicts with id, ct_date, season, h, a, home_score, away_score, neutral; any order.
    Returns {id: p_home_win}. Uses only results of games on earlier CT days."""
    ratings = defaultdict(lambda: 1500.0)
    by_day = defaultdict(list)
    for g in games:
        by_day[g['ct_date']].append(g)
    out, season = {}, None
    for d in sorted(by_day):
        batch = by_day[d]
        s = batch[0]['season']
        if season is not None and s != season:
            for t in list(ratings):
                ratings[t] = 1500.0 + (1 - revert) * (ratings[t] - 1500.0)
        season = s
        delta = defaultdict(float)
        for g in batch:
            adv = 0.0 if g['neutral'] else home_adv
            diff = ratings[g['h']] + adv - ratings[g['a']]
            p = expected(diff)
            out[g['id']] = p
            home_won = g['home_score'] > g['away_score']
            mult = 1.0
            if mov:
                margin = abs(g['home_score'] - g['away_score'])
                winner_diff = diff if home_won else -diff
                mult = ((margin + 3) ** 0.8) / (7.5 + 0.006 * winner_diff)
            change = k * mult * ((1.0 if home_won else 0.0) - p)
            delta[g['h']] += change
            delta[g['a']] -= change
        for t, v in delta.items():
            ratings[t] += v
    return out
