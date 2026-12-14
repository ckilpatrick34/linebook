"""QG-32 long-odds calibration replay. Registration: research/QG32.md (commit e7094fe).
python research/qg32.py [--offline]   (repo root, Python 3.11+, numpy, scipy, pandas, Node 22+)
Development data only. Prices carry no publication time: nothing here is a fill or a takeable price.
"""
import csv, gzip, hashlib, json, math, subprocess, sys, urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from scipy.optimize import minimize

CACHE = Path.home()/'.cache'/'linebook-replays'
SEALED = datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp()
LONG, EDGE, MIN_BRANDS, MAX_MARGIN, MIN_TRAIN = 3.0, .03, 3, .12, 300
BANDS = np.array([0, .10, .20, .33, .50, .67, .80, .90, 1.0001])
LEAGUES = ['E0', 'SP1', 'D1', 'I1', 'F1']
SEASONS = ['1920', '2021', '2122', '2223', '2324', '2425', '2526']
SOCCER_BOOKS = ['B365', 'BW', 'IW', 'PS', 'WH', 'VC', 'BF']
REGISTERED = dict(line.split() for line in (Path(__file__).with_name('qg32_inputs.txt')).read_text().splitlines())

def source(name, url=None):
    f = CACHE/name
    if not f.exists():
        if '--offline' in sys.argv or not url:
            raise FileNotFoundError(f)
        f.write_bytes(urllib.request.urlopen(url, timeout=90).read())
    raw = f.read_bytes()
    if hashlib.sha256(raw).hexdigest() != REGISTERED[name]:
        raise ValueError('unregistered input '+name)
    return raw

def decimal(american):
    return 1+american/100 if american > 0 else 1-100/american

# Shared feeds count once. A brand whose skins disagree is dropped, never the favourable skin.
def brand(book):
    b = book.split('(')[0].strip().casefold()
    return {'sugarhouse': 'kambi', 'unibet': 'kambi'}.get(b, b)

def collapse(quotes):
    out = {}
    for book, prices in quotes:
        key = brand(book)
        if key in out and out[key] != prices:
            out[key] = None
        else:
            out.setdefault(key, prices)
    return {k: v for k, v in out.items() if v is not None}

def valid(quotes):
    return {k: v for k, v in quotes.items()
            if all(math.isfinite(p) and p > 1 for p in v) and 0 <= sum(1/p for p in v)-1 <= MAX_MARGIN}

def consensus(quotes):
    probs = np.array([[1/p for p in v] for v in quotes.values()])
    m = np.median(probs/probs.sum(1, keepdims=True), 0)
    return m/m.sum()

def load_nba():
    def rows(name):
        return csv.DictReader(gzip.decompress(source(name, 'https://raw.githubusercontent.com/johnson-lee-v0/NBA-Games-Outcome/HEAD/data/processed/'+name)).decode('utf-8-sig').splitlines())
    quotes = defaultdict(list)
    for r in rows('odds_moneyline.csv.gz'):
        if r['benchmark_eligible'] == 'True' and r['score_verified'] == 'True':
            quotes[r['game_id'], r['snapshot']].append((r['bookmaker'], (decimal(float(r['home_moneyline'])), decimal(float(r['away_moneyline'])))))
    events = []
    for r in rows('odds_event_crosswalk.csv.gz'):
        t = datetime.fromisoformat(r['scheduled_start_utc']).timestamp()
        if r['join_status'] != 'verified' or t >= SEALED or r['home_score'] == r['away_score']:
            continue
        events.append(dict(sport='NBA', league='NBA', t=t, date=r['game_date'], h=r['home_abbr'], a=r['away_abbr'], neutral=False,
                           x=int(r['away_score']), y_h=int(r['home_score']), y=int(int(r['home_score']) < int(r['away_score'])),
                           dec=valid(collapse(quotes[r['game_id'], 'open'])), close=valid(collapse(quotes[r['game_id'], 'close']))))
    return events

