# NBA model harness (phase 1: data, evaluation, baselines)

Goal (Carson, Dec 14 2026): an NBA model whose pregame home-win probabilities beat the Vegas
closing line on its own. This folder holds the data, an honest walk-forward harness and simple
baselines. No model tuning beyond the baselines has been done. Research only; nothing here places orders.

## Files

| File | Purpose |
| --- | --- |
| `fetch.py` | Downloads ESPN monthly scoreboards and per-game odds into `~/.cache/linebook-nba` (not committed). No API key. |
| `build_dataset.py` | Builds `data/nba_games.csv` (committed, ~1.2 MB) from the cache. |
| `data/nba_games.csv` | One row per completed NBA game, 2020-21 through 2026-27 (to Dec 13 2026), with closing moneyline, spread, total. |
| `linebook_model.py` | Faithful Python port of the Linebook score model (`api/slate.mjs:32-59`, `:130-144`). |
| `parity_check.py` | Runs the JavaScript extracted from `api/slate.mjs` and the port on identical inputs and compares. |
| `elo.py` | Plain Elo and margin-of-victory Elo with fixed constants. |
| `metrics.py` | Brier, log loss, proportional vig removal, calibration, paired bootstrap, secondary paper bets. |
| `harness.py` | Walk-forward evaluation, per season, with paired CIs vs the close. |
| `sanity.py` | Known-good / known-bad checks. |
| `diagnostics.py` | Phase-2 screen: closing-line residuals by rest/back-to-back and other schedule splits. |
| `crosscheck.py` | Compares the table with Sportsbook Reviews Online and the johnson-lee-v0 ESPN archive. |
| `test_nba.py` | pytest / unittest tests. |
| `results/baseline_results.json` | Output of the baseline run committed with this change. |

## Data sources and what "close" means

Primary source: ESPN public JSON (no key).

* Schedule, teams, final scores, neutral site, season type:
  `https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?limit=1000&dates=YYYYMM`
* Odds per game:
  `https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{id}/competitions/{id}/odds?limit=100`
  Each provider record can carry `open`, `close` and `current` moneylines and spreads.

The book behind the chosen close changes by season because ESPN changed providers:

| Season | Chosen close (games) | What it is |
| --- | --- | --- |
| 2020-21 (warm-up only) | DraftKings `current` 1035, consensus `current` 136 | ESPN stored no open/close labels before 2022-23; `current` on a finished game is the last pregame quote ESPN kept. |
| 2021-22 | DraftKings `current` 1318, consensus `current` 5 | same |
| 2022-23 | ESPN BET `close` 1255, DraftKings `current` 65 | ESPN BET close label |
| 2023-24 | DraftKings `close` 1255, ESPN BET `close` 64 | DraftKings close label |
| 2024-25 | ESPN BET `close` 1321 | ESPN BET close label (DraftKings absent from ESPN that season) |
| 2025-26 | DraftKings `close` 1060, ESPN BET `close` 261, ESPN BET `current` 1 | |
| 2026-27 (to Dec 13) | DraftKings `close` 370 | |

Selection order per game: DraftKings close, ESPN BET close, DraftKings current, consensus current,
ESPN BET current (`build_dataset.py`, `ORDER`). Live-odds providers and model providers (accuscore,
numberfire, teamrankings, betegy) are never used. ESPN gives no timestamp for open/close labels
("open/close label only; publication time unavailable" in the johnson-lee-v0 archive), so the close is
ESPN's labelled closing quote, not a quote we can place at a specific minute before tip.

Quality rule: a pair whose raw implied probabilities sum to less than 1.015 is treated as corrupt.
This replaced four 2022 Finals games where ESPN's DraftKings `current` pair was e.g. -140/+145
(sums below 1) while SBR and ESPN consensus show about -165/+140.

Spread: home spread from the same book and field. Some 2022-23 ESPN BET `close` spread fields hold
the spread price (-110) instead of the line; when |spread| > 40 the same book's `current` spread is
used. 1 game has no spread.

Cross-checks (`crosscheck.py`):

