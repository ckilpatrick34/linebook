# Research log

Every test, written down before it is run. Newest at the bottom.

## 1. Football at the close (2026-12-21)
See `docs/PROTOCOL.md`. NFL spreads: ahead on both old and new seasons, not proven. NFL totals and college: no steady edge.

## 2. College football at the open (2026-12-22)
Frozen model against opening lines. Totals, 4+ apart: +8.3% ROI on 2013-2019, +4.1% on 2021-2025, CLV +1.71 and +0.83 points.
Spreads: losing at every gap. The threshold rule was written after seeing the new seasons. Locked live from 2026-12-22.

## 3. NBA, college basketball, WNBA, NHL, MLB at the open (written 2026-12-22, before any scoring)
- **Data**: ESPN results with opening and closing lines, from the 2022-23 season on. Openers start around autumn 2023.
- **Model**: the same fused filter, one rating per team (MLB also one per starting pitcher). NHL and MLB sides use the
  moneyline, turned into an expected margin.
- **No leaks**: a game is priced with results through two days earlier, because openers are often posted the day before.
- **Old seasons** (tuning, thresholds): NBA, college basketball, NHL 2023-24 and 2024-25; WNBA and MLB 2024 and 2025.
- **New seasons** (scored once): NBA, college basketball, NHL 2025-26 and 2026-27 to date; WNBA and MLB 2026.
- **Bets**: at one book's opening line and price (DraftKings, else ESPN BET, else the first listed).
- **Settings**: lowest error on old seasons from 40 random samples. **Flag**: the gap with the most total profit on old
  seasons, at least 200 bets. If no gap made money, the market has no edge and is not scored as a candidate.
- **Pass**: the "expected to be profitable" test in `docs/GOAL.md`.
- Ten markets are being tried (two per sport), so one or two may look good by luck. Closing line value is the guard:
  lucky results do not move it.
- Cleaning, fixed before scoring: opening spreads and totals priced outside -160 to +140 are alternate lines and are dropped.

### Results
- **NBA spreads: fail.** No gap made money on old seasons, so new seasons were not scored.
- **NBA totals: fail.** Flag 2.52+. Old: 604-472-4, +6.6% ROI, CLV +2.20. New: 381-357, -1.5% ROI, CLV +1.51 (95% low +1.26).
  The line moves toward us, but not by enough to have paid. Worth following live as an unproven market.
- **MLB moneylines: fail.** Flag 0.34+ runs. Old: 893-805, +6.1% ROI. New: 327-310, +1.6% ROI, CLV +0.19 runs. This met the test
  as first written, but at the closing price those bets were worth -1.0% each (95% range -1.4% to -0.6%): the new wins were luck. The value rule was added to
  `GOAL.md` after seeing this, and it applies to everything.
- **MLB totals: fail.** Flag 0.48+. Old: 1192-900, +6.0%. New: 543-569-50, -7.4% ROI, value -2.5%.
- **NBA totals on the value measure**: +4.0% old, +1.6% new (95% low +0.6%), against a -1.5% result. Still a fail, but the best lead here.
- **Why old seasons flatter us**: from autumn 2023 to 2025 most openers are ESPN BET's, which moved far more than DraftKings' do now.
  ESPN BET is gone from the feed. Edges tuned on it should be expected to shrink.
- **NHL moneylines: fail.** Flag 0.12+. Old: 743-850, +10.4% ROI. New: 541-538, +1.9% ROI, but value -1.8%.
- **NHL totals: fail.** Flag 0.57+. Old: 154-111, +2.4%. New: 167-131, -1.2%. (Value reads high for hockey totals because it ignores
  the price attached to the closing number, so it is not used there.)
- **WNBA spreads: fail.** Flag 2.04+. Old: 128-109, +2.5%. New: 60-50, +3.6% ROI, value +0.4% (range includes zero, under 200 bets).
- **WNBA totals: fail.** Flag 1.28+. Old: 194-146, +8.6%. New: 117-108, -0.8% ROI, value +0.9% (range includes zero).
- **College basketball spreads: fail.** Flag 1.87+. Old: 1548-1342-34, +1.8%, value -0.9%. New: 1164-1048, -0.2% ROI, value +1.0% (95% low +0.4%).
- **College basketball totals: fail.** Flag 5.1+. Old: 266-216-1, +4.8%, value +1.6%. New: 315-298, -2.2% ROI, value +2.2% (95% low +0.9%).
- **College football totals at the open (test 2), on the value measure**: +3.2% on 2013-2019 but -0.75% on 2021-2025 (95% range up to +0.1%). The
  341-284 record was better than the prices deserved. Downgraded from lead to unproven.

**Summary: ten markets tried, none passes.** Three beat the closing price on unseen games without profiting: NBA totals and
college basketball spreads and totals. They are flagged live at the open, labelled unproven. Everything else is priced but not flagged.

## Open ideas, not yet tested
1. Forward test of the three markets above. Judge at 300 graded flags each, on value and ROI. No rule changes before then.
2. Injuries (NBA), known before the opener. Rest days are in test 6. Needs live testing.
3. Goalies (NHL): use the confirmed starter, already collected as `home_sp` and `away_sp`.
4. (Done, test 4.) Soccer.
5. (Done, test 4.) Price attached to the closing number.

## 4. Softer markets at the open (written 2026-12-22, before any scoring)
Idea: bookmakers spend less effort on small leagues, so their first numbers should be easier to beat.
- **Markets (six)**: women's college basketball spreads and totals; college baseball moneylines and totals; soccer match result
  (home, draw or away) and totals, pooled over 13 leagues: Premier League, Championship, League One, La Liga, Bundesliga, Serie A,
  Ligue 1, Eredivisie, Primeira Liga, Super Lig, MLS, Liga MX, Brazil Serie A.
- **Old and new**: women's basketball old 2023-24 and 2024-25, new 2025-26 and 2026-27 to date. College baseball old 2024 and 2025,
  new 2026. Soccer old is before 2025-07-01, new is from then on. New games are scored once.
- **Basketball and baseball model, bets and lag**: exactly as in test 3.
- **Soccer model**: closing prices are turned into the two teams' expected goals (Poisson, bookmaker's cut removed by the power
  method). The same filter rates each league's teams on goal difference and on total goals, from those closing expectations and the
  scores. Our expected goals then give a chance for each result and each total. A bet is flagged when chance times price minus 1 passes a threshold.
- **Settings**: lowest error on old seasons from 40 random samples, as before.
- **Flag, changed from test 3**: the threshold with the most total *value at the closing price* on old seasons, at least 200 bets, and only if
  old seasons also show positive value and positive ROI. Reason: test 3 showed that picking on old profit mostly picks luck.
- **Pass**: `docs/GOAL.md`. With tests 1 to 3 this makes about twenty markets tried, so a single pass still needs live confirmation.
- **Fixed before scoring**: ESPN keeps no opening draw price, so soccer result bets are on home or away only. Closing totals now carry
  their price (a total of 6.5 with the over favoured counts as a little more than 6.5) when working out value; ratings are unchanged.
  Opening quotes that are not a possible market (chances adding to under 100%, or moving more than 25 points by the close) are dropped.
- **Data repair before new games were scored**: ESPN stores college baseball's closing moneylines with the teams swapped (they
  correlate -0.99 with the openers, and predict worse than chance). They are swapped back and the old seasons rerun.

### Results
- **College baseball: fail**, both markets lost on old seasons; the bookmaker's cut is about 8%. New season not scored.
- **Soccer results: fail.** Lost on old games at every threshold. New games not scored.
- **Soccer totals: fail.** Edge 15%+. Old: 113-89, +12.4%. New: 57-67, -10.4% ROI, value -0.5%.
- **Women's college basketball spreads: fail** on old seasons. New not scored.
- **Women's college basketball totals: no flag under the rule above** (value at the close -4.7%), so new seasons were not scored.

## 5. Women's college basketball totals against results (written 2026-12-22, before scoring new seasons)
- **Why a second look**: on old seasons our number missed by 12.97 points, the opener by 13.04 and the close by 12.99, and flagged
  picks won 983-771 at 1.76+ apart, more often the larger the gap. The line hardly moves, so the close is no better a judge than we
  are, and value at the close cannot show an edge. Only results can. This was noticed on old seasons only; 2025-26 and 2026-27 are unseen.
- **Test**: settings unchanged. Flag 1.76+, the gap with the most profit on old seasons. New seasons scored once, twice over: at the
  opening line, and at the closing line at one book's closing price (same gap rule against that line).
- **Pass**: the route in `docs/GOAL.md` for bets made at the close, since value cannot be used: win rate's 95% range above break-even at
  the closing line, 200+ bets, old seasons profitable too. The opening result is reported but cannot pass by itself.
- This is about the twenty-first market or variant tried.
- **Result: fail.** New seasons at the open 375-380 (-5.4% ROI), at the close 364-378 (-6.6%). The old 983-771 record was luck or a softer book.

## 6. Predicting the opening line's move (written 2026-12-22, before fitting)
- **Idea**: in 2025-26 and 2026-27 our NBA total and college basketball flags beat the closing price without profiting. So learn the move
  itself (close minus open), which is far less noisy than results, and bet the opener when the predicted move is worth more than the price.
- **Inputs, all known when the line opens**: our gap on both markets, the opening spread and total, opening prices, days of rest, games played,
  neutral site, time of season. **Models**: ridge, and small gradient-boosted trees; the better one on 2025-26 (trained on earlier seasons) is kept.
- **Check**: trained through 2025-26, applied to 2026-27 to date, against the present gap rule at the same number of bets.
  Bets are those whose predicted value is above 1%. Those games were already used in test 3, so this can only earn a **live test**, never a pass.
- **Typo guard, set by reasoning and not by results**: some recorded openers are errors (wrong team favoured, or 7+ points off). A bet is skipped
  when the opener is more than 5 points (spread) or 9 points (total) from our own number, or favours the other team by 3+ on each side.

### Result (college basketball only; NBA had too few bets to tell and keeps its rule)
Ridge won on spreads and totals. Each season below was priced by a model trained only on earlier ones, with the typo guard.
- **Spreads**: 434-380, +2.2% ROI (95% range -4.5% to +9.0%), value +4.3%. Without the guard it read 572-444, +7.9%: much of that was bad openers.
- **Totals**: 794-672, +3.5% ROI (95% range -1.7% to +8.8%), value +4.8%. By season: 2025-26 +5.1%, 2026-27 -0.4%.
- **Not a pass**: those games were already used and the ranges include losing. It replaces the gap rule in the live test from 2026-12-22.
  At that point no flag had been graded. Rows locked by this model carry a `move` field in the ledger; the 11 college basketball flags locked
  earlier used the old rule and are judged apart from it.
- **Judge** at 300 graded flags per market, on value at the close and ROI. The first real question is whether the opening price can be had at all.
- **2026-12-22, first night live**: the loop looked every 30 minutes. One total the model wanted (FDU at Indiana) opened at 155.5 and was 150.5
  when first seen, so it was not bet. The loop now looks every 10 minutes. Betting rules unchanged. Report the share of wanted bets missed this way:
  results measured at the true opener overstate what can be had.

## 7. Line shopping: bet the book that is out of line (written 2026-12-22, before any scoring)
- **Idea**: stop out-guessing the market. Take the middle of many books as the true chance and bet a single book whose price is better than
  that by enough to cover its cut. Published evidence: Kaunitz, Zhong and Kreiner, "Beating the bookies with their own numbers" (arXiv 1710.02824).
- **Data**: games with 7+ books listed (2022-23 and 2023-24; ESPN lists one book after that). NBA, college basketball, NHL, MLB, 13 soccer leagues.
- **Fair chance**: each book's cut is removed by the power method; the fair chance is the median of all the *other* books. Spreads and totals
  only compare books on the same number, with at least five others there.
- **Bet**: the best price in the game and market if chance times price minus 1 is between the threshold and 10%. Above 10% is treated as a stale
  or in-game quote, not a bet. Same book may not be in its own fair chance. One bet per game and market.
- **Old**: games before 2023-07-01 choose the threshold from 1, 2, 3, 4 and 5% (most profit, 200+ bets, all sports pooled). **New**: 2023-07-01 on, scored once.
- **Pass**: new ROI above zero with its 95% range above zero. ESPN does not time-stamp quotes, so a pass still needs the live version, where
  every price is fetched at the same moment.

### Result
- Threshold 3%, chosen on old games (1,409 bets, +2.6% ROI; return rose with the size of the edge). **New: 718-805, 1,543 bets, +0.3% ROI, 95% range
  -5.7% to +6.2%. Fail.** Break-even after the bookmaker's cut is better than any market but far under the 5.6% the prices promised, probably
  because ESPN's quotes are not time-stamped: ESPN BET's "good" prices lost 33%.

