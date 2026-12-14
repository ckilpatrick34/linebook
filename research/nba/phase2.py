"""NBA phase 2: injury/availability + player-rating + rest models vs the closing line.

Usage (from the repo root; the box-score cache comes from fetch_boxscores.py, the injury table from injuries.py):
  python research/nba/phase2.py [--box /workspace/nba-data/box] [--work /workspace/nba-data/phase2] [--boot 4000]

Protocol
  * Validation seasons 2021-22 .. 2024-25: every choice (k, L2, feature set) is made on these only.
  * Test seasons 2025-26 and 2026-27 to date are reported separately and were not used for any choice.
  * Benchmark = no-vig closing moneyline, scored with harness.score_block (Brier, log loss, paired bootstrap).
  * leak_* models use who actually played in the game. UPPER-BOUND DIAGNOSTIC ONLY: they are not predictions.
"""
import argparse, json, sys, time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import features as F  # noqa: E402
import harness  # noqa: E402
from metrics import brier, no_vig_home, paper_bets  # noqa: E402
from ratings import RatingParams  # noqa: E402
from models import FULL_FEATURES, REST_FEATURES, disagreement_slope, inj_adjust, logit, walk_forward_lr  # noqa: E402

HERE = Path(__file__).parent
INJ = HERE / 'data' / 'nba_injuries.csv.gz'
VALIDATION = ['2021-22', '2022-23', '2023-24', '2024-25']
TEST = ['2025-26', '2026-27']
K_GRID = [round(x, 3) for x in np.arange(0, 0.401, 0.01)]
L2_GRID = [1.0, 10.0, 100.0, 1000.0]


def load_injuries(path=INJ):
    if not Path(path).exists():
        return pd.DataFrame(columns=['game_id', 'report_et', 'team_id', 'player', 'status', 'reason'])
    return pd.read_csv(path, dtype={'game_id': str, 'team_id': str, 'player': str}, keep_default_na=False)


def base_predictions(df, work):
    p = Path(work) / 'base_preds.csv'
    if p.exists():
        b = pd.read_csv(p, dtype={'game_id': str})
        if set(df.game_id) <= set(b.game_id):
            return b
    lb, _ = harness.linebook_predictions(df)
    mov = harness.elo_frame(df, True)
    b = pd.DataFrame({'game_id': df.game_id, 'p_linebook': df.game_id.map(lb), 'p_mov_elo': df.game_id.map(mov)})
    b.to_csv(p, index=False)
    return b


def assemble(df, base, feats):
    m = df.merge(base, on='game_id', how='left').merge(feats, on='game_id', how='inner')
    m['p_market'] = no_vig_home(m.close_home_ml, m.close_away_ml)
    m = m[m.close_home_ml.notna() & m.close_away_ml.notna() & (m.season >= '2021-22')]
    m = m.dropna(subset=['p_linebook', 'p_mov_elo']).copy()
    m['lg_linebook'] = logit(m.p_linebook)
    m['lg_mov_elo'] = logit(m.p_mov_elo)
    m['leak_actual_diff'] = m.leak_s_actual_h - m.leak_s_actual_a
    return m.sort_values(['t', 'game_id']).reset_index(drop=True)


def fit_models(m, choose=True, fixed=None):
    """Adds p_* model columns to m. If choose, picks k and L2 on validation rows; else uses fixed."""
    val = m.season.isin(VALIDATION).values
    chosen = dict(fixed or {})
    grids = {}
    for base in ('linebook', 'mov_elo'):
        key = f'k_{base}'
        if choose:
            scores = {k: brier(inj_adjust(m['p_' + base][val], m.inj_delta[val], k), m.y[val]) for k in K_GRID}
            grids[key] = scores
            chosen[key] = min(scores, key=scores.get)
        m[f'p_a_inj_{base}'] = inj_adjust(m['p_' + base], m.inj_delta, chosen[key])

    def lr(name, feats, offset_col, fallback_col):
        key = f'l2_{name}'
        if choose:
            scores = {}
            for l2 in L2_GRID:
                p, _ = walk_forward_lr(m, feats, offset_col, l2=l2, fallback_col=fallback_col)
                scores[l2] = brier(p[val], m.y[val])
            grids[key] = scores
            chosen[key] = min(scores, key=scores.get)
        p, beta = walk_forward_lr(m, feats, offset_col, l2=chosen[key], fallback_col=fallback_col)
        m['p_' + name] = p
        return beta

    betas = {}
    for base in ('linebook', 'mov_elo'):
        betas[f'b_rest_{base}'] = lr(f'b_rest_{base}', REST_FEATURES, f'p_a_inj_{base}', f'p_a_inj_{base}')
    betas['c_logistic'] = lr('c_logistic', FULL_FEATURES, None, 'p_b_rest_linebook')
    # UPPER BOUND, leaks: who actually played and their minutes
    betas['leak_ub_linebook'] = lr('leak_ub_linebook', ['leak_actual_delta'] + REST_FEATURES, 'p_linebook', 'p_linebook')
    betas['leak_ub_full'] = lr('leak_ub_full', FULL_FEATURES + ['leak_actual_diff'], None, 'p_b_rest_linebook')
    return chosen, grids, {k: (list(map(float, v)) if v is not None else None) for k, v in betas.items()}


MODELS = ['market', 'linebook', 'mov_elo', 'a_inj_linebook', 'a_inj_mov_elo', 'b_rest_linebook', 'b_rest_mov_elo',
          'c_logistic', 'leak_ub_linebook', 'leak_ub_full']


