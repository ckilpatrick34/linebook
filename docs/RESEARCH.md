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