* Sportsbook Reviews Online season pages (book not named) for 2020-21, 2021-22, 2022-23 (through
  Jan 16 2023 only): 1170/1171, 1322/1323 and 664/664 games matched on ET date + teams; final scores
  agree on 100% of matched games. Mean absolute difference in no-vig home probability vs our close:
  0.0127, 0.0093, 0.0122. Close Brier SBR vs ours: 0.2162 vs 0.2159, 0.2098 vs 0.2097, 0.2234 vs 0.2225.
* johnson-lee-v0/NBA-Games-Outcome (MIT) closing moneylines, 2023-24 to 2025-26, DraftKings then
  ESPN BET: 3940 joined games, identical pair on 3940 (100%). Same ESPN endpoint, so this checks our
  extraction rather than ESPN itself.
* SBR has no 2023-24 or later pages (the archive index ends at 2022-23), so later seasons rest on ESPN only.

Excluded: preseason, postponed/unscheduled games, All-Star and Rising Stars games (non-franchise teams).
NBA Cup group games and the Cup championship (neutral site) are kept because ESPN lists them as regular season.

## Evaluation protocol

* Day = America/Chicago calendar day, the same day Linebook uses (`api/slate.mjs:5-6`). Every
  prediction uses only results from earlier CT days. No NBA team plays twice on one CT day in this
  data (tested), so day batching cannot hide a doubleheader ordering problem.
* 2020-21 is warm-up history. Evaluation: 2021-22 through 2026-27 to date, 6,975 games, every one with a close.
* Benchmark: closing moneylines with vig removed proportionally, p_home = q_home / (q_home + q_away).
* Reported: Brier, log loss, calibration tables, paired difference (model - close) with a game-level
  bootstrap 95% CI and a CT-day cluster bootstrap 95% CI (4,000 resamples, fixed seed).
* Secondary, paper only: flat 1-unit bets at the closing prices with vig when model EV > 0.

Baselines:

* `linebook`: current Linebook logic, refit each CT day on the previous 365 CT days, including its own
  ridge / win-curve selection on earlier validation slices. Port parity vs the JavaScript: max |dp| 1.1e-15
  over 187 predictions on 30 days, identical ridge and curve choices.
* `elo`: K=20, home advantage 100 Elo, 25% reversion to 1500 between seasons.
* `mov_elo`: same plus the FiveThirtyEight margin-of-victory multiplier.
* `blend_*`: 50/50 market + model. Diagnostic only: it uses the close, so it cannot be the standalone model.

Known deviation: the live endpoint asks ESPN for scoreboards by CT date string, while ESPN buckets by
US/Eastern date, so the live history window can differ by late games on one boundary day. The port uses CT days.

## Reproduce

```
python research/nba/fetch.py            # optional, rebuilds the cache
python research/nba/build_dataset.py    # optional, rebuilds data/nba_games.csv
python research/nba/harness.py --paper --json research/nba/results/baseline_results.json
python research/nba/sanity.py           # ~15 min, mostly Linebook refits
python research/nba/parity_check.py
python research/nba/diagnostics.py --predictions preds.csv
python -m pytest research/nba -q
```

## Baseline results (committed run, `results/baseline_results.json`)

Evaluation 2021-22 through 2026-27 (to Dec 13 2026), 6,975 games. Difference = model Brier - close Brier;
negative would favour the model. CI = paired game bootstrap 95%.