def evaluate(m, n_boot):
    blocks = {'validation': m[m.season.isin(VALIDATION)], 'test': m[m.season.isin(TEST)], 'all': m}
    for s in sorted(m.season.unique()):
        blocks[s] = m[m.season == s]
    out = {}
    for name, sub in blocks.items():
        if not len(sub):
            continue
        out[name] = {}
        for mod in MODELS:
            r = harness.score_block(sub, 'p_' + mod, n_boot)
            if mod != 'market':
                r['disagreement'] = disagreement_slope(sub['p_' + mod], sub.p_market, sub.y)
                pr = paper_bets(sub['p_' + mod], sub.y, sub.close_home_ml, sub.close_away_ml)
                r['paper_secondary'] = {'bets': int(len(pr)), 'roi': float(pr.mean()) if len(pr) else None}
            out[name][mod] = r
    return out


def feature_screen(m):
    """Close residual vs individual features (validation and test separately). Diagnostic only."""
    res = {}
    for blk, sub in (('validation', m[m.season.isin(VALIDATION)]), ('test', m[m.season.isin(TEST)])):
        r = sub.y - sub.p_market
        res[blk] = {}
        for c in ['inj_delta', 'inj_lost', 's_avail_diff', 'rest_diff', 'home_b2b_away_rested', 'leak_actual_delta']:
            x = sub[c].astype(float)
            res[blk][c] = {'corr_with_close_residual': float(np.corrcoef(x, r)[0, 1]),
                           'corr_with_close_prob': float(np.corrcoef(x, sub.p_market)[0, 1])}
        hb = sub[sub.home_b2b_away_rested == 1]
        res[blk]['home_b2b_away_rested_mean_residual'] = {'n': int(len(hb)), 'mean': float((hb.y - hb.p_market).mean())}
    return res


def print_tables(ev):
    for blk in [b for b in ['validation', 'test'] if b in ev] + [k for k in ev if k[:2] == '20'] + ['all']:
        print(f'\n== {blk}')
        print(f"{'model':18} {'n':>5} {'brier':>7} {'close':>7} {'diff':>8} {'95% CI':>19} {'ll diff':>8} {'slope':>7} {'corr':>7}")
        for mod, r in ev[blk].items():
            d = r.get('disagreement') or {}
            sl = '' if d.get('slope') is None else f"{d['slope']:+.3f}"
            co = '' if d.get('corr') is None else f"{d['corr']:+.3f}"
            print(f"{mod:18} {r['n']:>5} {r['brier']:.4f} {r['brier_close']:.4f} {r['brier_diff']:+.4f} "
                  f"[{r['brier_diff_lo']:+.4f},{r['brier_diff_hi']:+.4f}] {r['logloss_diff']:+.4f} {sl:>7} {co:>7}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--box', default='/workspace/nba-data/box')
    ap.add_argument('--work', default='/workspace/nba-data/phase2')
    ap.add_argument('--boot', type=int, default=4000)
    ap.add_argument('--json', default=str(HERE / 'results' / 'phase2_results.json'))
    ap.add_argument('--reuse-features', action='store_true')
    ap.add_argument('--lam', type=float, default=RatingParams.lam)
    ap.add_argument('--half-life', type=float, default=RatingParams.half_life)
    ap.add_argument('--validation-only', action='store_true',
                    help='hyperparameter search: print and save validation seasons only (test stays unseen)')
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    df = harness.load()
    base = base_predictions(df, work)
    print('base predictions', round(time.time() - t0), 's', flush=True)
    params = RatingParams(lam=a.lam, half_life=a.half_life)
    tag = '' if (a.lam, a.half_life) == (RatingParams.lam, RatingParams.half_life) else f'_lam{a.lam:g}_hl{a.half_life:g}'
    fpath = work / f'features{tag}.csv'
    if a.reuse_features and fpath.exists():
        feats = pd.read_csv(fpath, dtype={'game_id': str})
        diag = json.loads((work / f'features_diag{tag}.json').read_text())
    else:
        box = F.load_box(a.box, df.game_id)
        print('box scores loaded', len(box), flush=True)
        feats, diag = F.build(df, box, load_injuries(), params, progress=lambda s: print('features', s, flush=True))
        feats.to_csv(fpath, index=False)
        diag['box_games'] = len(box)
        (work / f'features_diag{tag}.json').write_text(json.dumps(diag, indent=1, default=str))
    print('features', len(feats), round(time.time() - t0), 's', flush=True)
    m = assemble(df, base, feats)
    if a.validation_only:
        m = m[m.season.isin(VALIDATION)].reset_index(drop=True)
    chosen, grids, betas = fit_models(m)
    print('chosen on validation:', chosen, flush=True)
    ev = evaluate(m, a.boot)
    if a.validation_only:
        print_tables({'validation': ev['validation'], 'all': ev['validation']})
        Path(work / f'validation{tag}.json').write_text(json.dumps({'chosen': chosen, 'validation': ev['validation']}, default=str))
        return
    print_tables(ev)
    res = {'validation_seasons': VALIDATION, 'test_seasons': TEST, 'n': int(len(m)), 'chosen': chosen,
           'validation_grids': {k: {str(kk): vv for kk, vv in v.items()} for k, v in grids.items()},
           'final_coefficients': betas, 'feature_screen': feature_screen(m), 'blocks': ev,
           'feature_diagnostics': {k: v for k, v in diag.items() if k != 'unmatched_examples'},
           'unmatched_examples': diag.get('unmatched_examples', [])[:20]}
    Path(a.json).write_text(json.dumps(res, indent=1, default=str))
    m[['game_id', 'season', 'ct_date', 'y', 'p_market'] + ['p_' + x for x in MODELS[1:]] + ['inj_delta', 'inj_lost', 's_avail_diff', 'rest_h', 'rest_a', 'has_report']].to_csv(work / 'phase2_preds.csv', index=False)
    print('done', round(time.time() - t0), 's', flush=True)


if __name__ == '__main__':
    main()
