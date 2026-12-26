"""Check the Python port of the Linebook model against the JavaScript in api/slate.mjs.

Usage: python research/nba/parity_check.py [--days N]
Extracts train() and the ridge/curve selection verbatim from api/slate.mjs, runs both
implementations on the same walk-forward NBA inputs, and reports the max |p_js - p_py|."""
import argparse, json, subprocess, sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from linebook_model import fit_linebook, history_for_day, anchor_ms  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def js_source():
    src = (ROOT / 'api' / 'slate.mjs').read_text()
    train = src[src.index('function train('):src.index('async function supplement')]
    tune = src[src.index('const cutoff='):src.index(' for(const g of today)models')]
    return """const D=86400000,sum=a=>a.reduce((s,x)=>s+x,0)
const fmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'})
const day=t=>fmt.format(new Date(t)).replaceAll('-','')
""" + train + 'function fit(games,anchor,soccer=false){' + tune + """
 return [model,ridge,curve]
}
const input=JSON.parse(require('fs').readFileSync(0,'utf8')),out=[]
for(const job of input){
 if(job.hist.length<20)continue
 const [m,ridge,curve]=fit(job.hist,job.anchor)
 for(const g of job.games){const f=m(g);out.push({id:g.id,p:f.p,ridge,curve})}
}
console.log(JSON.stringify(out))"""


def load_games(path=None):
    df = pd.read_csv(path or Path(__file__).parent / 'data' / 'nba_games.csv')
    games = []
    for r in df.itertuples():
        games.append({'id': str(r.game_id), 't': int(pd.Timestamp(r.tip_utc).timestamp() * 1000),
                      'h': str(r.home_id), 'a': str(r.away_id), 'x': int(r.away_score), 'y': int(r.home_score),
                      'neutral': bool(r.neutral), 'ct_date': r.ct_date, 'season': r.season})
    games.sort(key=lambda g: (g['t'], g['id']))
    return games


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=40)
    a = ap.parse_args()
    games = load_games()
    days = sorted({g['ct_date'] for g in games if g['season'] >= '2022-23'})
    step = max(1, len(days) // a.days)
    jobs = []
    for d in days[::step][:a.days]:
        hist = history_for_day(games, d)
        jobs.append({'day': d, 'anchor': anchor_ms(d), 'hist': hist, 'games': [g for g in games if g['ct_date'] == d]})
    js = json.loads(subprocess.check_output(['node', '-e', js_source()], input=json.dumps(jobs).encode()))
    py = {}
    for job in jobs:
        if len(job['hist']) < 20:
            continue
        m, ridge, curve = fit_linebook(job['hist'], job['anchor'])
        for g in job['games']:
            py[g['id']] = (m(g)['p'], ridge, curve)
    diffs = [abs(r['p'] - py[r['id']][0]) for r in js]
    mism = sum((r['ridge'], r['curve']) != py[r['id']][1:] for r in js)
    print(json.dumps({'days': len(jobs), 'predictions': len(js), 'max_abs_diff': max(diffs),
                      'ridge_or_curve_mismatches': mism}))


if __name__ == '__main__':
    main()
