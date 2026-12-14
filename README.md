# Linebook
Daily paper research across active sports in The Odds API US feed. No wagers or proven profitability.

1. Set ODDS_API_KEY under Settings → Secrets and variables → Actions. Check plan limits first. Up to three credits per active league per scan. See https://the-odds-api.com/liveapi/guides/v4/.
2. Run Daily card under Actions. Scheduled at 15:17 UTC daily. Snapshots commit to main.
3. Import in Vercel as Other with the repository root; vercel.json supplies the build command. Or download and open index.html locally. Refresh after each scan.

## Visibility
This repository and its Vercel deployment (https://linebook-nine.vercel.app/) are public. vercel.json only asks search engines not to index the site; it does not restrict access. Everything committed, including observations.json and card.js, is publicly readable. Keep API keys in Actions or Vercel secrets and never commit them.
4. Visit daily to save first observed prices in this browser. Grade manually. Git history retains snapshots.

## Research
https://doi.org/10.1016/j.frl.2019.09.006 found individual English football bookmakers underused competitors’ information. Test separately by sport. Compare fixed-unit results with the same selections at median prices and record missed prices, closing consensus and costs. Shared feeds and settlement differences can create false signals. No live games or props. Outrights need identical fields and a start today Central.

Run node test.mjs then node engine.mjs with Node 22+ and the secret in your environment.
