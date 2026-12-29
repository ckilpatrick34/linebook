# Kilbook

Our own NFL and college football lines beside the Vegas line, with every pick locked before kickoff and graded in public.

## What runs by itself

`.github/workflows/live.yml` runs twice an hour:

1. **Retrain.** Rebuild every rating from all finished games.
2. **Price.** Set our spread and total for the next eight days and fetch the DraftKings line (via ESPN).
3. **Lock.** Write each game that kicks off within six hours to `data/ledger.jsonl`. Nothing can be locked after kickoff.
4. **Grade.** Settle finished picks at the locked line and price, and record closing line value.
5. **Publish.** Commit `data/`, which redeploys the site.

Rows in the ledger are chained by hash. `python -m kilbook.ledger` checks the chain, and every run checks that the ledger only grew.

## Does it beat Vegas?

Rules, models and flag sizes were fixed on older seasons ([protocol](docs/PROTOCOL.md)), then scored once on newer ones.

| Flagged picks | Old seasons | New seasons | ROI, new | Verdict |
|---|---|---|---|---|
| NFL spreads, 3+ apart | 217-175-15 (55.4%) | 171-141-6 (54.8%) | +5.1% | Ahead twice, could still be luck (likely range 49-60%) |
| NFL totals, 2+ apart | 394-343-1 (53.5%) | 342-338-7 (50.3%) | -3.4% | No edge |
| College spreads, 6+ apart | 339-374-12 (47.5%) | 322-310-16 (50.9%) | -2.7% | No edge |
| College totals, 5.5+ apart | 279-274-5 (50.5%) | 237-209-6 (53.1%) | +1.4% | No steady edge |

Break-even is 52.4%. On average the closing line was closer than ours in every market. The tests used the quarterbacks who actually started; live lines use projected starters.

The model is a Kalman filter that tracks hidden team and quarterback strength and learns from scores, efficiency and *past* closing lines. Boosted trees, ridge stacks, an online expert mix and the TabPFN foundation model were tested too. None beat it by more than 0.02 points on the old seasons, so the simplest one is used.

## Run it

```
pip install -r requirements.txt pytest
python -m pytest
python -m kilbook.live      # one pass of the loop
```

Research scripts in `research/` also need scikit-learn, lightgbm and tabpfn.

Data: [nflverse](https://github.com/nflverse), [SportsDataverse](https://github.com/sportsdataverse/cfbfastR-data), ESPN. The earlier Linebook project is on the `linebook-archive` branch.

## Betting early, and other sports

NBA, college basketball, NHL, MLB and WNBA are priced from ESPN's results and sportsbook lines (`kilbook/daily.py`). NHL win chances are then adjusted for goalies, shots and rest (`kilbook/nhl_out.py`): on three unused seasons that made them about as accurate as the closing line, which is not enough to beat its price. No market in any
sport has passed the test in `docs/GOAL.md` yet. Every test, including the failures, is in `docs/RESEARCH.md`.

NBA totals and college basketball flags lock as soon as a line is posted, as a live test. They are unproven.
Football markets that failed their tests (NFL totals, college football) are priced but no longer flagged.
Since December 23, 2026, college football spreads also learn from every play and passer (`kilbook/cfb.py`): 12.15 points off on average over 2,390 unseen games, against 12.29 before and 11.83 for Vegas.

**Price picks** (`kilbook/shop.py`) are a separate live test. They compare Kalshi and Bovada with Pinnacle's no-vig price and lock a bet that is
at least 1.5% cheap after fees. The rules are in [RESEARCH.md](docs/RESEARCH.md), section 8. They stopped themselves on December 29, 2026: after 100 results they were worth 2.8% less than they cost.

To refresh a sport: `research/fetch_espn.py` collects games, `research/daily_sports.py` tunes and scores, `research/snapshot.py`
freezes the result into `kilbook/state` and `kilbook/config.json`.

**The learner** (`kilbook/learn.py`) watches every price near fair, learns which ones Pinnacle's last price agrees with, refits itself each pass, and
keeps six versions competing (and six more for posted offers), replacing the weakest about weekly. A version may only post picks while its practice bets pass the check in [RESEARCH.md](docs/RESEARCH.md), section 9.

**Setting our own price** (`kilbook/post.py`) is a paper test of posting offers on Kalshi instead of taking them, using Pinnacle as the fair price. Rules in
[RESEARCH.md](docs/RESEARCH.md), section 11.

**Refitting** (`kilbook/refit.py`): changed copies of the settings behind the daily-sport lines compete on new games. One takes over only after being clearly closer to the closing
line on games it had never seen. Rules in [RESEARCH.md](docs/RESEARCH.md), section 28; standings in `data/refit.json`.