| Season | n | Close Brier | Linebook | diff [95% CI] | Elo | diff [95% CI] | MOV Elo | diff [95% CI] |
| --- | ---: | ---: | ---: | --- | ---: | --- | ---: | --- |
| 2021-22 | 1323 | 0.2097 | 0.2229 | +0.0132 [+0.0082, +0.0181] | 0.2292 | +0.0195 [+0.0135, +0.0260] | 0.2272 | +0.0175 [+0.0118, +0.0236] |
| 2022-23 | 1320 | 0.2178 | 0.2281 | +0.0104 [+0.0047, +0.0162] | 0.2306 | +0.0128 [+0.0064, +0.0194] | 0.2306 | +0.0129 [+0.0066, +0.0194] |
| 2023-24 | 1319 | 0.1997 | 0.2139 | +0.0142 [+0.0094, +0.0190] | 0.2194 | +0.0197 [+0.0142, +0.0256] | 0.2182 | +0.0185 [+0.0132, +0.0243] |
| 2024-25 | 1321 | 0.2011 | 0.2135 | +0.0125 [+0.0075, +0.0174] | 0.2207 | +0.0196 [+0.0134, +0.0261] | 0.2185 | +0.0174 [+0.0114, +0.0237] |
| 2025-26 | 1322 | 0.1974 | 0.2085 | +0.0111 [+0.0059, +0.0160] | 0.2159 | +0.0186 [+0.0119, +0.0250] | 0.2110 | +0.0136 [+0.0077, +0.0198] |
| 2026-27 | 370 | 0.2085 | 0.2312 | +0.0227 [+0.0099, +0.0357] | 0.2369 | +0.0284 [+0.0160, +0.0408] | 0.2362 | +0.0277 [+0.0152, +0.0402] |
| All | 6975 | 0.2053 | 0.2181 | +0.0128 [+0.0105, +0.0151] | 0.2239 | +0.0186 [+0.0158, +0.0215] | 0.2219 | +0.0166 [+0.0139, +0.0194] |

50/50 blends (diagnostic only): market+Linebook 0.2088 (+0.0035 [+0.0024, +0.0047]),
market+MOV Elo 0.2101 (+0.0048 [+0.0034, +0.0061]). Both are worse than the close alone.

Log loss, all games: close 0.5962, Linebook 0.6264 (+0.0301 [+0.0247, +0.0356]), Elo 0.6396
(+0.0434 [+0.0369, +0.0498]), MOV Elo 0.6357 (+0.0394 [+0.0331, +0.0457]).

Secondary paper betting at closing prices with vig, flat 1 unit, model EV > 0:
Linebook -5.86% ROI (5,798 bets), Elo -6.83% (5,850), MOV Elo -6.21% (5,828).

Sanity checks (`sanity.py`): all 11 pass. Close fed as a model gives difference exactly 0.
Flipping results from a CT day onward leaves earlier and same-day predictions unchanged for all three
baselines. Changing closing prices leaves baseline predictions unchanged. A final-score leak
(0.99/0.01, Brier 0.0001) and a noisy leak (0.8/0.2, Brier 0.0400) are flagged; honest baselines are not.
An Elo whose ratings include the game's own result is caught by the perturbation test.

## Phase 2: injuries, player ratings, rest (Dec 14 2026)

| File | Purpose |
| --- | --- |
| `injuries.py` | Fetches official NBA injury report PDFs (`ak-static.cms.nba.com/referee/injury/`) into `/workspace/nba-data/injury` (not committed), parses them with `pdftotext -layout`, and writes `data/nba_injuries.csv.gz`: for each game, the rows of the last report whose printed header time is strictly before tip. |
| `fetch_boxscores.py` | Caches ESPN game summaries (player minutes and box stats) in `/workspace/nba-data/box` (not committed). |
| `ratings.py` | Walk-forward player ratings: game-level ridge plus-minus on minute shares with a learned Game Score per 48 prior, refit daily on earlier CT days (lam 30, half-life 365 days, 730-day window). |
| `features.py` | Availability-adjusted team strength, rating value lost to Out/Doubtful players, Questionable weighted by a walk-forward play probability, rest and back-to-back. `leak_*` columns use actual minutes and are for the upper-bound diagnostic only. |
| `models.py` | (a) base logit + k * injury delta, (b) + rest terms, (c) walk-forward logistic regression; disagreement-vs-residual slope. |
| `phase2.py` | Runs everything; validation 2021-22..2024-25 (all choices made there), test 2025-26 + 2026-27 (reported separately). Writes `results/phase2_results.json`. |
| `test_phase2.py` | Parser, slot, selection, rating, feature and model tests. |

Report format: hourly files `YYYY-MM-DD_HHPM` (header HH:30) until 2025-12-21; 15-minute files
`YYYY-MM-DD_HH_MMPM` from 2025-12-22. Times are Eastern. The header time printed inside the PDF is the as-of time.

Run order: `fetch_boxscores.py`, `injuries.py fetch`, `injuries.py build`, `phase2.py`, `sanity.py --phase2`.
Set `OMP_NUM_THREADS=1` (many small solves; BLAS threading slows them down badly).
