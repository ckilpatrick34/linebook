"""QG-24. Offline diagnostic for two OddsLink public NBA board receipts.
Never grade, recommend or import into production. No market-level active flag,
independence or OT attestation. UTC epoch seconds. One immutable record per
request: request, receipt, sha256, status. Keep original bytes separately.
"""
from collections import Counter
from datetime import datetime
from hashlib import sha256
from itertools import combinations
import json

BRANDS = set("draftkings fanduel betmgm caesars betrivers bet365 pinnacle".split())


def clock(text):
    stamp = datetime.fromisoformat(text)
    if stamp.tzinfo is None:
        raise ValueError("missing zone")
    return stamp.timestamp()


def receipt(game, source_id, meta, body, recheck):
    """game = frozen archive record. source_id independently pinned before kickoff."""
    target = game["t"]/1000 - 900 + (30 if recheck else 0)
    request, seen = meta["request"], meta["receipt"]
    if meta["status"] != 200:
        raise ValueError("feed outage")
    if sha256(body).hexdigest() != meta["sha256"]:
        raise ValueError("changed bytes")
    if not (target-(0 if recheck else 60) <= request <= seen <= target+(10 if recheck else 0)):
        raise ValueError("outside receipt window")
    board = json.loads(body)
    generated = clock(board["generated_at"])
    if generated > seen or board["sport_key"] != "nba" or game["k"] != "NBA":
        raise ValueError("board time or league")
    # An HTTP response at +30 can carry a cached pre-decision board.
    if recheck and generated < target:
        raise ValueError("board generated before recheck")
    teams = (game["H"], game["A"])
    rows = [f for f in board["fixtures"] if f["id"] == source_id or
            (f["home_team"], f["away_team"]) == teams]
    if len(rows) != 1:
        raise ValueError("absent or duplicate fixture")
    f = rows[0]
    if (not source_id or f["id"] != source_id or f["sport_key"] != "nba"
            or (f["home_team"], f["away_team"]) != teams or teams[0] == teams[1]
            or clock(f["commence_time"]) != game["t"]/1000 or f["in_play"] is not False):
        raise ValueError("changed or live fixture")
    counts = Counter(b["key"].strip().lower() for b in f["bookmakers"])
    failures = {k:"missing" for k in BRANDS if not counts[k]}
    accepted = {}
    for b in f["bookmakers"]:
        key = b["key"].strip().lower()
        if key not in BRANDS:
            continue
        if counts[key] != 1 or b["kind"] != "sportsbook":
            failures[key] = "duplicate or nonbook"
            continue
        try:
            t = clock(b.get("last_update"))
        except (ValueError, TypeError, OverflowError):
            failures[key] = "unknown clock"
            continue
        if not target-60 <= t <= min(generated, target):
            failures[key] = "stale or future"
            continue
        if recheck and t <= target-30:
            failures[key] = "no update after decision"
            continue
        sides = (b.get("markets") or {}).get("h2h") or []
        if (len(sides) != 2 or {x.get("name") for x in sides} != set(teams)
                or any(type(x.get("price")) != int or abs(x["price"]) < 100
                       or x.get("point") is not None for x in sides)):
            failures[key] = "invalid sides"
            continue
        accepted[key] = t
    return accepted, failures


def check(game, source_id, pair):
    report = dict(event=game["id"], verified=False, screens=[], common=[], timing=False)
    if len(pair) != 2:
        raise ValueError("expected exactly two receipts")
    for i, (meta, raw) in enumerate(pair):
        try:
            times, errors = receipt(game, source_id, meta, raw, bool(i))
            report["screens"].append(dict(times=times, failures=errors))
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError, OSError) as exc:
            report["screens"].append(dict(times={}, failure=str(exc)))
    a,b = [x["times"] for x in report["screens"]]
    common = sorted(k for k in a.keys() & b.keys() if b[k] > a[k])
    report["common"] = common
    report["timing"] = any(all(max(m[k] for k in group)-min(m[k] for k in group)<=30
                               for m in (a,b)) for group in combinations(common,3))
    return report


if __name__ == "__main__":
    # python research/board.py observations.json NBA-401910099 SOURCE_ID directory
    # directory contains window0, window1 and window.log with one line per pull:
    # filename request_epoch receipt_epoch http_status body_SHA256
    import sys
    from pathlib import Path
    archive, key, source, directory = sys.argv[1:]
    root = Path(directory)
    frozen = json.loads(Path(archive).read_bytes())[key]
    if key != "NBA-"+str(frozen["id"]):
        raise ValueError("archive identity mismatch")
    lines = (root/"window.log").read_text().splitlines()
    if len(lines) != 2:
        raise ValueError("incomplete or overlapping capture")
    pair = []
    for i, line in enumerate(lines):
        name, start, end, status, digest = line.split()
        if name != "window"+str(i):
            raise ValueError("wrong order")
        pair.append((dict(request=float(start), receipt=float(end), status=int(status),
                          sha256=digest), (root/name).read_bytes() if status=="200" else b""))
    print(json.dumps(check(frozen,source,pair),sort_keys=True))
