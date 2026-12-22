# The goal, and how we know we are there

Goal: a market in every sport where flagged picks are profitable, or can honestly be expected to be.

A market counts as **proven live** with 300+ graded flagged picks, positive ROI, and a positive average closing line value
whose 95% range excludes zero.

A market counts as **expected to be profitable** when, on seasons not used to choose anything:

- flagged ROI is above zero with 200+ bets, and
- average closing line value is positive and its 95% range excludes zero (for bets made at the open), or the win rate's
  95% range is above break-even (for bets made at the close), and
- the older seasons used to set the rules also show a profit, and
- for bets made at the open: the price we took is worth more than we paid if the closing line is exactly right (`value` in
  `research/daily_sports.py`), and its 95% range excludes zero. Added 2026-12-22 because MLB moneylines met the rules above
  while losing 1% a bet on this measure. It can only make the test harder.

Rules for anyone, or any loop, working on this:

1. Write the test down in `docs/RESEARCH.md` before running it. Record every result there, failures included.
2. Seasons already used to judge an idea are spent. A new idea needs newer games, or it is tested live from that day on.
3. The more ideas tried, the more will look good by luck. Say how many were tried.
4. Never edit or delete ledger rows, and never relax this page to reach the goal.
5. A sport can stay unproven. Its flags then say "no proven edge".
