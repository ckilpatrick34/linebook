"""Walk-forward evaluation harness for NBA home-win probabilities against the closing line.

Usage (from the repo root):
  python research/nba/harness.py [--eval-from 2021-22] [--paper] [--json research/nba/results/baseline_results.json]

Protocol
  * Games are grouped by America/Chicago calendar day (ct_date), the same "day" Linebook uses
    (api/slate.mjs:5-6). A prediction for a game may use only results of games on earlier CT days.
  * Every model predicts the same games: evaluation seasons >= --eval-from with a valid closing
    moneyline. Earlier seasons (2020-21) are warm-up history only.
  * Benchmark: closing moneylines with the vig removed proportionally (metrics.no_vig_home).
  * Scores: Brier and log loss for the home win, calibration tables, and the paired difference
    model - close with a bootstrap 95% CI (game-level and CT-day cluster bootstrap).
"""
import argparse, json, sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from elo import elo_predictions  # noqa: E402
from linebook_model import anchor_ms, fit_linebook, history_for_day  # noqa: E402
from metrics import brier, calibration, log_loss, no_vig_home, paired_bootstrap, paper_bets  # noqa: E402

DATA = Path(__file__).parent / 'data' / 'nba_games.csv'
LEAK_BRIER = 0.05  # a pregame NBA home-win Brier this low is not achievable honestly (close is ~0.19-0.21)


def load(path=DATA):
    df = pd.read_csv(path, dtype={'game_id': str, 'home_id': str, 'away_id': str})
    df['y'] = (df.home_score > df.away_score).astype(int)
    df['t'] = [int(x.timestamp() * 1000) for x in pd.to_datetime(df.tip_utc, utc=True)]
    return df.sort_values(['t', 'game_id']).reset_index(drop=True)


def linebook_predictions(df, through=None):
    """Current Linebook logic, refit once per CT day on the previous 365 CT days."""
    games = [{'id': r.game_id, 't': int(r.t), 'h': r.home_id, 'a': r.away_id, 'x': int(r.away_score),
              'y': int(r.home_score), 'neutral': bool(r.neutral), 'ct_date': r.ct_date} for r in df.itertuples()]
    out, params = {}, {}
    for d in sorted(df.ct_date.unique()):
        if through is not None and d > through:
            break
        hist = history_for_day(games, d)
        if len(hist) < 20:  # api/slate.mjs:128 returns no models below 20 games
            continue
        model, ridge, curve = fit_linebook(hist, anchor_ms(d))
        params[d] = (ridge, curve)
        for g in games:
            if g['ct_date'] == d:
                out[g['id']] = model({'h': g['h'], 'a': g['a'], 'neutral': g['neutral']})['p']
    return out, params


def elo_frame(df, mov):
    games = [{'id': r.game_id, 'ct_date': r.ct_date, 'season': r.season, 'h': r.home_id, 'a': r.away_id,
              'home_score': int(r.home_score), 'away_score': int(r.away_score), 'neutral': bool(r.neutral)}
             for r in df.itertuples()]
    return elo_predictions(games, mov=mov)


def evaluation_rows(df, eval_from):
    ok = df.close_home_ml.notna() & df.close_away_ml.notna() & (df.season >= eval_from)
    return df[ok].copy()