## 8. Line shopping live against Pinnacle (rules written 2026-12-22, before any pick)
- **Fair chance**: Pinnacle's two-way price at the same number and moment, cut removed by the power method.
- **Where we bet**: Kalshi (asking price plus its 7% x P x (1-P) taker fee, $100+ on offer) and Bovada. DraftKings only reaches us through
  ESPN and may lag, so it is not bet.
- **Bet**: worth 1.5% to 10% more than it costs, chance between 15% and 85%, best one per game, locked at once and flagged. NBA, college basketball,
  NHL, NFL, college football.
- **Judge**: the main measure is value at Pinnacle's last price before the start, at our number (last look is 6 to 21 minutes before; if Pinnacle
  stops listing our number, the last price it showed, with its time in the ledger). Pass at 300 graded bets if average value and ROI are both above zero
  and value's 95% range excludes zero. If value holds at 100 bets but ROI does not, keep going; if value's range is below zero at 100, stop it.
- First look: the typical price at every book was 4.5% worse than fair. In five looks over seven minutes at 89 games, Kalshi had 4 to 6 offers
  worth 1%+ and one worth 2%+; Bovada had none.

## Retired flags (2026-12-22)
NFL totals (-3.4%), college football spreads (-2.7%) and totals (negative on old seasons), and college football totals at the open (-0.75% at the closing
price) failed their tests and are no longer flagged. Their lines and unflagged record continue. Still flagged as live tests: NFL spreads, NBA totals at the
open, college basketball by the line-move model.

## 9. The learner: a rule that rewrites itself (written 2026-12-22, before it has any data)
Section 8 only learns from bets it makes. The learner watches every Kalshi and Bovada price from 1% too dear to 10% too cheap, and learns which ones
Pinnacle's last price before the start later agrees with.
- **Watched**: the first time a game, market, side and book reaches each half-percent step of edge.
- **Outcome**: worth at Pinnacle's last price, at the same number. Dropped if that price was last seen over 60 minutes before the start. Luck on the field
  does not enter, so it learns from far fewer games than wins and losses need.
- **Model**: ridge regression (penalty 25; intercept and edge not penalised) on edge, league, market, book, main or alternate number, and log hours to
  the start. Refitted every pass on finished games only, once 200 prices from 100 games are in.
- **Paper bets**: the prediction is written down when the price is seen and never revised. The first price per game predicted to be worth +1% or more is its bet.
- **Going live**: checked at every 150th finished paper bet, on all of them. It bets for real on the site ("learned" rule, own record) while its average worth
  is above zero with 99% confidence and above the section 8 rule's (first price per game at 1.5%+) over the same games' period. It is switched off at any later check that fails.
- **Section 8's own stop**: at 100 graded or more, if worth is below zero with 95% confidence, it stops locking new picks. Now automatic.
- Being worth more than its price at Pinnacle's close is strong evidence, not proof, of profit. Its live picks are also graded on results.

### Amendment, 2026-12-22 15:42 UTC, before the learner had one finished price
- **Why**: an early look at 29 open section 8 picks. They were worth +3.2% on average when locked and -0.5% at Pinnacle's 15:20 price. On the biggest gaps
  Pinnacle had moved to Kalshi, not the other way. Section 8's rule and its stop at 100 stay as written.
- **Added to the learner**: what each price is worth if the middle of Kalshi's bid and ask is right (only when they are 4 cents apart or less), as a second
  "edge" with its own unpenalised weight, plus whether it was available. It also watches prices worth +1% or more by Kalshi's middle, even if Pinnacle puts them as low as -10%.
- Everything else in section 9 is unchanged. The outcome is still Pinnacle's last price.

### Amendment, 2026-12-22 18:04 UTC: the learner's design evolves too (2 finished prices, no predictions made)
- **Versions**: six at a time. Each has its own inputs, ridge penalty, memory (how fast old prices fade) and betting threshold. The first is section 9's model as written.
  Every version writes its own prediction beside each price when it is seen. Predictions are never revised.
- **New input**: how far Pinnacle's price for that number moved since the last look (45 minutes or less ago), toward or away from the bet. The early look
  at section 8's picks suggested its sudden moves are the trap.
- **Replacement**: at most every 7 days, and only after 300 more finished prices. The version with the worst average worth among those with 75+ finished paper bets,
  or one older than 14 days with under 20, is retired unless it is live. Its replacement is a changed copy of the best one: 20 random changes are fitted on the
  oldest 70% of finished prices and the best on the newest 30% is born. That test only picks which to try. **Its own record starts at zero.**
- **Bar, stricter than before**: version k at its j-th check (every 150 finished paper bets) needs average worth above zero at one-sided error 0.01 / (k(k+1) j(j+1)), so
  trying versions forever still leaves at most a 1% chance that any useless one ever goes live. It must also beat section 8's rule over the same period.
- **Posting**: one version at a time, the live one with the highest lower bound. A failed check switches it off.

### Correction, 2026-12-22 18:10 UTC: prices Pinnacle stops listing (sections 8 and 9; no pick graded on it, no prediction made)
- **Flaw**: when a line moves far, Pinnacle drops the old number. Such prices were frozen at the last one seen or thrown out. Those are the biggest moves,
  so both tests looked better than they were.
- **Fix**: read the chance off the numbers still listed (straight line on the bell-curve scale through the nearest nine). Checked by hiding listed
  numbers and guessing them: average miss 0.3 points of chance on basketball totals, 0.6 on basketball spreads and 0.9 on football totals up to 1.5 points away;
  0.5, 1.7 and 1.8 at 2 to 3 points; bias under 0.15 throughout. Trusted up to 3 points past the last listed number on spreads and 6 on totals.
- **Not used** for football spreads (misses of 3 to 6 points) or hockey (biased by 3 to 6). Those still use the last price seen, or are dropped, as before.