def load_nfl():
    events = []
    for r in csv.DictReader(source('games.csv', 'https://raw.githubusercontent.com/nflverse/nfldata/HEAD/data/games.csv').decode('utf-8-sig').splitlines()):
        if not (2016 <= int(r['season']) <= 2025 and r['home_score'] and r['home_moneyline'] and r['away_moneyline']):
            continue
        t = datetime.fromisoformat(r['gameday']+'T18:00:00+00:00').timestamp()
        if t >= SEALED or r['home_score'] == r['away_score']:
            continue
        line = {'close': (decimal(float(r['home_moneyline'])), decimal(float(r['away_moneyline'])))}
        events.append(dict(sport='NFL', league='NFL', t=t, date=r['gameday'], h=r['home_team'], a=r['away_team'], neutral=r['location'] == 'Neutral',
                           x=int(r['away_score']), y_h=int(r['home_score']), y=int(int(r['home_score']) < int(r['away_score'])), dec=valid(line), close={}))
    return events

def load_soccer():
    events = []
    for league in LEAGUES:
        for season in SEASONS:
            name = f'fd_{league}_{season}.csv'
            text = source(name, f'https://www.football-data.co.uk/mmz4281/{season}/{league}.csv').decode('latin1')
            for r in csv.DictReader(text.splitlines()):
                if not r.get('FTR') in ('H', 'D', 'A'):
                    continue
                d, m, y = r['Date'].split('/')
                t = datetime(int(y) if len(y) == 4 else 2000+int(y), int(m), int(d), *map(int, (r.get('Time') or '15:00').split(':')), tzinfo=timezone.utc).timestamp()
                def book(suffix):
                    out = {}
                    for b in SOCCER_BOOKS:
                        try:
                            out[b] = tuple(float(r[b+suffix+s]) for s in 'HDA')
                        except (KeyError, ValueError, TypeError):
                            pass
                    return valid(out)
                events.append(dict(sport='Soccer', league=league, t=t, y='HDA'.index(r['FTR']), dec=book(''), close=book('C')))
    return events

def linebook(events, sport):
    """C0: api/slate.mjs train() refit per date on the previous 365 days only, as replay.py does."""
    src = Path('api/slate.mjs').read_text(encoding='utf8')
    js = ('const D=86400000,sum=a=>a.reduce((s,x)=>s+x,0),day=t=>new Date(t).toISOString().slice(0,10)\n'
          + src[src.index('function train('):src.index('async function supplement')]
          + 'function fit(games,anchor,soccer=false){' + src[src.index('const cutoff='):src.index(' for(const g of today)models')] + ' return model}\n'
          + """const rows=JSON.parse(require('fs').readFileSync(0,'utf8')),out={}
for(const t of new Set(rows.map(g=>g.t))){
 const hist=rows.filter(g=>g.t<t&&g.t>=t-365*D)
 if(hist.filter(g=>g.t>=t-35*D).length<20)continue
 const predict=fit(hist,t)
 for(const g of rows.filter(g=>g.t===t))out[g.i]=predict({h:g.h,a:g.a,neutral:g.neutral}).p
}
console.log(JSON.stringify(out))""")
    rows = [dict(i=i, t=int(datetime.fromisoformat(e['date']+'T18:00:00+00:00').timestamp()*1000), h=e['h'], a=e['a'],
                 neutral=e['neutral'], x=e['x'], y=e['y_h']) for i, e in enumerate(events)]
    out = json.loads(subprocess.check_output(['node', '-e', js], input=json.dumps(rows).encode()))
    return {int(k): v for k, v in out.items()}

def band(p):
    return np.clip(np.searchsorted(BANDS, p, side='right')-1, 0, len(BANDS)-2)

def design(e, kind, leagues):
    """Feature rows per outcome and penalties. Binary features sit on the home row only."""
    p, k, nb = e['p1'], len(e['p1']), len(BANDS)-1
    if kind == 'C2':
        if k == 2:
            return np.array([[1, np.log(p[0]/p[1])], [0, 0]]), np.full(2, 25.)
        X = np.zeros((3, 6))
        for j in range(3):
            X[j, 2*j:2*j+2] = 1, np.log(p[j])
        return X, np.full(6, 25.)
    if k == 2:
        X = np.zeros((2, nb)); X[0, band(p[0])] = 1
        return X, np.full(nb, 25.)
    base = np.zeros((3, 2*nb))
    for j in range(3):
        base[j, band(p[j])+nb*(j == 1)] = 1
    if kind == 'C3':
        return base, np.full(2*nb, 25.)
    dev = np.zeros((3, 2*nb*len(leagues)))
    li = leagues.index(e['league'])
    dev[:, 2*nb*li:2*nb*(li+1)] = base
    return np.c_[base, dev], np.r_[np.full(2*nb, 25.), np.full(dev.shape[1], 100.)]