def leakage_flags(p, y):
    """Flag predictions that look like they used the result."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    flags = []
    b = brier(p, y)
    if b < LEAK_BRIER:
        flags.append(f'Brier {b:.4f} < {LEAK_BRIER}: implausibly good for pregame NBA, suspect result leakage')
    if np.mean((p > 0.5) == (y == 1)) > 0.97:
        flags.append('accuracy > 97%: suspect result leakage')
    return flags


def score_block(ev, col, n_boot):
    y = ev.y.values
    pm = ev.p_market.values
    res = {'n': int(len(ev)), 'brier': brier(ev[col], y), 'log_loss': log_loss(ev[col], y),
           'brier_close': brier(pm, y), 'log_loss_close': log_loss(pm, y)}
    bb = paired_bootstrap((ev[col] - y) ** 2, (pm - y) ** 2, n_boot=n_boot)
    bc = paired_bootstrap((ev[col] - y) ** 2, (pm - y) ** 2, groups=ev.ct_date.values, n_boot=n_boot)
    ll_m = -(y * np.log(np.clip(ev[col], 1e-12, 1)) + (1 - y) * np.log(np.clip(1 - ev[col], 1e-12, 1)))
    ll_c = -(y * np.log(np.clip(pm, 1e-12, 1)) + (1 - y) * np.log(np.clip(1 - pm, 1e-12, 1)))
    lb = paired_bootstrap(ll_m, ll_c, n_boot=n_boot)
    res.update({'brier_diff': bb['diff'], 'brier_diff_lo': bb['lo'], 'brier_diff_hi': bb['hi'],
                'brier_diff_cluster_lo': bc['lo'], 'brier_diff_cluster_hi': bc['hi'],
                'logloss_diff': lb['diff'], 'logloss_diff_lo': lb['lo'], 'logloss_diff_hi': lb['hi'],
                'leak_flags': leakage_flags(ev[col], y)})
    return res


def run(eval_from='2021-22', n_boot=4000, paper=False, extra_models=None):
    df = load()
    lb, params = linebook_predictions(df)
    elo = elo_frame(df, mov=False)
    mov = elo_frame(df, mov=True)
    df['p_linebook'] = df.game_id.map(lb)
    df['p_elo'] = df.game_id.map(elo)
    df['p_mov_elo'] = df.game_id.map(mov)
    df['p_market'] = no_vig_home(df.close_home_ml, df.close_away_ml)
    df['p_blend_linebook'] = 0.5 * df.p_market + 0.5 * df.p_linebook
    df['p_blend_mov_elo'] = 0.5 * df.p_market + 0.5 * df.p_mov_elo
    for name, series in (extra_models or {}).items():
        df['p_' + name] = df.game_id.map(series)
    ev = evaluation_rows(df, eval_from)
    models = ['market', 'linebook', 'elo', 'mov_elo', 'blend_linebook', 'blend_mov_elo'] + list(extra_models or {})
    missing = {m: int(ev['p_' + m].isna().sum()) for m in models}
    ev = ev.dropna(subset=['p_' + m for m in models])
    results = {'eval_from': eval_from, 'n_eval': int(len(ev)), 'missing_predictions': missing,
               'seasons': {}, 'calibration': {}, 'paper_secondary': {}}
    for season in ['all'] + sorted(ev.season.unique()):
        sub = ev if season == 'all' else ev[ev.season == season]
        results['seasons'][season] = {m: score_block(sub, 'p_' + m, n_boot) for m in models}
    for st in sorted(ev.season_type.unique()):
        sub = ev[ev.season_type == st]
        results.setdefault('by_type', {})[st] = {m: score_block(sub, 'p_' + m, n_boot) for m in models}
    for m in models:
        results['calibration'][m] = calibration(ev['p_' + m], ev.y)
    if paper:
        for m in models:
            if m == 'market':
                continue
            pr = paper_bets(ev['p_' + m], ev.y, ev.close_home_ml, ev.close_away_ml)
            results['paper_secondary'][m] = {'bets': int(len(pr)), 'roi': float(pr.mean()) if len(pr) else None,
                                             'profit_units': float(pr.sum())}
    results['linebook_params'] = {d: list(v) for d, v in params.items() if d >= ev.ct_date.min()}
    return results, ev


def fmt(x, n=4):
    return f'{x:.{n}f}'


def print_report(results):
    print(f"Evaluation from {results['eval_from']}: {results['n_eval']} games. Benchmark = closing moneyline, vig removed proportionally.")
    print('Difference = model - close (negative favours the model). CI = game bootstrap 95%; cluster CI resamples CT days.')
    for season, block in list(results['seasons'].items()) + [(f'type:{k}', v) for k, v in results.get('by_type', {}).items()]:
        print(f'\n== {season}')
        print(f"{'model':16} {'n':>5} {'brier':>7} {'close':>7} {'diff':>8} {'95% CI':>19} {'cluster CI':>19} {'logloss':>8} {'ll diff':>8} {'ll 95% CI':>19}")
        for m, r in block.items():
            ci = f"[{r['brier_diff_lo']:+.4f},{r['brier_diff_hi']:+.4f}]"
            cci = f"[{r['brier_diff_cluster_lo']:+.4f},{r['brier_diff_cluster_hi']:+.4f}]"
            lci = f"[{r['logloss_diff_lo']:+.4f},{r['logloss_diff_hi']:+.4f}]"
            flag = ' LEAK?' if r['leak_flags'] else ''
            print(f"{m:16} {r['n']:>5} {fmt(r['brier'])} {fmt(r['brier_close'])} {r['brier_diff']:+8.4f} {ci:>19} {cci:>19} {fmt(r['log_loss'])} {r['logloss_diff']:+8.4f} {lci:>19}{flag}")
    if results['paper_secondary']:
        print('\nSECONDARY paper betting at closing prices with vig (flat 1 unit, EV > 0):')
        for m, r in results['paper_secondary'].items():
            print(f"  {m:16} bets {r['bets']:>5} ROI {100 * r['roi']:+.2f}% profit {r['profit_units']:+.1f}u")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--eval-from', default='2021-22')
    ap.add_argument('--boot', type=int, default=4000)
    ap.add_argument('--paper', action='store_true')
    ap.add_argument('--json', default=None)
    ap.add_argument('--predictions', default=None, help='optional CSV of per-game predictions')
    a = ap.parse_args()
    results, ev = run(a.eval_from, a.boot, a.paper)
    print_report(results)
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(results, indent=1))
    if a.predictions:
        cols = ['game_id', 'season', 'season_type', 'ct_date', 'away', 'home', 'y', 'close_book', 'close_field',
                'close_home_ml', 'close_away_ml'] + [c for c in ev.columns if c.startswith('p_')]
        ev[cols].to_csv(a.predictions, index=False)


if __name__ == '__main__':
    main()