## 10. Setting the price instead of taking it (written 2026-12-22, before any price was downloaded)
- **Idea**: every test so far paid somebody else's price plus a fee. On Kalshi, studies of tens of millions of trades find that people who post prices earn what
  people who accept them lose, about 2 points a trade in sports ([Becker 2026](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7217640),
  [CEPR 2026](https://cepr.org/voxeu/columns/economics-kalshi-prediction-market)), and that most buyers want "yes". But on game winners a new poster's
  edge may be nil after fees. So: spreads and totals where Kalshi charges posters nothing (MLB totals, MLB run lines, NHL totals).
- **Data**: Kalshi's own one-minute history of bid, ask and trades, with real start times and opening totals from ESPN.
- **Bet**: at a set time before the start, post one offer on a fixed contract at the current best price, leave it until the start, then cancel. No changes.
- **Filled only if** a later trade before the start goes at least a cent through our price, or the other side bids up to it. A trade at exactly our price does not count,
  since others were in line first. This keeps the bad fills and drops many good ones.
- **Settled** at Kalshi's result. Return is per dollar at risk. No fee for posting, as Kalshi lists these series today.
- **Choices, made on older games only**: sell yes or buy yes; the strike nearest the opening total, or 2 (MLB) or 1 (NHL) higher; posted 6, 3 or 1 hours before;
  at the best price or a cent better. MLB run line: each team's "wins by over 1.5". At least 300 fills. Highest lower bound of the 95% range wins, one rule per series.
- **Older**: MLB before 2026-06-01, NHL 2025-26. **Unseen**: MLB from 2026-06-01, NHL 2026-27. Scored once, grouped by game.
- **Pass**: unseen return above zero, 95% range excluding zero, 200+ fills, and older games profitable too. A pass goes to a live paper test, not to a claim of profit.

### Result: fail, all three
| Series | Chosen on older games | Older | Unseen |
|---|---|---|---|
| MLB totals | sell yes, 2 above the opener, 1 h before, a cent better | -0.7% on 421 | +1.1% on 460 (-5.7 to +7.8) |
| MLB run line | buy yes on "wins by over 1.5", 3 h before | **+12.5%** on 726 (+3.8 to +21.2) | **-7.6%** on 872 (-15.9 to +0.8) |
| NHL totals | buy yes at the opener, 1 h before, a cent better | +2.2% on 753 | +1.1% on 174 (-13.9 to +16.0) |

- **Why** (older games only, each fill against the price just before the start): filled offers had lost 0 to 0.7 cents, unfilled ones would have gained 1 to 2.
  An offer left standing is taken when the news is against it. The strict fill rule makes this look somewhat worse than it is.

## 11. Posting with a fair price in hand, live on paper (written 2026-12-22, before any order)
- **Idea**: post only where Pinnacle says the price is good, and pull the offer when that changes. Section 10 had no fair price to go by.
- **Order**: every pass (about 15 minutes), for each game and market (moneyline, spread, total) in the five leagues of section 8, the one Kalshi contract and side where
  joining the best posted price is worth most by Pinnacle's price at that number, after Kalshi's posting fee (0.0175 x P x (1-P), nothing on NHL totals and spreads where
  Kalshi lists none), if that is +2% to +10%, Pinnacle's chance is 15% to 85%, and Kalshi's bid and ask are 10 cents apart or less. One order per game and market at a time.
- **Pulled** at the next pass and posted again only if it still qualifies. Dead at the start.
- **Filled only if** Kalshi's one-minute history shows a trade at least a cent through our price while the order stood, as in section 10. One fill per game and market.
  Fills at exactly our price are counted separately, for information only.
- **Judge**: worth at Pinnacle's last price before the start, averaged by game. Checked at every 150th game with a fill: pass if above zero at one-sided error 0.01 / (j(j+1)) at
  check j. Stop if, at 150 or later, it is below zero with 95% confidence. A pass still needs positive results on the field over 300 games before it is called profitable.
- Paper only: no picks on the front page and nothing in the ledger until it passes.

### Correction to sections 9 and 11, 2026-12-22: prices graded against themselves
- **Flaw**: a price first seen in the last look before the start was "graded" at that same look, so it was always worth exactly what we thought. That hit 9 of 68
  finished prices in the learner and 5 of the first 9 fills in the posting test, whose +0.8% average became -4.1% on the 4 graded properly.
- **Fix**: a grade needs a Pinnacle price seen after the bet. Old rows that fail this are blanked. Nothing new is watched or posted in the last 25 minutes, since it could not be graded.
- **First clear live finding** (59 properly graded prices, 14 games): worth -2.1% on average (-3.1 to -1.2) against a promised +0.1%. When Pinnacle and Kalshi
  disagree, Pinnacle has tended to move to Kalshi.

## 12. A learner for posting (written 2026-12-22, before any of its data)
- **Idea**: section 11 trusts Pinnacle's price alone. Let competing versions learn which posted offers turn out well *given that somebody took them*.
- **Scouts**: beside section 11's offers, a paper offer on each side of each game and market, at the contract nearest an even chance, joining the best price, if worth
  -5% to +10% by Pinnacle. Same fill rule, pulled every pass. They are only for learning and do not count in section 11's test.
- **Learning**: exactly section 9's machinery: six versions with their own inputs, refitted every pass once 200 graded fills from 100 games are in, predictions frozen when the offer is
  posted, one replaced about weekly, paper bets judged at every 150th at the same rising bar (its own 1% error budget). The rule to beat is posting at 1.5%+ by Pinnacle.
- Paper only. A version that passes still needs 300 games of positive results before anything is called profitable.

## 13. Follow Kalshi at slower books (written 2026-12-23, before any of its data)
- **Finding behind it** (live data to 2026-12-23 01:25 UTC, 53 games, 111 numbers): when Kalshi's middle price and Pinnacle disagreed, Pinnacle then moved 1.04 times the gap
  towards Kalshi (95% range 0.78 to 1.32): totals 1.46, spreads 0.59, moneylines 0.21, hockey none. Sections 8, 9 and 11 trust Pinnacle, the slower of the two; everything
  they watched has been worth -2.9%. Caveats: one evening, mostly college basketball, and only numbers those tests chose to watch.
  Outside evidence points the same way: Seslija (SSRN 7804442) and Ng et al. (SSRN 5331995).
- **Not on Kalshi itself**: taking there costs about 2.5 cents in fee and spread, more than is left to gain, and offers we post on the side Kalshi favours have been worth -2.3% once taken (22 games).
- **Rule**: fair chance = middle of Kalshi's bid and ask (4 cents apart or less), at the same number or read off its nearby numbers by section 9's method. Bet on paper at Bovada, or at
  DraftKings as ESPN reports it, when that price is worth +1.5% to +10%, the chance is 15% to 85%, Pinnacle can price the number too, and the start is over 25 minutes away.
  The best one per game, market and book, kept from the first time seen. Leagues as in section 8.
- **Judge**: worth at Pinnacle's last price before the start (seen after the bet, within an hour of the start), averaged by game, each book on its own. Checked at every 50th game: pass if above zero
  at one-sided error 0.005 / (j(j+1)) at check j; stopped if below zero with 95% confidence at a check. Results on the field are kept too, and a pass still needs
  300 graded games with positive results before anything is called profitable.
- **Could the price be had?** ESPN may show DraftKings late, which would make old prices look good. So each bet notes whether the same price or better was still shown at the next look,
  10 or more minutes later, and a book only passes if the bets that lasted are also above zero on average.
- **Already seen**: section 9 holds 7 Bovada prices that Kalshi liked, worth +0.5% (-3.2 to +4.2). They do not count here.
- Paper only: nothing on the front page or in the ledger until it passes.

### How often (checked 2026-12-23, before the first bet)
- Late evening, 502 Bovada and DraftKings prices could be compared: none was worth +1.5% by Kalshi, the best +1.3%, the average -4.6% (the bookmaker's margin).
- Over 8.5 hours of the day before, three of section 9's Bovada prices would have qualified, in 57 games. So expect a few a day per book and weeks, not days, to reach 50 games.

## 14. A model that picks winners on its own (written 2026-12-23, before scoring)
- **Asked for**: a model that predicts who wins without help. Every other rating here also learns from old closing lines. This one never sees a price of any kind.
- **Inputs**: final scores, home field, days of rest, and for the NFL starting quarterbacks and expected points added; for baseball the starting pitchers.
- **Model**: section 1's Kalman ratings with the line signal switched off, giving an expected margin and how sure it is. A small logistic regression turns that, plus rest (days since last game,
  second night in a row), into a win chance. Ratings learn after every result; the regression is refitted on every pass.
- **Chosen on old seasons only** (by log loss, one setting at a time): NBA, men's and women's college basketball and NHL 2024 and 2025; MLB and WNBA 2024 and 2025; NFL 2010 to 2019; college football
  2012 to 2019. Earlier games only warm the ratings up.
- **Scored once on**: NBA, college basketball and NHL seasons 2026 and 2027 to date; MLB and WNBA 2026; NFL 2020 to 2026; college football 2020 to 2026. Those seasons have
  been used for betting tests, never for this question. So this tests forecasting, not a claim of profit.
- **Reported**: share of winners picked, log loss and calibration, beside always picking the home team and picking the closing favorite on the same games. Also, for information, the return from
  betting every pick at the closing moneyline, and only those where our chance times the payout is over 1.05.
- **What counts as good**: beats "always home" with 95% confidence, and is honest (games called 70% are won about 70% of the time). Expected: a little below the closing favorite. If it is not above
  the favorite, the site must say so.

### Results of test 14 (scored once, 2026-12-23)
| Sport | Games | Right | Always home | Same games: us / closing favorite | Log loss: us / market | Every pick at the close | Only "value" picks |
|---|---|---|---|---|---|---|---|
| NFL | 1,909 | 65.2% | 53.7% | 65.3 / 66.7 | .629 / .607 | -2.4% | -12.3% |
| College football | 5,156 | 71.2% | 58.4% | 71.3 / 73.1 | .547 / .525 | no prices | no prices |
| NBA | 1,745 | 67.2% | 54.4% | 67.3 / 68.1 | .608 / .583 | -2.8% | -16.0% |
| Men's college basketball | 8,921 | 75.6% | 69.3% | 71.3 / 72.4 | .538 / .516 | -4.2% | -15.4% |
| Women's college basketball | 8,609 | 79.7% | 65.1% | 78.2 / 77.9 | .448 / .442 | -3.6% | -7.6% |
| NHL | 1,979 | 54.4% | 51.9% | 54.7 / 57.5 | .680 / .672 | -9.0% | -10.5% |
| MLB | 2,471 | 54.8% | 52.8% | 54.8 / 57.3 | .686 / .679 | -5.1% | -5.9% |
| WNBA | 352 | 65.9% | 54.8% | 66.1 / 70.4 | .603 / .582 | -5.0% | -12.2% |

- **Verdict**: a real forecaster in six sports. NHL and MLB do not clearly beat always picking the home team. Chances are close to honest, a little too sure in college.
- **Not a betting edge**: the market's log loss is lower everywhere. Betting where we disagree most lost the most, so disagreement mostly means we are missing something.
- Closest to the market: women's college basketball, where few games are priced (916) and we picked as many winners as the favorite.

## 15. Deep model on player box scores, against the line (written 2026-12-23, before training)
- **Idea**: every rating so far sees only final scores. Give modern models what actually happened: each player's box score in every game (free from SportsDataverse), for the NBA and men's and
  women's college basketball, seasons 2023 to 2027.
- **Models**: (1) a transformer that reads each team's last ten games and its ten likeliest players; (2) boosted trees on about 80 hand-made numbers (shooting, turnovers, rebounds, pace, who has been
  missing, how rested, how concentrated the scoring is); (3) the Kalman ratings, with and without old lines. Each predicts margin and total. Only games before the day count, and nothing about who actually suited up.
- **Against the line**: a small ridge regression learns, from predictions on seasons each model had not trained on (2024 and 2025), how much of each model's disagreement with the line comes true.
  It bets when that makes the price worth over 2%.
- **Cells**: 3 leagues x spread and total x opening and closing line = 12 looks at the data. One fixed design, no tuning on results after the first run.
- **Rehearsal** on 2024 and 2025 (regression fitted on one, scored on the other). **Check** on 2026 and 2027 to date. Those seasons are spent by earlier basketball tests, so they can reject a cell but cannot prove one.
  A cell goes on to a live paper test only if, on the check, 200+ bets have ROI above zero, the bets are worth more than zero at the closing line (opening bets) or ROI is above zero with z of 2.64 (closing
  bets; 0.05 / 12), and the rehearsal was positive too.
- **Also reported**: share of the line's own error explained by the models, which is what "knowing something Vegas does not" means.
- **Expected**: no gain at the close. A 2026 study of 198,144 football matches found boosted trees added nothing to Pinnacle. The hope is the opening line and women's basketball.

## 16. Selling "yes" on player props (written 2026-12-23, before downloading any prices)
- **Idea**: on Kalshi, casual buyers want a player to go over, so "yes" is a little dear. The side that posts an offer and waits has the edge, not the side with the better forecast.
  Outside evidence: resting "no" on every 2025-26 NBA prop made +1.65 cents a contract, buying "yes" the same way lost 2.0 (A. Traders' study, simulated and fitted to the same games);
  sellers of NBA and NFL props came out ahead of buyers after fees (H. Cosentino); sellers of longshots made money in 2025, less each quarter since (Anar Capital). Kalshi lists no posting fee on these props.
- **Rule, taken from those studies and fixed here**: three hours before the start, on every listed line whose bid and ask are 10 cents apart or less and whose ask is 5 to 95 cents, offer to sell "yes" one cent
  below the lowest ask (at the ask if the gap is only a cent). Leave it until the start, then pull it. Hold what was taken until it settles, at the settled value: players who sit out settle at a "fair price", not 0 or 1.
- **Counted as taken only if** a later trade went at least a cent above our price, or someone bid our price or more, before the start (section 10's rule).
- **Data**: every NBA (points, rebounds, assists, threes), NHL (points, goals, assists) and NFL (receiving, rushing and passing yards, receptions) prop settled from 2026-11-02 to 2026-12-22. All of it is later than those studies. Scored once.
- **Judge**: cents per contract, grouped by game, for the three sports. Pass: 100+ games (NFL 60+), above zero with z of 2.4 or more (0.05 / 3, two-sided). A pass goes to a live paper test, as filled offers in a
  real queue can be worse than in this simulation.
- **For information**: the same rule on the "yes" side, by price band, and what filled offers earned against offers nobody took.

### Results of test 15 (scored once, 2026-12-23)
Bets at the opening line on the check seasons (2026 and 2027 to date), with 95% ranges. "Worth" is what the bet would earn if the closing line were exactly right.
| Cell | Bets | ROI | Worth at the close | Rehearsal ROI (2025, 2024) |
|---|---|---|---|---|
| Men's college totals | 1,963 | +7.7% (3.5 to 11.9) | +2.9% (2.3 to 3.4) | -0.7%, +4.0% |
| Men's college spreads | 2,022 | +3.7% (-0.5 to 7.8) | +2.4% (1.8 to 3.0) | +8.9%, +7.2% |
| Women's college spreads | 736 | +7.0% (0.1 to 13.8) | +2.0% (0.8 to 3.2) | +4.5%, +6.5% |
| Women's college totals | 660 | +4.8% (-2.5 to 12.0) | -2.4% | +5.8%, +7.1% |
| NBA totals | 561 | -2.3% | +2.8% | +2.2%, +1.3% |
| NBA spreads | 281 | -0.4% | -2.4% | -4.3%, -4.3% |

At the closing line nothing passed: men's +1.3% and -2.1%, women's -2.0% and +3.6%, NBA -6.5% and +4.5%, all within luck.
- **Go on to a live test**: men's totals and spreads, women's spreads. (Men's totals lost slightly in one of its two rehearsals and were ahead over both together, +1.3%; the rule did not say how to treat that, so it is noted here.)
- **Tried to break it**: both check seasons are positive for all three; larger predicted edges earned more; for men's totals the line then moved our way 66% of the time and against us 20%; the old
  ratings alone earned +0.7% on men's totals, so the gain comes from the player data. Blind betting on overs lost 5.7% and on unders 3.4%.
- **Weak points**: these seasons were already used by earlier tests, so this is not proof. The same bets at the closing number earned nothing (+0.1%, -3.4%, +1.1%): the edge is the opening price alone, and it
  has to be there when we look. In 2024 and 2025 the bets won but were worth nothing at the close, which I cannot explain. Sportsbooks cut limits on people who beat openers.

## 17. The deep model, live (written 2026-12-23, before its first bet)
- **Frozen**: networks and trees trained on every game to 2026-12-21, three of each; the regression against the line fitted on 2024 to 2027 predictions made without seeing those games. They are not retrained during the test.
- **Each day** a job rebuilds every team and player history from box scores up to two days before each game and predicts the next two days. **Every 15 minutes** the loop looks for lines posted since its last look.
- **Bet** (one unit, on the public ledger, marked as a test): when a line we had not seen before appears at DraftKings, at the number and price shown then, not the recorded opener, if that price is worth over 2%.
  Men's spreads and totals, women's spreads. One bet per game and market, first look only.
- **Judge** on worth at the closing line, checked at every 100th graded bet, all three together: pass if above zero at one-sided error 0.01 / (j(j+1)) at check j; stop if below zero with 95% confidence at a check.
  "Proven live" still needs docs/GOAL.md: 300+ graded, positive ROI, and closing line value above zero with 95% confidence.

### Results of test 16 (scored once, 2026-12-23): fail
| Offers to sell "yes" | Lines | Taken | Games | Cents per contract taken | Not taken, would have made |
|---|---|---|---|---|---|
| NBA | 60,361 | 29,854 | 343 | -0.68 (-1.37 to +0.01) | +1.34 |
| NFL | 26,065 | 14,276 | 104 | -1.03 (-2.58 to +0.53) | +0.85 |
| NHL | 35,753 | 17,231 | 359 | -0.26 (-1.40 to +0.88) | +0.67 |

- The edge reported for last season is gone this season. Held at the same price, every line together would have made about nothing; the ones somebody takes are the worse half, as in tests 10 and 11.
- Offering to buy "yes" did no better (-0.28, -0.60, +0.12). Of 36 price bands and 22 series and sides looked at, the best were noise-sized. None goes further.

### Nightly review, 2026-12-23 08:40 UTC
- **Do we see lines in time for section 17?** Mostly. In 90 saved boards, 72 men's college lines appeared while we were watching: 86% of spreads and 92% of totals were still at ESPN's recorded opener
  (average distance 0.14 and 0.19 points), about 20 hours before the game. Nothing says how long ESPN itself takes to show a line.
- **Why test 15's rehearsal bets won but were worth nothing at the close** (partly answered). In 2025 nearly every opener was ESPN BET's, and its bets were worth about nothing in 2026 too (+0.1% on totals,
  +0.5% on spreads); DraftKings openers were worth +4.5% and +3.9% that season. Women's openers equalled the close in 44% to 72% of games, at a wider margin. The 2024 men's openers were mostly DraftKings, and that stays unexplained.
- **Warning**: this season so far (all DraftKings) the men's totals bets were worth only +0.5% (-0.7 to +1.7), against +4.5% last season; men's spreads +1.7% (0.6 to 2.8), women's spreads +5.7% (3.4 to 8.1).
  The totals edge may be fading. These are looks at a sample already scored, so no rule changes: section 17 decides.
- **Live so far**: no deep picks, as almost no college lines were posted overnight and there are no games until December 27. Winner model 9-1 (it expected 73%; the favorite also went 9-1). Price picks 26-21, +2.0 units, but worth -2.4%.
  Posting test -4.0% over 31 games. Learner 316 prices from 71 games, not predicting yet. Following Kalshi: 2 bets, none graded. Too few new games to re-measure Kalshi's lead.
- **No new test tonight**: the open question that matters is section 17, and it needs games.

### Bowl games, checked 2026-12-23 (a look back, not a test; no rule changes)
The current college football ratings against the closing line, 2013 to 2026. Bowls in the data start with the 2023 season (first written here as 2021, corrected the same day).
| | Games | Our miss | Vegas's miss | Our side |
|---|---|---|---|---|
| Spreads, regular season | 9,906 | 12.75 | 12.25 | 4339-4352 |
| Spreads, bowls | 143 | 13.09 | 11.78 (1.31 better, 0.45 to 2.17) | 65-61 |
| Spreads, bowls, 6 or more apart | 40 | 16.50 | 11.59 | 16-23 |
| Totals, bowls | 143 | 13.09 | 13.32 | 74-54 |

- The settings were chosen on part of these seasons, so our numbers are if anything flattering.
- Likely reason (not tested): players sitting out, transfers and coaching changes, which the ratings cannot see. A big gap in a bowl mostly means we are missing something.
- Bowl totals look better, but this is one of ten or so slices looked at after the fact. It is an idea for a live test, not a finding.
- The site now says so on bowl games. College football carries no flags.
- **Chaptiv** (a separate app) shows our line beside Vegas from `data/board.json` on `main`. A test now protects the parts it reads.

## 18. A more accurate college football line, from play-by-play (written 2026-12-23, before downloading any past season)
**Why**: our line misses by about 0.5 points a game more than Vegas in the regular season and 1.3 in bowls. The ratings learn only from scores and closing lines. Free play-by-play (ESPN via sportsdataverse, 2004 on, updated daily)
also says how well each team really played and who threw the passes.
**This is a test of accuracy, not of betting.** Our line never sees the closing line, or any line, of the game it is pricing. Beating the current line does not mean beating Vegas, and brings back no flags.
**Seen so far**: only the column names of the 2026 file, and the current line's own accuracy in the bowl table above.
**Candidates**, each using only games finished on an earlier day:
- A: the current ratings, unchanged.
- B: A plus two things the filter already supports for the NFL: a third signal after each game (its efficiency, turned into points) and a rating for each passer. The passer assumed for a game is the one with the most dropbacks in the team's
  last game, because that is all we would know live. What the filter learns after the game uses who really played.
- C: B's number corrected by a boosted-tree model on passing and rushing efficiency for and against, success rate, special teams, turnover luck, a change of passer, rest, week, neutral site and bowl.
**Seasons**: settings chosen on 2008-2020. One candidate chosen on 2021-2023, separately for spreads and totals. Then 2024, 2025 and 2026 to date are scored once. Nothing is changed after that.
**Pass**: average miss smaller than A's on the scored seasons, with the 95% range of the paired difference below zero, and smaller in at least two of the three seasons. Spreads and totals are judged separately.
**Also reported**: the miss against Vegas on the same games, bowls alone, and the share of games on the right side of the closing line (interest only).
**If it passes**: it becomes our college football line on the site, labelled from that day. Old ledger rows stay as they are. The winner model (section 14) and every live betting test are untouched.
**Amendment, before anything from 2024 on was scored**: three settings of B stopped at the edge of the range allowed, so the range was widened and tuning carried on from there, still on 2008-2020 only.
First choice, for the record (average miss, 2021-2023): spreads A 12.680, B 12.576, C 12.558, Vegas 12.233; totals A 12.638, B 12.631, C 12.687, Vegas 12.408.
Final choice after the wider tuning, frozen before scoring (average miss, 2021-2023): spreads B 12.554, C 12.535, so C; totals B 12.630, C 12.684, so B.

### Results of test 18 (scored once, 2026-12-23): spreads pass, totals fail
| | Games | Current line | New line | Vegas close | New minus current (95% range) |
|---|---|---|---|---|---|
| **Spreads, 2024-2026** | 2,390 | 12.295 | **12.148** | 11.828 | **-0.147 (-0.270 to -0.023)** |
| 2024 | 798 | 12.686 | 12.458 | 12.068 | -0.228 (-0.446 to -0.010) |
| 2025 | 808 | 12.167 | 11.969 | 11.823 | -0.198 (-0.408 to +0.011) |
| 2026 to date | 784 | 12.028 | 12.017 | 11.590 | -0.010 (-0.226 to +0.205) |
| Bowls | 101 | 11.511 | 11.205 | 10.488 | -0.306 (-0.864 to +0.253) |
| **Totals, 2024-2026** | 2,390 | 12.611 | 12.633 | 12.483 | +0.022 (-0.031 to +0.074) |

- **Spreads**: better on average and in all three seasons, so it goes live. About a third of the gap to Vegas is closed (0.47 to 0.32 points). This season's gain is almost nothing, so expect less than the average.
- **Not a betting edge**: its side of the closing line went 1165-1180 (49.7%). College football still carries no flags.
- **Totals**: no better, so the current totals stay.
- **Bowls**: still 0.7 points a game worse than Vegas. Nothing here knows who is sitting out. That needs news about players, the next idea worth testing.
- **Live** from the first update after this was merged on 2026-12-23: `kilbook/cfb.py` prices the coming games a few times a day into `data/cfb_ours.json`. If that file is missing or over three days old, the plain ratings are used.
  The live code gives the tested 12.017 on this season's 784 games. Picks locked earlier keep the line they were locked with.

**Bug fix to sections 11 and 12, 2026-12-23**: after a gap of about 100 minutes between looks, asking Kalshi about every standing order at once went over its limit of 10,000 prices, and would have kept failing. Requests are now sized to fit.
No log checked shows this happening live; it turned up in a rehearsal. No rule changes.

## 19. Who is playing: a more accurate NBA spread (written 2026-12-23, before any scoring)
**Why**: our NBA spreads sit about 2.4 points from Vegas on average, and our ratings do not know who is out. They also swing after a game that stars missed, because they learn from that game's line and score as if everyone had played.
**This is a test of accuracy, not of betting**, as in section 18. NBA totals are in a live test and are not touched.
**How**: each player gets a value per minute from box scores (points, shooting, rebounds, assists, steals, blocks, turnovers, fouls), pulled towards average when he has played little. A team's strength on a night is its available players' usual
minutes, scaled to a full game, times their values. What counts is tonight's strength against the strength of the lineups our rating has been learning from.
**Candidates**: A, the current line. B, A plus one number times that difference. C, B plus a small boosted-tree correction that also sees minutes missing, starters missing and rest.
**Who counts as available**: anyone who played for the team in its last 15 games, minus those who did not play tonight. Live, the second part has to come from ESPN's list of players who are out.
**The weak spot, stated now**: past games tell us who did not play, not who was known to be out beforehand. So the result is also given with a random 25% of the absences hidden from the model, and it has to pass that way too.
**Seasons** (named by the year they end): settings chosen on 2023 and 2024, B or C chosen on 2025, then 2026 and 2027 to date are scored once. These seasons were used for betting tests before; the current line's average miss on them has not been looked at next to this idea.
**Pass**: average miss smaller than A's with the 95% range of the difference below zero, with all absences known and with 25% hidden, and smaller in both scored seasons.
**If it passes**: it becomes our NBA spread on the site, using ESPN's list. Because that list is not what was tested, the old and new lines are both recorded for every game, and the change is undone if after 200 games the new one is not ahead.

Choice frozen before scoring: C (average miss on 2025: A 10.934, B 10.865, C 10.843, Vegas 10.616).

### Results of test 19 (scored once, 2026-12-23): fail
| Absences | Seasons | Games | Current line | New line | Vegas close | New minus current (95% range) |
|---|---|---|---|---|---|---|
| All known | 2026 and 2027 | 1,741 | 11.233 | 11.104 | 10.915 | -0.129 (-0.222 to -0.037) |
| All known | 2027 to date | 425 | 11.043 | 10.912 | 10.667 | -0.131 (-0.308 to +0.045) |
| 25% hidden | 2026 and 2027 | 1,741 | 11.233 | 11.154 | 10.915 | -0.079 (-0.162 to +0.003) |
| 25% hidden | 2027 to date | 425 | 11.043 | 11.055 | 10.667 | +0.012 (-0.143 to +0.166) |

- **Verdict**: knowing who is out closes about 40% of the gap to Vegas, but only if nearly all absences are known. With a quarter hidden it misses the bar twice, so the site's NBA line stays as it was.
- Not a betting edge either way: 852-889 against the closing line.
- What decides it is how many absences ESPN really lists before the game. That was never tested, and past lists are not kept anywhere we found.

## 20. The same NBA line, run silently on real injury lists (written 2026-12-23, before its first game)
**What**: in the last hour before each NBA game, `kilbook/nba_out.py` writes down our real spread and what test 19's frozen model would have said, using ESPN's list of players who are out. Day-to-day players are taken to play. Traded players do not count for their old team.
Nothing is shown on the site and nothing is bet on it. The model is frozen; the live code gives the tested numbers when replayed over history, apart from All-Star games, which it leaves out.
**Decision, once, at 300 finished games**: it replaces our NBA spread if its average miss is smaller than the real line's and its average distance from the closing line is smaller with the 95% range of the difference below zero. The distance is used because
300 results are too noisy to settle a tenth of a point, and in every season checked the closing line was closer than ours. Otherwise it is dropped.
**Also reported**: the share of rotation players who sat out that were on the list.

### Nightly review, 2026-12-24 08:45 UTC
- **Health**: 54 updates in 24 hours, longest gap 30 minutes; every job step works; no past game missing a box score.
- **Kalshi leads Pinnacle, seen again on new games** (section 13's finding, re-measured only on prices since 2026-12-23 01:25 UTC: 25 games, 125 numbers): Pinnacle then moved 0.96 of the gap towards Kalshi (0.64 to 1.16); first time 1.04.
  Following it at slower books, on paper: Bovada 20 bets on 9 games, worth +4.2%; DraftKings 12 on 5, worth -0.1%. Far too few to judge; the check is at 50 games each.
- **Silent NBA line, first night**: all 15 games written down before tip-off and finished. Average distance from the closing line 1.37 points against 2.31 for our real line; average miss 16.4 against 16.5 on a wild night. 285 games to go.
- **Others**: deep model 2-0, worth +1.7%, almost no new college lines over the holiday. Winner model 32-13 (71.1%, it expected 72.9%); on the 16 games with a price it and the favorite were both right 87.5% of the time. Price picks 34-28, +1.1 units, but worth -2.2%.
  Posting test 53 games, worth -3.5%. Learner 587 prices from 96 games, 4 games short of starting to predict. Flags 15-6, average closing line value +1.5: a good start on far too few games.

## 21. Goalies and shots in the NHL line (written 2026-12-24, before downloading any past goalie or skater box score)
**Why**: our hockey chances are the weakest against Vegas of any sport we rate, and the ratings know neither tonight's goalies nor who has been outshooting whom. ESPN lists each team's expected starting goalie before the game.
**Accuracy, not betting**, as in sections 18 and 19. What is judged is the chance shown for each NHL game. No flags come back.
**How**: from public box scores, each goalie's saves above average per shot, pulled towards average when he has faced few, and older games counting less; and each team's share of the shots, adjusted for opponents. What counts for a goalie is the difference from
the goalies his team's rating has been learning from.
**Candidates**: A, the current chance. B, A plus the goalie difference times one number. C, a logistic regression on A, the goalie difference, the shot-share difference and rest.
**Seasons** (named by the year they end): everything is chosen on seasons before 2026 with odds in our history, the last of them kept to choose between B and C. Then 2026 and 2027 to date are scored once. They were used for betting tests before.
**Pass**: average log loss below A's with the 95% range of the difference below zero, and below A's in both scored seasons, using the goalie who started; and again with a random 10% of the starters replaced by the team's other goalie,
because the expected starter is not always the one who plays.
**If it passes**: it goes live as our NHL chance, using ESPN's expected starters, with old and new both written down for every game and the change undone if after 300 games the new one is not ahead. If only the first part passes, it runs silently first, like section 20.

**Test 21, a broken first scoring (2026-12-24)**: the choice was C, frozen in `research/nhl_goalies.json` (log loss on 2025: A .66534, C .65900, Vegas .65688). It was then scored on 2026 and 2027 while none of those games had been matched to a goalie or shot record,
so C ran on the old rating and rest alone: .6744 against A's .6755 (-.0011, -.0047 to +.0025) on 1,979 games. The missing match was printed before the score, and I ran the score anyway in the same command. That is my mistake, and it means these seasons have now been looked at once.
**What happens next, written before the cause is known**: the matching is fixed without looking at any result, and the frozen C is scored again exactly as it is, with no new choices. Both scores are reported. Because it is a second look,
passing now only earns a silent live run, not a place on the site.

### Results of test 21 (scored 2026-12-24): passes on a second look, so it runs silently first
The cause of the broken first scoring: from the 2025-26 season the league's file lists cities instead of full team names. Teams are now matched by abbreviation, every game of both seasons is matched, and the scoring stops itself if under 98% are. The frozen model was not changed.
| | Games | Current chance | New chance | Vegas close | New minus current (95% range) | Winners picked: current, new, Vegas |
|---|---|---|---|---|---|---|
| 2026 and 2027 | 1,979 | .6755 | **.6701** | .6721 | **-.0054 (-.0091 to -.0017)** | 56.9%, 57.4%, 57.2% |
| 2026 | 1,394 | .6826 | .6781 | .6807 | -.0045 (-.0090 to +.0000) | 55.6%, 55.7%, 55.5% |
| 2027 to date | 585 | .6587 | .6512 | .6516 | -.0075 (-.0137 to -.0014) | 60.0%, 61.2%, 61.2% |

With 10% of the starters swapped it is the same to the fourth decimal.
- **Tried to break it**: changing any later game, or tonight's result, does not change tonight's chance. Most of the gain is shot share (.6743 to .6704); goalies add .0003, rest .0024. Our current chances were also too bold.
- **Not shown to beat Vegas**: new minus Vegas is -.0020 (-.0054 to +.0015).
- **Betting, looked at after the fact and in several ways, so only a hint**: at ESPN's opening prices with an edge over 2%, 907 bets made +9.6% (+2.6 to +16.5), but were worth +0.2% at the close; at closing prices 741 bets made +6.4% (-1.4 to +14.3).
  A real edge at the opener should also show at the close, so luck is the likelier reading. It gets a clean live test below instead.

## 22. The NHL chance, live but silent (written 2026-12-24, before its first game)
**What**: `kilbook/nhl_out.py` writes down our real chance, test 21's frozen chance and both moneyline prices when we first see a price for a game, and again in the last hour before it, with ESPN's expected goalies. An unannounced goalie counts as his team's usual ones.
Replayed over the scored seasons it is within half a percent of the tested chance in 99.7% of games. Nothing is shown on the site or bet.
**Accuracy, decided once at 500 finished games** (last look): it replaces our NHL chance if its average log loss is lower and its average distance from the closing chance is smaller with the 95% range of the difference below zero. Otherwise it is dropped.
**Betting, decided once at 300 paper bets**: one unit at the first price seen on the side it says is worth over 2%, never two on a game. It earns flags only by the rules in docs/GOAL.md: return above zero, and worth at the closing line above zero with its 95% range. Winning while worth nothing at the close does not count.

## 23. The frozen NHL chance on three seasons nobody here has used (written 2026-12-24, before downloading them)
**Why**: test 21 passed only on a second look, and its betting numbers were looked at after the fact. ESPN still has closing prices from many sportsbooks for the seasons ending 2020, 2021 and 2022. We have never downloaded or scored those. (No opening prices exist that far back; three probes of a few
games each only counted how many books are listed.)
**What**: test 21's model exactly as frozen: same settings, same four weights, same current rating (A) with the settings used on the site today. Season 2019 only warms up the ratings and the goalie and shot form, from scores and box scores. Its goalie is the one who started.
The weights were fitted on later seasons (2023 and 2024), so this asks whether the pattern holds at another time, not whether it could have been known then.
**Question 1, accuracy**: average log loss of the new chance minus the current one, all three seasons together. Pass: the 95% range is below zero, and it is lower in at least two of the three seasons. If it passes, the new chance goes on the site by section 21's original terms:
old and new both written down for every game, and undone if after 300 games the new one is not ahead. Section 22 keeps running for that, and for its betting question.
**Question 2, beating Vegas**: one unit on whichever side the new chance says is worth over 2% at the closing price. The price is the middle one of all books listed, so no shopping. Pass: 200+ bets and a return whose 95% range is above zero. One look, this rule only.
**Also reported, not judged**: the new chance against the closing chance, the return at the best listed price, and each season.
**Check before scoring, as a separate step**: at least 98% of games matched to box scores and at least 95% with closing prices, seen without looking at any result.
**Cleaning rule, added before any scoring**: several books in ESPN's old hockey odds (DraftKings, Bet365, Unibet, Betfair, BetStars, Betradar) give prices whose two chances add up to about 0.8. Those are 60-minute prices, where a tie after regulation loses, not full-game moneylines.
Test 23 uses a book's prices only if the two chances add up to between 1.005 and 1.08, for the closing chance, for what the current rating learns from, and for bets.
**It also explains an old result**: in section 3 the hockey moneylines made +10.4% on the old seasons and failed on the new ones. 99% of the 2024 prices used there were 60-minute prices, so that +10.4% was never real. The verdict (fail) stands. The seasons scored since (2026, 2027) and the prices the site sees now are
all full-game prices, so tests 21 and 22 are not affected, except that 2023 and 2024 were used to fit test 21's weights with a slightly noisy closing chance.

### Results of test 23 (scored once, 2026-12-24): accuracy passes, beating the closing price fails
Coverage was checked first: 98.8%, 100% and 99.8% of games matched; at least 99.6% priced.
| Season | Games | Current chance | New chance | Vegas close | New minus current (95% range) |
|---|---|---|---|---|---|
| **All three** | 3,562 | .6631 | **.6599** | .6592 | **-.0032 (-.0060 to -.0004)** |
| 2020 | 1,210 | .6805 | .6800 | .6800 | -.0004 (-.0054 to +.0045) |
| 2021 | 951 | .6619 | .6590 | .6558 | -.0029 (-.0075 to +.0017) |
| 2022 | 1,401 | .6489 | .6431 | .6435 | -.0058 (-.0106 to -.0010) |
- **Accuracy: pass**, lower in all three seasons, so the new chance goes on the site. It is level with the closing line: new minus Vegas +.0007 (-.0021 to +.0035).
- **Beating the closing price: fail.** 1,785 bets at the middle price returned -0.1% (-5.4 to +5.2). At the best listed price, not judged, 2,366 bets returned +1.2% (-3.4 to +5.8). Being as good as Vegas does not pay for the bookmaker's cut.
- **Looked at afterwards, not a test**: with Vegas's closing chance held fixed, how much does our shot share add? In probit units per shot: +.0125 (+-.0085) in 2020-22, +.0100 (+-.0073) in 2023-25, +.0135 (+-.0121) in 2026-27. Three separate stretches, the same size.
  Playing the night after a game also hurts more than the price says (-.095 +-.079 outside the seasons it was fitted on). About half of our disagreement with the closing line comes true. So the price does miss something; the question is whether it misses enough.

## 24. Shot quality on top of the closing line, NHL (written 2026-12-24, before downloading any play-by-play)
**Idea**: the last finding used only shots on goal. Play-by-play says where every shot came from and the score at the time. Better measures of who controls play may add more to the closing chance than counting does.
**How**: for each team, a running, opponent-adjusted difference per game in one of: shots on goal (as now); unblocked attempts at five-on-five; expected goals at five-on-five; expected goals in all situations; the last three also counted only while the score is within a goal.
Three speeds of updating. The chance is Vegas's closing chance (middle of the sane books) moved by that measure and by rest, each times one number.
**Choices**: measure, speed and the two numbers all come from 2023, 2024 and 2025, picking the lowest log loss when each season is predicted from the other two. One final version.
**Scored once** on 2020, 2021, 2022, 2026 and 2027 to date together. These seasons have been used to look at shot counts, so they can reject this but a pass still needs new games.
**Question 1, does it know something Vegas does not**: log loss below the closing chance's, with the 95% range below zero.
**Question 2, does it pay**: a unit on any side it says is worth over 1% at the closing price. Pass: 200+ bets with the 95% range of the return above zero, at the middle price. The best listed price (2020 to 2024, when there were several) and the opening price (2026 and 2027) are reported, not judged.
**If question 1 passes**: it runs silently in section 22's log from that day, with bets on paper at the first and last prices seen and at the best of the prices we can read (DraftKings, Bovada, Pinnacle, Kalshi with its fee).
**Before scoring, separately**: at least 98% of games must have play-by-play.

### Results of test 24 (scored once, 2026-12-24): both questions pass, on seasons that were not fully clean
Chosen on 2023-25: expected goals in all situations, the fastest of the three speeds, .0955 per expected goal and -.1237 for playing the night after a game. Every game has play-by-play in all scored seasons but 1.2% of 2020's.
- **Question 1, does it know something Vegas does not: pass.** 5,541 games: log loss .6621 against the closing chance's .6638, -.00168 (-.00317 to -.00019). Better in 2021, 2022 and 2027; slightly worse in 2020 and 2026.
- **Question 2, does it pay: pass.** 1,546 bets at the middle closing price returned **+4.8% (+0.6 to +9.1)**: +0.0%, +10.9%, +6.7%, +1.8% and +10.5% by season. At the best listed price, 1,877 bets, +3.8% (-0.3 to +7.9).
- **Thrown out**: the script also printed +7.6% at opening prices. It used the closing chance, which nobody has when the market opens. That number means nothing.
- **Tried to break it**: scrambling every shot from a day on changes nothing before it. All seven measures beat the closing chance and returned +3.8% to +6.0%. With the sign flipped the bets lose 13.9%. The seasons it was chosen on returned +5.7%. Betting every home team loses 5.3%, every away team 2.9%.
- **Doubts**: bigger predicted edges did not earn more (over 2%: +3.0%; over 5%: +1.0%); resampling puts a 1.3% chance on a true return of zero or less; and shot counts had already been seen to matter in these same seasons.
- **Not yet "expected to be profitable"** by docs/GOAL.md, because of that last point.

## 25. The same frozen bet on eight seasons that are completely new (written 2026-12-24, before joining any result or downloading their play-by-play)
**Data**: a public archive of sportsbookreview.com odds (MIT licence) has opening and closing hockey moneylines for the seasons ending 2012 to 2022. Only its columns, game counts and how the two prices add up (1.02 to 1.05, so full-game prices) have been looked at. The seasons ending 2012 to 2019 have never been used
here for anything. Play-by-play for them comes from the same source as test 24; the season ending 2011 warms up the shot form.
**The bet**: test 24's, frozen: same measure, speed and two numbers, a unit when it says a side is worth over 1%.
**Judged, all eight seasons together**:
1. Log loss below the closing chance's, 95% range below zero.
2. The return at the **closing** price, 95% range above zero. This is the main question.
3. The return at the **opening** price, with the opening chance in place of the closing one, since that is all one would know then. 95% range above zero, and worth above zero at the closing chance with its 95% range, as docs/GOAL.md asks of opening bets.
**What a pass means**: 1 and 2 together meet docs/GOAL.md's "expected to be profitable" for hockey moneylines at the close, and the picks go on the site labelled as that, with a live record. 3 alone does the same for opening bets. A fail on 2 and 3 means test 24 was luck or has faded, and nothing is flagged.
**Before scoring, separately**: at least 98% of games matched to play-by-play in each season, prices on at least 98%, and final scores that agree with the play-by-play's own.

### Results of test 25 (scored once, 2026-12-24): fails, so nothing is flagged
Coverage was checked first: at least 99.8% of games matched and priced in every season, and every final score agreed between the two sources. 10,104 games.
| | Result | 95% range | Verdict |
|---|---|---|---|
| 1. Log loss against the closing chance (.6724 to .6719) | -.00044 | -.00159 to +.00071 | **fail** |
| 2. Return at the closing price, 3,377 bets | +2.5% | -0.5% to +5.5% | **fail** |
| 3. Return at the opening price, 3,233 bets | +4.5% | +1.4% to +7.7% | passes on return |
| 3. Worth of those opening bets at the closing chance | -1.0% | -1.2% to -0.8% | **fail** |

By season, closing price: 2012 +11.5%, 2013 -2.9%, 2014 -0.0%, 2015 +1.8%, 2016 +2.9%, 2017 -5.0%, 2018 +4.4%, 2019 +4.2%. Opening price: +14.8%, -1.5%, +1.0%, +6.0%, +7.8%, -4.2%, +4.1%, +4.9%.
- **What it means**: the effect in the closing chance is about a quarter of test 24's size, so test 24 was partly luck. The betting return kept its sign (betting blind loses 3 to 5%) but the range includes zero, and the test was fixed in advance, so it is a fail.
  Shot quality does add to the opening chance (-.0015, -.0026 to -.0004); the market has found most of that by the close.
- **Looked at afterwards, not a test**: the same games paid at the closing chance less a smaller bookmaker's cut give +2.5% (+0.2 to +4.7) at a 1% cut, +3.4% (+0.6 to +6.2) at 3% and +0.8% (-2.5 to +4.1) at 4.3%. No clear pattern in the cut, and these are the same results counted again.

## 26. Shot quality at the best live price, silent (written 2026-12-24, before its first game)
**Why it runs at all**: section 24 promised a silent run if its first question passed, and it did. Section 25 says it earns no flags. New games at real prices are the only fair way left to ask.
**What**: `kilbook/nhl_edge.py` takes Pinnacle's chance with the cut removed, moves it by test 24's frozen numbers (.0955 per expected goal, -.1237 for playing the night after a game), and writes it down with the best price on each side among Pinnacle, DraftKings, Bovada and Kalshi (fee included).
Once when we first see a price and again in the game's last hour. Nothing is shown on the site and nothing is bet.
**Two paper bets, kept apart**: "first" and "last", a unit on the side worth over 1% at that look's best price.
**Decided once, each at 300 bets**, by docs/GOAL.md. "First": return above zero, and worth at Pinnacle's last chance before the game above zero with its 95% range. "Last": 95% range of the return above zero. With 300 bets that takes a return near +11%, so "last" will probably end undecided;
it is then kept as evidence and not flagged.

## 27. The new NHL chance goes on the site (2026-12-24)
Test 23 passed its accuracy question, so from today the NHL win chance on the site is test 21's frozen chance: our rating, moved by goalies, shots and rest. If the form file is missing or over 40 hours old the plain rating is shown.
Both are written down for every game (`data/nhl_out.jsonl`). **After the first 300 finished games the code compares them once and goes back to the plain rating by itself if the new one's log loss is not lower.** This replaces section 22's accuracy check at 500 games. Section 22's betting check is unchanged. Being as accurate as Vegas is not beating Vegas: NHL picks still say "no proven edge".

## 28. Settings that refit themselves (written 2026-12-24, before any competitor had seen a game)
**Why**: our ratings learn from every result, but how fast they move and how much one game counts were tuned once on old seasons and never again.
**What**: `kilbook/refit.py`, at the start of every run. For NBA, college basketball (men and women), NHL totals, WNBA and baseball, two changed copies of the settings compete with the ones in use, market by market.
- **Birth**: once 100 games with closing lines are recorded, 24 random changes to `s_line`, `s_score`, `q_week` and `q_season` are tried on them. The best one that beats the settings in use enters. That only picks which to try. **Its own record starts at zero, on later days only.**
- **Score**: distance from the closing line, before the game, because results are too noisy to settle a tenth of a point. Games on one day count as one group.
- **Taking over**: checked at every 100th game after its birth, over at least 14 days. It must be closer by the learner's bar (one-sided error 0.01 / (k(k+1) j(j+1)) for version k at check j, so under 1% for all versions of a market together) and must not be further from the results.
- **Dropped** when clearly worse at a check (2 standard errors) or after 600 games without winning. When one wins, the others leave too, and new copies of the winner start.
- **Running tests are not touched**: a flagged pick, the line-move model, the silent NBA and NHL comparisons and their baselines all keep the original settings. The plain NHL chance is left out. NFL and college football settings stay fixed: too few games are left this season, and NFL spreads are a live test.
- Rows locked with new settings carry a `settings` version in the ledger, so records before and after can be told apart.
- Closer lines are not profit. Nothing here earns a flag.

## 29. NBA opening lines on ten clean seasons (written 2026-12-25, before downloading any box score or joining any result)
**Data**: the same public archive as test 25 has opening and closing NBA spreads and totals for the seasons ending 2012 to 2022. Only its columns, game counts and how often a line is missing or impossible have been looked at. Nothing here has used an NBA season before 2023.
Player and team box scores come from SportsDataverse. The archive has no spread or total prices, so every bet is assumed to be at -110, which was the usual price.
**Idea**: earlier tests bet openers with ratings built from scores and lines. Box scores hold what scores hide: hot or cold three-point and free-throw shooting that will not last, turnovers and rebounds, rest, and which regulars missed the last game. All of it is known when a line opens.
**Inputs**, home less away for spreads and added up for totals, using only games on earlier days: running opponent-adjusted forms, slow and fast, of the margin and of the margin with three-point and free-throw percentages set to the season's average; the same for total points and pace; effective shooting, turnovers, offensive rebounds and free throws; one day or less of rest,
games in the last seven days; the value of regulars who missed their team's last game; the opening spread and total.
**Target**: how far the closing line moves from the opening one. It carries far less noise than the result. A bet is made when the model expects a move of at least T points, on that side at the opening number.
**Choices, all from the seasons ending 2012 to 2017**, each predicted from the others: a ridge regression or LightGBM, and T from 0.5, 0.75, 1, 1.5 and 2 points. The choice is the highest average return at -110 according to the closing line ("worth", as in the earlier tests) among those with at least 100 bets a season. One version each for spreads and totals.
**Scored once** on the seasons ending 2018 to 2022. Two markets, so 97.5% ranges in place of 95%.
**Pass, for a market**: 200+ bets; worth above zero with its whole range; return above zero; and worth above zero in the tuning seasons too. That is docs/GOAL.md's bar for opening bets, with the return's range also shown.
**A pass does not go live as flags.** Those seasons are old and the first price we see can be late. It would run on paper at the first price we see, and be decided there.
**Also reported, not judged**: bets at the closing number when the same model is trained on result minus closing line, and each season.
**Before scoring, separately**: at least 98% of games matched to box scores with the same final score; opening and closing lines both present and sane (spread under 30, total 150 to 280) on at least 88% of games in each season, with the share dropped reported; and the closing spread agreeing with the closing moneyline about who is favored.

### Results of test 29 (scored once, 2026-12-25): spreads pass the written bar, totals fail
Coverage was checked first: after two fixes to names and dates (Philadelphia's spelling; the 2020 bubble dated a year early) at least 99.4% of games matched and 99.8% of scores agreed. Lines were usable on 91 to 96% of games. Choices: spreads, trees at 0.75 points (tuning worth +2.2%, return +0.7%); totals, ridge at 1.5 points (+0.7%, +7.7%). No input for a day changes when that day or later ones are scrambled.
| 2018 to 2022, opening number at -110 | Bets | Return (97.5% range) | Worth at the close (97.5% range) | Points gained |
|---|---|---|---|---|
| **Spreads** | 836 | +0.8% (-6.6 to +8.1) | **+2.4% (+1.6 to +3.1)** | +1.10 |
| Totals | 2,853 | +0.9% (-3.1 to +4.9) | -1.5% (-2.0 to -1.0) | +0.74 |

- **Spreads: pass.** Worth above zero in all five seasons (+1.6%, +1.9%, +2.7%, +2.6%, +3.0%); returns swung from -11.7% to +10.1%.
- **Totals: fail.** They gain points, not enough to cover the cut.
- Closing numbers, not judged: spreads -3.4%, totals +2.0%, both within luck.
- **Why this is not yet something to bet**: -110 was assumed, not seen; an archive's opener may have lasted minutes or taken small bets only; a return of +0.8% proves nothing by itself; and tests 3 and 15 found nothing in NBA spread openers since 2023.

## 30. The same NBA model on today's openers (written 2026-12-25, before downloading the newer team box scores or scoring anything)
**Question**: does test 29's edge still exist, at the opening prices ESPN records from DraftKings and ESPN BET?
**What**: test 29's spread recipe unchanged (same inputs, trees, 0.75 points), trained once on 2012 to 2022, bet at the first listed book's real opening number and price (DraftKings, else ESPN BET). Closing line: the middle of the books listed.
**Scored once** on the seasons ending 2024, 2025, 2026 and 2027 to date. Other NBA ideas have used these seasons, this model has not. A pass here still only earns the paper test below, because of that.
**Holds up if** worth at the close is above zero with its 95% range, on 200+ bets. The return and each season are reported.
**If it holds up**: it runs live on paper from that day, at the first price we see, decided once at 300 bets by docs/GOAL.md. **If not**: the edge belonged to an older market, and it is dropped.
**Before scoring, separately**: at least 98% of games matched to a box score, and opening prices on at least 90% of games in each season.
**Changed after the coverage check, before any scoring**: 2025 had both an opening spread and an opening total on 89.8% of games, under the 90% asked for. The spread, which is what is bet, is there on 95.1%; the rest are alternate lines, rightly left out. The total is only an input. So the 90% applies to the opening spread, and a game without an opening total stays in with that input blank.

### Results of test 30 (scored once, 2026-12-25): the edge is not there on today's openers, dropped
| Season | Bets | Return | Worth at the close |
|---|---|---|---|
| **All** | 547 (309-236-2) | +8.5% (+0.6 to +16.4) | **-0.0% (-1.3 to +1.3)** |
| 2024 | 193 | +14.0% | +1.2% |
| 2025 | 155 | +12.4% | -0.0% |
| 2026 | 161 | -4.8% | -1.4% |
| 2027 to date | 38 | +21.1% | +0.2% |

- **Fails by the rule set beforehand**: worth had to be above zero with its whole range. The model still points the right way (+0.73 points gained a bet, correlation .16 with the real move, down from about .39 in tuning), but today's openers move for other reasons and the gain only just covers the cut.
- **The +8.5% is not a reason to keep it.** The best of the four seasons carries it, and a real edge at the opener should show at the close. Changing the rule to the number that looks good is what docs/GOAL.md forbids.
- **What it teaches**: test 29's pass was real on old lines and is gone on new ones. A pass on old seasons has to be repeated on current prices before anything is built on it.
- NBA spread and total openers for 2012 to 2022 are now spent. Left unused in the archive: NFL (2012 to 2022) and MLB.

**Nightly notes, 2026-12-25**: published all night, longest gap 60 minutes. Pinnacle refused its college basketball page (401) for three passes from 05:36 UTC and was normal again by 08:50; it lists no college games for today. Refused passes only cost that league's price checks. Records: flagged 15-6, price picks 36-28 with 13 waiting (worth -2.1%), deep model 2-0,
winners 34-14 (70.8% against 72.0% expected), posting 56 games (worth -3.6%), following Kalshi 9 games at Bovada (+4.2%) and 5 at DraftKings (-0.1%). Too few of any to decide. The first NHL games of sections 26 and 27 are on 2026-12-26; all 11 are written down.

## 31. Baseball opening moneylines from box scores (written 2026-12-26, before downloading any box score or joining any result)
**Data**: the same archive has opening and closing baseball moneylines for 2011 to 2021. Only its columns and how the two prices add up have been looked at, and that showed a fault: just 16 to 26% of games add up to a normal 1.00 to 1.07. Its rows are shifted by one team, so each pairs one game's home team with the next game's visitor.
The repair, fixed here: a game is row n's "away" team (really the home team) and row n-1's "home" team (really the visitor). It must be proved before scoring, by the prices adding up and by the scores agreeing with Retrosheet.
Box scores come from Retrosheet. (The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at www.retrosheet.org.)
**Idea**: as in tests 24 and 29, box scores show what runs hide: strikeouts, walks and home runs by starters and by bullpens, hitting quality apart from the luck of when hits came, and how tired a bullpen is.
**A trap**: a scratched starter moves the line, and the box score knows who really pitched. So the judged version never uses tonight's real starter. It uses the one a fan would have expected: of the pitchers who started for the team in its last seven games, the one with the longest rest of at least four days.
**Inputs**, all from earlier days, home and away: the expected starter's strikeouts, walks and home runs per batter, pulled towards average, and his rest; the same for the bullpen, and its pitches or batters faced in the last three days; slow and fast forms of runs, and of runs expected from hits, walks and total bases; days since the last game; the opening chance.
**Target**: the closing chance less the opening chance, in probit units, cuts removed. A side is bet at its opening price when the predicted closing chance makes it worth over T.
**Choices from 2012 to 2016**, each season predicted from the others: ridge or trees (the same settings as test 29), and T from 0, 1, 2 and 3%. The best average worth at the closing chance with at least 100 bets a season wins.
**Scored once** on 2017 to 2021.
**Pass**: 200+ bets; worth at the closing chance above zero with its whole 95% range; return above zero; worth above zero in tuning. As test 30 taught, a pass then has to be repeated at once on ESPN's real opening prices for 2024 to 2026, same recipe trained on 2012 to 2021, worth above zero with its 95% range. Only both together earn a paper test when the season starts.
**Reported, not judged**: the version that knows the real starter, to show how much the trap was worth; each season.
**Before scoring, separately**: after the repair at least 97% of games with prices adding up to 1.00 to 1.07 at both ends, at least 97% matched to Retrosheet, and at least 99% of matched scores agreeing.

### Results of test 31 (2026-12-26): fails in tuning, so the unseen seasons were not scored
- **The archive's repair works**: once shifted by one team, at least 98.1% of games in every season have prices adding up to 1.00 to 1.07 (16 to 26% before), at least 99.7% match Retrosheet and at least 99.7% of the scores agree. Doubleheaders are matched by score, and 2020 games played in the visitor's park are turned round.
  Anyone using that archive's baseball file without the repair is reading prices of two different games as one.
- **The model**: predicted and real moves of the line correlate at .16 on 2012 to 2016, for ridge and trees alike. The largest set of bets was 151 in five seasons, worth -1.8% at the close. No version reached 100 bets a season, so there was nothing to choose.
- Its returns there were +3.1% to +37.5% on 151 bets or fewer. They are luck: the same bets were worth less than they cost.
- **Verdict**: strikeouts, walks, home runs, hitting and bullpen use, with the expected starter, are already in baseball's opening price. Baseball 2017 to 2021 has not been scored and stays clean for another idea; 2012 to 2016 has been used for tuning.
- Tests 29 to 31 were three more ideas in two nights. One passed on old lines and failed on new ones, two failed outright.

**Nightly notes, 2026-12-26**: 55 publishes, longest gap 30 minutes. Records: flagged 15-6 with two NBA totals waiting; price picks 41-30 (+5.9 units, worth -2.0%); every line 149-139 (-0.8 units); winners 40-16 (71.4% against 70.8% expected; on 23 games with a favorite, 78% against 87% for the favorite); posting 63 games (worth -3.0%);
following Kalshi 13 games at Bovada (+3.2%, -3.3 units) and 10 at DraftKings (-0.1%). The learner has 107 games with prices and has not put a version live. The deep model has 60 games predicted and no bets yet: no book had posted lines for the college games from December 27 on. One college football price check was refused (401) and worked on the next pass.
One request for the site's data file got a web page instead of the file; the next two were right.

**Nightly notes, 2026-12-27**: 55 publishes, longest gap 30 minutes; three isolated errors (one 503, two 401 price refusals), each gone by the next pass.
- **The deep model gets the opening number.** With college lines back it locked eight picks. All ten so far were taken at exactly the number ESPN records as DraftKings' opener. Five of those lines have since moved our way (by 1 to 3 points), five have not moved and none has moved against us.
  Ten picks prove nothing (the check is at 100), but the thing most likely to spoil the live test, seeing lines late, is not happening. 14 men's games have lines, all 14 had predictions ready; no women's game from December 27 on has a line yet.
- **First night of the new NHL chance** (section 27): all 11 games were written down before they started and again in the last hour, and all 11 finished. Log loss .6704 against .6332 for the plain rating and .6779 for the closing chance: worse than the old one on a night of 11 games, which is noise. Distance from the closing chance 2.27 points against 2.72. 289 games to go.
- **Shot quality on paper** (section 26): 5 first-look bets (-2.2 units, worth +2.0%) and 5 last-look bets (-2.2 units, worth -1.6%).
- **Silent NBA line**: 28 games, average miss 13.88 against 14.10, distance from the close 1.41 against 1.95.
- **Records**: flagged 17-6 (+9.3 units, +1.48 points of closing value); price picks 44-35 (+3.4 units, worth -2.7%, 21 graded picks from their check at 100); every line 174-166 (-6.5 units); winners 57-25 (69.5% against 67.3% expected; on 49 games with a favorite, 71% against 78% for the favorite);
  posting 76 games (worth -3.4%); following Kalshi 16 games at Bovada (+3.5%, -1.6 units) and 16 at DraftKings (+1.7%, -8.4 units); learner 131 games, 37 of 955 prices dropped, no version live.
- **No new idea was tested.** Three were tried in the two nights before. Trying more makes a lucky pass more likely, and the best lead has just started to collect real picks.

## 32. NFL opening spreads (written 2026-12-28, before joining the opening lines to anything)
**Data**: opening spreads for 2011 to 2021 from the archive of tests 25, 29 and 31. Only its columns, counts and sane ranges have been looked at. Closing spreads, results and team efficiency (expected points added) come from nflverse. Our NFL ratings have used those seasons' closing lines and results, never their openers.
**Idea**: the opener is posted by a few people a week ahead. How the market closed on both teams in recent weeks, and how efficient they have been apart from the score, may say where it will go.
**Inputs**, home less away: slow and fast opponent-adjusted forms of the margin, passing and rushing efficiency, interceptions and the closing spread; days of rest, division game, neutral field, dome, week; the opening spread and total. **Only games at least seven days before kickoff count**, because an opener can be posted before Monday's game ends.
Tonight's quarterback is not used at all: a change would move the line for a reason not known at the opener.
**Target, model and bet**: as in test 29: the move from opening to closing spread; ridge or trees; a bet at the opening number at -110 when the expected move is at least T, from 0.5, 0.75, 1 and 1.5 points.
**Choices from 2012 to 2016**, each season predicted from the others, highest average worth at the close with at least 30 bets a season. **Scored once** on 2017 to 2021.
**Pass**: 200+ bets, worth above zero with its 95% range, return above zero, worth above zero in tuning; and then, at once, the same on ESPN's real openers since 2023. If tuning finds nothing worth more than it costs, the later seasons are not scored.
**Before scoring, separately**: at least 98% of games matched with the same final score.

### Results of test 32 (2026-12-28): fails in tuning, so the later seasons were not scored
At least 98.5% of games matched in every season and 99.6% of the scores agreed. On 2012 to 2016 predicted and real moves correlate at .28 (ridge) and .20 (trees). The best version with 30 bets a season: 269 bets at half a point, gaining 0.79 points each, worth **-0.1%** at the close (return +5.5%, which proves nothing).
At 0.75 points ridge was worth +0.6%, on 76 bets, under half the minimum. The minimum was set beforehand and stays.
- **Verdict**: recent closing lines and efficiency do say something about where an NFL opener will go, just not enough to cover the cut. 2017 to 2021 has not been scored and stays clean.
- The same pattern in tests 29 to 32 (NBA, baseball, NFL): box scores predict line moves a little, about enough to pay for half to all of the bookmaker's cut. Only college openers, with models that know the players, have shown more.

**Nightly notes, 2026-12-28**: 58 publishes, longest gap 30 minutes, no errors in the logs.
- **Two changes came from another session**: games without model lines are now listed apart (QG135), and an NHL game is held back when the league's own schedule disagrees with ESPN about its start (QG156). The hold depends only on the schedule, so it does not favor any result in sections 22, 26 and 27.
  If the league's site cannot be reached, all NHL games are held for that pass. Watch that this does not cost games their last-hour look: so far all 18 finished games have both looks.
- **Deep model**: 3-1 (+1.7 units), eight waiting. All 12 picks were made at ESPN's opener. Since then 7 lines moved our way, 4 against and 1 not at all, +0.75 points on average. Two women's games with spreads over 65 points moved against us by 1 and 3, so the four graded picks are worth -7.4% on average at the close. Far too few to read.
- **Flagged**: 17-9 (+6.3 units, +1.38 points of closing value). All three NBA overs on Sunday lost, though two of their lines had moved our way.
- **Price picks**: 54-39-1 (+8.1 units, worth -2.3%), six graded picks from their check at 100.
- **NHL**, 18 games: log loss .7376 for the new chance, .7051 for the plain one, .7434 for the close; distance from the close 2.84 against 3.55. The new chance follows the close better, and the close has done badly in those games. Shot quality on paper: 10 first-look bets, -5.6 units, worth +0.5%.
- **Silent NBA line**, 40 games: average miss 13.34 against 13.09, distance from the close 1.56 against 2.19.
- **Others**: every line 205-194-1 (-3.9 units); winners 80-36 (69.0% against 67.9% expected; on 73 games with a favorite, 68% against 74% for the favorite); posting 89 games (worth -3.4%); following Kalshi 25 games at Bovada (+3.4%, -9.9 units) and 27 at DraftKings (+2.8%, -8.8 units); learner 158 games, 39 of 1,274 prices dropped.

### Decision on price picks (section 8), 2026-12-29: stopped
At its first check, 100 graded picks with a closing price, they were worth **-2.8% (-4.7% to -0.8%)** at Pinnacle's last price. The whole range is below zero, which is the stop written down before the first pick. The code stopped itself; its last pick was locked at 05:00 UTC on December 29.
- **The record is good and that does not save them**: 62-42-1, +11.8 units, +11.2%. The bets were on average made at a worse price than Pinnacle's last one, so the wins are luck. 19 picks locked before the stop are still waiting and will be graded.
- **Why it failed**: when Kalshi or Bovada looks cheap against Pinnacle, Pinnacle is usually the one about to move (sections 9 and 13). The gap was the news arriving, not a mistake to pick off.
- The picks are off the site's front page. The record stays, with the reason. The learner (section 9) may still earn its way to picks of its own.

**Nightly notes, 2026-12-29**: 57 publishes, longest gap 31 minutes; two refused price checks (401), each fine on the next pass. The site's address sometimes answers automated checks with a robot test (403, "Vercel Security Checkpoint"); that is also what the odd page on December 26 was. People pass it unseen, and the Chaptiv app reads the file from GitHub.
- **Deep model**: 11-6 (+4.1 units, +23.9%), worth +1.6% at the close (-4.8 to +8.1). Men's 7-1 and women's 4-5 before today's games. 26 more are waiting. Of 43 picks, 39 were made at ESPN's opener; the other four were 1 to 3 points later because the line moved between two of our looks, and they are graded at the number we got.
  Since they were made 23 lines moved our way, 7 against and 13 not at all, +0.79 points on average. It is the pattern the backtest showed, on far too few games.
- **Flagged**: 22-11 (+8.9 units, +1.52 points of closing value). Most are in college games where the deep model has a pick too, so the two are not separate evidence.
- **NHL**, 24 games: log loss .6803 for the new chance, .6680 for the plain one, .6861 for the close; distance from the close 2.79 against 3.51. Shot quality on paper: 13 first-look bets, -4.0 units, worth +0.6%.
- **Silent NBA line**, 44 games: average miss 12.88 against 12.74, distance from the close 1.63 against 2.30.
- **Others**: every line 235-223-3 (-6.5 units); winners 154-40 (79.4% against 76.6% expected; on 95 games with a favorite 73% against 78% for the favorite); posting 103 games (worth -3.6%); following Kalshi 31 games at Bovada (+3.5%, -9.2 units) and 32 at DraftKings (+4.8%, -6.2 units); learner 181 games, 56 of 1,447 prices dropped.

**Nightly notes, 2026-12-30**: 57 publishes, longest gap 30 minutes; ledger, tests and all daily updates fine.
- **A bug that delayed picks, fixed.** The three-hourly schedule is only there to restart a dead loop, but it was cancelling healthy ones, and whatever a cancelled loop had not published was gone. Checking 582 logged passes since December 24 against the ledger: two batches were lost, 31 picks on December 29 (17:05 UTC, the schedule) and 8 on December 28 (17:02, a code push). The next loop made them again, 3 and 12 minutes later, at whatever the price was then. None was a deep model pick. Now only new code interrupts a loop; a scheduled run waits and takes over only if the loop ends. The college predictions are therefore refreshed about every five hours, as first designed, not every two or three.
- **Deep model**: 25-21 (+2.0 units, +4.3%), worth -0.3% at the close (-3.6 to +3.0); 14-15 on the day. Men's spreads 12-7 (worth +3.7%), men's totals 8-7 (-3.2%), women's 5-7 (-3.0%). Not one of these is far enough from zero to act on. Of 75 picks, 37 lines have moved our way, 16 against and 22 not at all, +0.59 points on average.
- **Late picks.** Eight of the 75 were not at ESPN's recorded opener. The six of those that are graded were worth -9.4% on average; the 40 at the opener +1.1%. The two latest were not a fault: the pass two minutes before saw no line. The backtest only ever had opening numbers, so this may matter, but six picks prove nothing and we saw them before asking.
  **Written down now, before any more data**: at the check at 100 graded picks, the same numbers are also given for picks locked after 2026-12-30 09:00 UTC, split by whether our number was ESPN's opener. If the late ones are worth less than the others, a later version may leave them out, tested on new picks only. Nothing changes in the running test.
- **Following Kalshi at DraftKings reached its first check** (50 graded games) and neither passed nor stopped: 62 games now, worth +3.0% on average but -5.6 units, and the prices that lasted ten minutes were worth -2.9%. On to 100. Bovada: 49 games, +1.5%, -8.1 units.
- **Price picks**: no new pick since the stop at 05:00 UTC on December 29. 68-46-1 with 9 to come, worth -2.9%.
- **Flagged**: 31-18 (+10.1 units, +1.29 points of closing value). **Every line**: 315-310-3 (-22.4 units).
- **Winners**: 267-63 (80.9% against 79.1% expected); on 168 games with a favorite, 75.0% against 76.8% for the favorite.
- **NHL**, 35 games: log loss .6731 for the new chance, .6682 for the plain one, .6626 for the close; distance from the close 3.24 against 4.08. Shot quality on paper: first look 20 bets, -4.0 units, worth +0.2%; last look 18 bets, -4.2 units, worth -1.7%.
- **Silent NBA line**, 53 games: average miss 13.13 for both; distance from the close 1.69 against 2.32.
- **Others**: posting 143 games (worth -3.8%; its check is at 150); learner 247 games, 62 of 1,968 prices dropped, no version live.
- No new strategy tested tonight.

### Decision on posting our own price (section 11), 2026-12-31: stopped
At its first check, 150 games with a fill, the fills were worth **-3.7% (-4.9% to -2.6%)** at Pinnacle's last price. The whole range is below zero, which is the stop written down before the first order.
- **Why it failed**: an offer that looks 2% good by Pinnacle is taken mostly when Pinnacle is about to move against it. The people taking it know first. It is the same lesson as price picks (section 8), from the other side of the trade.
- **A bug in the stop, fixed.** The stop also switched off two things it should not have: the scouts that section 12's learner feeds on, and the grading of fills already held. Both were off from 2026-12-30 21:02 UTC until this fix. Now the stop only blocks new offers.
  171 held fills (33 of them section 11's) belonged to games that started or were about to start while it was off. Their last price is hours old, so they are left out, not graded. None can change the decision, which counts the first 150 games only. The 264 offers left standing when it stopped were never pulled and are dropped too.

**Nightly notes, 2026-12-31**: 58 publishes, longest gap 30 minutes. Yesterday's fix to the restarts works: five loops in a row ran to their end and handed over, and the scheduled runs only waited.
- **Deep model**: 45-36 (+5.3 units, +6.5%), 20-15 on the day, but worth -1.4% at the close (-3.7 to +1.0). Men's spreads 22-11 (worth +0.9%), men's totals 17-13 (-2.5%), women's 6-12 (-3.4%). Of 109 picks 46 lines moved our way, 24 against and 39 not at all, +0.39 points on average, down from +0.79 two days ago.
  A price at -110 needs about half a point of movement to be worth its cost, so the average move is not enough yet. The record looks better than the prices do, as price picks did. The check at 100 is next, 19 results away.
- **Late picks**: 12 of 109 were not at ESPN's opener. For picks locked after the split was written down: 6 graded at the opener worth -4.3%, none late yet.
- **Kalshi leads Pinnacle, third measurement** (only prices since 2026-12-24 09:00 UTC, 198 games, 791 numbers): Pinnacle then moved 0.89 of the gap towards Kalshi (0.70 to 1.11). By market, totals 1.21, spreads 0.60, moneylines 0.59; by sport, college 1.05, NBA 0.75, NHL 0.34.
  The finding is solid by now. Making money from it is not: following it at Bovada is worth +0.7% over 64 games (-9.1 units; its first check neither passed nor stopped it) and at DraftKings +2.3% over 84 (-9.6 units), and prices that lasted ten minutes were worth -1.9% and -3.2%.
- **Flagged**: 40-23 (+13.3 units, +1.17 points of closing value). **Every line**: 382-377-3 (-29.9 units).
- **Winners**: 355-97 (78.5% against 78.0% expected); on 226 games with a favorite, 73.9% against 76.1% for the favorite.
- **NHL**, 40 games: log loss .6540 for the new chance, .6603 for the plain one, .6511 for the close; distance from the close 3.38 against 3.95. Shot quality on paper: first look 24 bets, -0.9 units, worth -0.1%; last look 22 bets, -1.0 units, worth -1.8%.
- **Silent NBA line**, 59 games: average miss 12.39 against 12.47, distance from the close 1.75 against 2.32.
- **Learner**: 299 games, 68 of 2,452 prices dropped, no version live. **Price picks** 69-46-1, worth -2.8%, still stopped.
- No new strategy tested tonight.

## 33. Aim the deep model at the closing line, not the score (written 2027-01-01, before computing anything)
**Why**: section 17's bets are chosen by a regression of the final score, minus the opening line, on the four models' disagreement with that line. A score is off by 11 points or more, so the regression is vague about which disagreements matter, and it promises 6.6% per bet where the closing line has given -1.3%.
Live so far (207 games) opening lines moved 0.3 to 0.5 of a point for each point it leaned. Where the line ends up is known to within a point or two, so the same four numbers can be fitted to that far more sharply.
**What**: the same frozen networks and trees, the same four disagreements, the same ridge penalty (100). Only the target changes: the closing line minus the opening line. The predicted move gives the worth of each side at the opening price, as `value` is worked out for the record. Bet when that is above 2%, as now. Nothing else is tried.
**Cells**: men's spreads and totals, women's spreads and totals, each judged alone.
**Past seasons**: fitted on 2024 and scored on 2025, and the other way round; then fitted on both and scored on 2026 and 2027 to 2026-12-21. Test 15 has used all of these for the old rule, and we know roughly how lines moved in them, so **no result here can prove anything**. It only decides what is worth watching live.
**Goes on to the live test** if a cell has 100 or more bets in 2025 and 2024 together, worth above zero with the 95% range above zero there, and worth above zero on 2026-27 and above the old rule's there.
**Live test**, silent: from the day it ships, every college line seen for the first time is written to `data/deep_looks.jsonl` with its prices and the four predictions, bet or not. The new rule's bets are read from that file, at the number and price seen. Judged as section 17 is: worth at the closing line at every 100th graded bet, over all cells that went on, pass at one-sided error 0.01 / (j(j+1)), stop below zero with 95% confidence.
Section 17 goes on unchanged. If the new rule passes and section 17 has not, it takes its place, and starts its own record from zero.

### Results of test 33 (run once, 2027-01-01): both men's cells go on to the silent live test, both women's fail
Worth at the closing line per bet. "Old" is section 17's rule on the same games.
| | New rule, 2024 and 2025 | Old | New rule, 2026-27 | Old |
|---|---|---|---|---|
| Men's spreads | +1.4% (0.5 to 2.2), 909 bets | +0.1%, 2,921 | +4.0% (2.5 to 5.6), 475 | +2.4%, 2,022 |
| Men's totals | +1.3% (0.5 to 2.0), 878 bets | -1.5%, 3,976 | +5.2% (4.3 to 6.1), 939 | +2.9%, 1,963 |
| Women's spreads | -4.8%, 172 bets | -4.6%, 1,754 | 3 bets | +2.0%, 736 |
| Women's totals | -0.4%, 39 bets | -4.1%, 1,829 | 2 bets | -2.4%, 660 |

- **What it says**: aimed at the close, the same model bets a quarter to a half as often and each bet is worth about 1.3 to 2.8 points more. Returns were +6.0% and +2.0% on 2024-25 and +7.2% and +8.9% on 2026-27, with ranges of 6 to 9 points either way, so only the last clears zero.
- **What it does not say**: that this will pay. These seasons were used before, the rule was suggested by live games, and the closing line came from several bookmakers in past data. Section 17 also looked good here and is worth -1.3% live.
- **Live from today**: the settings are fitted on all seasons to 2026-12-21 and frozen in `kilbook/state/deep_move.json`. Every new line in section 17's three markets goes to `data/deep_looks.jsonl` with the new rule's call (women's spreads get no call). `python research/deep_close.py live` gives the score. Nothing is shown on the site and no pick changes.

**Nightly notes, 2027-01-01**: 60 publishes, longest gap 30 minutes; all daily updates fine, no game missing a box score.
- **Deep model, first check (100 graded): neither passed nor stopped.** The first 100 went 55-45 (+5.5 units), worth -1.3% at the close (-3.3 to +0.7). On to 200. All 122 so far: 68-54 (+8.3 units, +6.8%), worth -1.3% (-3.0 to +0.5). Men's spreads 34-19 (worth -0.2%), men's totals 20-18 (-2.7%), women's 14-17 (-1.4%).
  This is well below the backtest (men's spreads +1.7%, men's totals +0.5%, women's +5.7% this season). The record is ahead of the prices, as price picks were.
- **Is the live model fed the same as the tested one? Yes.** Across 207 games with DraftKings prices its disagreements with the opener centre on the same values as in the backtest, and are no wider. Openers moved 0.40 of a point for each point it leaned on men's spreads, 0.54 on men's totals and 0.31 on women's spreads. It knows something; most of its picks do not know enough to pay the bookmaker's cut. Hence test 33.
- **Late picks**, as written down on December 30 (only picks locked since): 39 graded at ESPN's opener worth -1.1%, 8 later ones worth -3.6%. The same direction as before, too few to act on.
- **Following Kalshi**: DraftKings reached 100 games and again neither passed nor stopped: +2.1% worth, -4.3 units, prices that lasted -3.4%. Bovada 85 games, +0.6%, -6.0 units.
- **Flagged**: 49-30 (+14.3 units, +1.13 points of closing value). **Every line**: 464-458-3 (-36.6 units).
- **Winners**: 448-144 (75.7% against 77.2% expected); on 286 games with a favorite, 71.0% against 74.8% for the favorite, now 6.0 units down.
- **NHL**, 48 games: log loss .6622 for the new chance, .6656 for the plain one, .6572 for the close; distance from the close 3.20 against 3.83. Shot quality on paper: first look 28 bets, -1.6 units, worth -0.6%; last look 26 bets, -3.7 units, worth -1.8%.
- **Silent NBA line**, 68 games: average miss 12.31 against 12.34, distance from the close 1.84 against 2.34.
- **Learner**: 356 games, 77 of 2,964 prices dropped; its versions have made 33 to 56 practice bets each, worth -0.5% to +2.3%. The posting learner is running again after yesterday's fix. **Price picks** 69-47-1, worth -2.9%, still stopped.

**Nightly notes, 2027-01-02**: 60 publishes, longest gap 30 minutes; every job step and daily update fine.
- **Deep model**: 71-58 (+7.0 units, +5.5%), 3-4 on a small day, worth -0.4% at the close (-2.4 to +1.5). Men's spreads 35-23 (worth 0.0%), men's totals 20-18 (-2.7%), women's 16-17 (+1.4%). 80 picks are waiting, most of them on a full Saturday.
- **One pick flatters that number.** Michigan's women at Purdue was taken at -18.5, where our line was -27, and closed at -31.5. It counts as worth +62%. The opener was probably a mistake, and a real sportsbook can cancel a bet on an obviously wrong line. Without it the average is -0.9% and the women's -0.5%.
  It stays in the record, which is never edited. From now on any pick whose line moved 10 points or more is named here and the numbers are also given without it.
- **Test 33, first day**: 275 new lines written down, 15 bets by the new rule (all of them picks of the current rule too), none finished yet.
- **Late picks** (locked since December 30): 44 graded at the opener worth -0.3%, 10 later ones +3.8%. The sign has flipped, as a sample this small can. Nothing to act on.
- **Following Kalshi**: Bovada 98 games, +0.3%, -9.5 units; DraftKings 109 games, +2.0%, -3.6 units; prices that lasted ten minutes -4.8% and -4.4%.
- **Flagged**: 54-36 (+12.8 units, +1.18 points of closing value). **Every line**: 499-479-3 (-25.9 units).
- **Winners**: 484-152 (76.1% against 76.9% expected); on 301 games with a favorite, 71.8% against 75.4% for the favorite.
- **NHL**, 53 games: log loss .6641 for the new chance, .6707 for the plain one, .6639 for the close; distance from the close 3.18 against 3.91. Shot quality on paper: first look 30 bets, -0.1 units, worth -0.6%; last look 28 bets, -2.1 units, worth -1.8%.
- **Silent NBA line**, 74 games: average miss 12.28 against 12.26, distance from the close 1.83 against 2.31.
- **Learner**: 380 games, 79 of 3,195 prices dropped, versions' practice bets worth -0.8% to +2.2%. **Price picks** 71-47-1, worth -2.9%, still stopped.
- No new strategy tested tonight: test 33 is one day old and needs games.