def fit(X, off, y, pen):
    """Multinomial logit with offset log P_C1. Objective: NLL + 0.5*sum(pen*w^2)."""
    def obj(w):
        s = off+X@w
        s = s-s.max(1, keepdims=True)
        q = np.exp(s); q /= q.sum(1, keepdims=True)
        nll = -np.log(q[np.arange(len(y)), y]).sum()
        g = q.copy(); g[np.arange(len(y)), y] -= 1
        return nll+.5*pen@(w*w), np.einsum('ij,ijk->k', g, X)+pen*w
    res = minimize(obj, np.zeros(X.shape[2]), jac=True, method='L-BFGS-B')
    if not res.success:
        raise RuntimeError(res.message)
    return res.x

def predict(X, off, w):
    s = off+X@w
    q = np.exp(s-s.max(1, keepdims=True))
    return q/q.sum(1, keepdims=True)

def months(ts):
    return np.array([datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m') for t in ts])

def train_mask(ts, month_start):
    """Past-only: events that started more than one day before the refit month."""
    return ts < month_start-86400

def walk_forward(events, kinds, leagues):
    ts = np.array([e['t'] for e in events])
    y = np.array([e['y'] for e in events])
    off = np.array([np.log(e['p1']) for e in events])
    mats = {}
    for k in kinds:
        rows = [design(e, k, leagues) for e in events]
        mats[k] = (np.array([r[0] for r in rows]), rows[0][1])
    preds = {k: np.full(off.shape, np.nan) for k in kinds}
    mo = months(ts)
    for month in sorted(set(mo)):
        test = mo == month
        start = datetime.strptime(month+'-01', '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp()
        train = train_mask(ts, start)
        if train.sum() < MIN_TRAIN:
            continue
        for k in kinds:
            X, pen = mats[k]
            w = fit(X[train], off[train], y[train], pen)
            preds[k][test] = predict(X[test], off[test], w)
    return preds

def prepare(events, need):
    kept = []
    for e in events:
        if len(e['dec']) < need:
            continue
        e['p1'] = consensus(e['dec'])
        prices = np.array(list(e['dec'].values()))
        e['median'], e['best'] = np.median(prices, 0), prices.max(0)
        e['pclose'] = consensus(e['close']) if e['close'] else None
        kept.append(e)
    return kept

def weeks(ts):
    return np.array([(datetime.fromtimestamp(t, timezone.utc).toordinal()-1)//7 for t in ts])

def block_ci(values, wk, alpha, rng_seed=32, draws=10000):
    """Joint calendar-week block bootstrap of a ratio of sums; values is (n, m) numerators with a count column last."""
    ids = sorted(set(wk))
    blocks = np.array([values[wk == w].sum(0) for w in ids])
    pick = np.random.default_rng(rng_seed).integers(len(ids), size=(draws, len(ids)))
    tot = blocks[pick].sum(1)
    ratio = tot[:, :-1]/tot[:, -1:]
    return np.quantile(ratio, [alpha/2, 1-alpha/2], axis=0)

def select(events, P):
    """One side per event at the median-brand price: largest projected return, price >= 3.00, return >= 3%."""
    out = []
    for i, e in enumerate(events):
        if not np.isfinite(P[i]).all():
            continue
        ev = P[i]*e['median']-1
        ok = (e['median'] >= LONG) & (ev >= EDGE)
        if ok.any():
            j = int(np.argmax(np.where(ok, ev, -np.inf)))
            out.append((i, j))
    return out

def evaluate(name, events, preds, family, report):
    n = len(events)
    y = np.array([e['y'] for e in events])
    ts = np.array([e['t'] for e in events])
    wk = weeks(ts)
    loss = {k: -np.log(np.clip(P[np.arange(n), y], 1e-12, 1)) for k, P in preds.items()}
    brier = {k: ((P-np.eye(P.shape[1])[y])**2).sum(1) for k, P in preds.items()}
    out = dict(events=n, weeks=len(set(wk)), log_loss={k: float(v.mean()) for k, v in loss.items()},
               brier={k: float(v.mean()) for k, v in brier.items()})
    long = np.array([e['median'] >= LONG for e in events])
    out['long_sides'] = int(long.sum())
    out['long_calibration'] = {k: [float(P[long].mean()), float(np.eye(P.shape[1])[y][long].mean())] for k, P in preds.items()}
    comparisons = [k for k in preds if k != 'C1']
    family.extend((name, k) for k in comparisons)
    report.append((name, out, events, preds, loss, wk))
    return out

def finish(report, family):
    alpha = .05/len(family)
    results = {}
    for name, out, events, preds, loss, wk in report:
        diffs = np.c_[[loss[k]-loss['C1'] for k in preds if k != 'C1']].T
        ci = block_ci(np.c_[diffs, np.ones(len(diffs))], wk, alpha)
        out['vs_C1'] = {k: dict(mean=float(diffs[:, i].mean()), ci=ci[:, i].round(6).tolist())
                        for i, k in enumerate(k for k in preds if k != 'C1')}
        if name.startswith('NFL'):
            results[name] = out
            continue
        # Band-matched consensus miscalibration over all eligible long-odds sides (descriptive, in-sample).
        cell = defaultdict(list)
        for e in events:
            for j in range(len(e['p1'])):
                if e['median'][j] >= LONG:
                    cell[band(e['p1'][j]), j == 1 and len(e['p1']) == 3].append((e['y'] == j)*e['median'][j]-e['p1'][j]*e['median'][j])
        cellmean = {k: np.mean(v) for k, v in cell.items()}
        out['selected'] = {}
        for k, P in preds.items():
            picks = select(events, P)
            if not picks:
                out['selected'][k] = dict(n=0)
                continue
            rows = []
            for i, j in picks:
                e = events[i]; pi, win, p1 = e['median'][j], e['y'] == j, e['p1'][j]
                rows.append([win*pi-1, p1*pi-1, (win-p1)*pi, cellmean[band(p1), j == 1 and len(e['p1']) == 3],
                             win*e['best'][j]-1, (e['pclose'][j]*pi-1) if e['pclose'] is not None else np.nan, wk[i]])
            r = np.array(rows, dtype=float)
            sw = r[:, -1]
            ci = block_ci(np.c_[r[:, :1], np.ones(len(r))], sw, alpha)
            clv = r[np.isfinite(r[:, 5]), 5]
            out['selected'][k] = dict(n=len(r), weeks=len(set(sw)), roi_median_price=float(r[:, 0].mean()), roi_ci=ci[:, 0].round(4).tolist(),
                                      margin_term=float(r[:, 1].mean()), miscalibration=float(r[:, 2].mean()),
                                      band_matched=float(r[:, 3].mean()), beyond_band=float(r[:, 2].mean()-r[:, 3].mean()),
                                      shopping=float(r[:, 4].mean()-r[:, 0].mean()), clv=float(clv.mean()) if len(clv) else None, clv_n=len(clv))
        results[name] = out
    return dict(alpha=alpha, family=len(family), results=results)

def main():
    family, report = [], []
    nba = prepare(load_nba(), MIN_BRANDS)
    c0 = linebook(nba, 'NBA')
    nba = [e for i, e in enumerate(nba) if i in c0 and not e.update(c0=c0[i])]
    nfl = prepare(load_nfl(), 1)
    c0 = linebook(nfl, 'NFL')
    nfl = [e for i, e in enumerate(nfl) if i in c0 and not e.update(c0=c0[i])]
    for name, ev in (('NBA', nba), ('NFL (closing line, calibration only)', nfl)):
        ev.sort(key=lambda e: e['t'])
        p = walk_forward(ev, ['C2', 'C3'], [ev[0]['league']])
        keep = np.isfinite(p['C2'][:, 0])
        ev = [e for e, k in zip(ev, keep) if k]
        preds = {'C0': np.array([[e['c0'], 1-e['c0']] for e in ev]), 'C1': np.array([e['p1'] for e in ev]),
                 'C2': p['C2'][keep], 'C3': p['C3'][keep]}
        evaluate(name, ev, preds, family, report)
    soccer = sorted(prepare(load_soccer(), MIN_BRANDS), key=lambda e: e['t'])
    p = walk_forward(soccer, ['C2', 'C3', 'C4'], LEAGUES)
    keep = np.isfinite(p['C2'][:, 0])
    for league in LEAGUES:
        m = keep & np.array([e['league'] == league for e in soccer])
        ev = [e for e, k in zip(soccer, m) if k]
        preds = {'C1': np.array([e['p1'] for e in ev]), **{k: p[k][m] for k in ('C2', 'C3', 'C4')}}
        evaluate('Soccer '+league, ev, preds, family, report)
    result = finish(report, family)
    print(json.dumps(result, indent=1, default=float))

if __name__ == '__main__':
    main()
