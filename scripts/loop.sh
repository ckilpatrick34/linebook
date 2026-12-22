#!/usr/bin/env bash
# One pass every 15 minutes (Vercel allows 100 deployments a day) for about five hours, because new lines can move within minutes of being posted.
# The site is republished when a pick locks or is graded, and otherwise about every 30 minutes. GitHub starts scheduled jobs hours late, so the loop keeps its own time.
# A failed pass publishes nothing and is retried; three in a row stop the job so the failure shows up.
set -u
last=${LOOP_SECONDS:-18000} every=${LOOP_EVERY:-900} quiet=${LOOP_QUIET:-1600} fails=0 published=-99999

pass() {
  git fetch -q origin main && git reset -q --hard origin/main &&
    cp data/ledger.jsonl /tmp/before.jsonl &&
    { [ ! -d /tmp/keep ] || cp /tmp/keep/* data/; } && # unpublished passes also saw prices; the reset above dropped them
    timeout 600 python -m kilbook.live &&
    mkdir -p /tmp/keep && cp data/shop.json data/watch.json data/learned.jsonl data/versions.json data/posts.json data/posted.jsonl /tmp/keep/ &&
    python -m kilbook.ledger /tmp/before.jsonl && # the ledger may only grow
    git add data || return 1
  git diff --cached --quiet && return 0
  # Nothing locked or graded: keep it for the next pass, unless this is the last one.
  git diff --cached --quiet -- data/ledger.jsonl && [ $((SECONDS - published)) -lt "$quiet" ] && [ $((SECONDS + every)) -lt "$last" ] && return 0
  git commit -qm "Update lines $(date -u +%Y-%m-%dT%H:%MZ)" && git pull -q --rebase origin main && git push -q origin HEAD:main && published=$SECONDS
}

while :; do
  start=$SECONDS
  if pass; then fails=0; else
    fails=$((fails + 1)); echo "::warning::pass failed ($fails in a row)"
    git rebase --abort 2>/dev/null
    [ "$fails" -ge 3 ] && exit 1
  fi
  [ $((SECONDS + every)) -ge "$last" ] && exit 0
  left=$((every - (SECONDS - start))); [ "$left" -gt 0 ] && sleep "$left"
done
