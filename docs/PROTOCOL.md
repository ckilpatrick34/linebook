# Evaluation protocol (written before any model was scored)

- **Data**: every NFL game 1999-2026 from nflverse, with closing spread and total. Real spread/total prices exist from 2006.
- **Walk-forward only.** A game's prediction may use only games played on earlier days. The game's own Vegas line is never an input to our line.
- **Development seasons: 2010-2019.** All hyperparameters, features, model choice and the flag threshold are picked here.
- **Holdout: 2020 through 2026 week 15.** Scored once, after the choices above are frozen. Every candidate's holdout score is reported, not just the winner's.
- **Choice rule**: lowest mean absolute error on development seasons. Simpler model wins ties within 0.02 points.
- **Flag threshold**: gap (points) between our line and Vegas with the best development ROI among 1.0-5.0 having at least 300 bets.
- **Grading**: bets settle against the closing line at the recorded closing price (-110 if missing). Break-even at -110 is 52.38%.
- **Honesty rule**: the site says whether the holdout beat the vig, whatever the answer.

## College (FBS) — added before any college model was scored

- **Data**: FBS games 2006-2025, results and median closing line across books (SportsDataverse). Games against FCS opponents are ignored (changed during development: giving all FCS teams one shared rating corrupted early-season ratings).
- **Development seasons 2013-2019, holdout 2020-2025.** The 2026 season is not in the archive, so it is not part of the holdout.
- Only games between two FBS teams with a closing line are scored. No price data exists, so every bet is graded at -110.
- Candidates: the fused, market-only and score-only versions of the same filter. Same choice rule.
- Flag threshold: same rule, searched over 1.0-7.0 points.

## Amendment, after development scoring and before any holdout scoring

No college threshold made money on development seasons. Picking the least-bad one would be meaningless, so: where no
threshold has a positive development ROI, the flag is the smallest gap that marks at most 15% of development games, and
the site labels it "disagreement only, no edge found in testing". TabPFN used one estimator and the latest 1,500 games
because it runs on a CPU.
