"""Append-only pick ledger. Every row carries the hash of the row before it, so editing history breaks the chain.

python -m kilbook.ledger            verify the chain
python -m kilbook.ledger soon OLD_FILE    succeed if a lock added since OLD_FILE starts within 25 minutes, so it must be published now
python -m kilbook.ledger OLD_FILE   also verify that the current ledger only adds to OLD_FILE
"""
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "ledger.jsonl"
MARGIN = timedelta(minutes=5)  # time to publish the lock before kickoff


def when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _hash(row):
    body = json.dumps({k: v for k, v in row.items() if k != "hash"}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def read(path=PATH):
    return [json.loads(x) for x in Path(path).read_text().splitlines()] if Path(path).exists() else []


def verify(rows):
    """Raise ValueError unless the chain is intact, every lock precedes kickoff and nothing is locked or graded twice."""
    prev, locks, grades = "", {}, set()
    for i, r in enumerate(rows):
        if r["seq"] != i or r["prev"] != prev or r["hash"] != _hash(r):
            raise ValueError(f"ledger chain broken at row {i}")
        prev = r["hash"]
        if r["type"] == "lock":
            if r["id"] in locks or when(r["at"]) + MARGIN > when(r["kickoff"]):
                raise ValueError(f"bad lock at row {i}: {r['id']}")
            locks[r["id"]] = r
        elif r["type"] == "grade":
            if r["id"] not in locks or r["id"] in grades:
                raise ValueError(f"bad grade at row {i}: {r['id']}")
            grades.add(r["id"])
        else:
            raise ValueError(f"unknown row type at row {i}")
    return rows


def append(new, path=PATH, now=None):
    """Stamp, chain and add rows; the whole ledger must still verify or nothing is written."""
    rows = verify(read(path))
    at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for r in new:
        r = {"seq": len(rows), "at": at, **r, "prev": rows[-1]["hash"] if rows else ""}
        r["hash"] = _hash(r)
        rows.append(r)
        out.append(json.dumps(r, separators=(",", ":")))
    verify(rows)
    if out:
        Path(path).parent.mkdir(exist_ok=True)
        with open(path, "a") as f:
            f.write("\n".join(out) + "\n")
    return rows


def settle(lock, home, away, close=None):
    """Grade a lock at the number and price it was locked at. Returns result, units and closing line value (points, or win chance for moneylines)."""
    actual = home + away if lock["market"] == "total" else home - away
    up = lock["side"] in ("home", "over")
    line = 0 if lock["market"] == "moneyline" else lock["vegas"]  # a moneyline bet only needs the team to win
    d = (actual - line) * (1 if up else -1)
    p = lock["price"]
    units = 0.0 if d == 0 else (round(p / 100 if p > 0 else 100 / -p, 4) if d > 0 else -1.0)
    clv = None if close is None else round((close - lock["vegas"]) * (1 if up else -1), 2)
    return {"home": home, "away": away, "close": close, "result": "P" if d == 0 else "W" if d > 0 else "L", "units": units, "clv": clv}


def soon(rows, old, now, within=timedelta(minutes=25)):
    return any(r["type"] == "lock" and when(r["kickoff"]) - now <= within for r in rows[len(old):])


if __name__ == "__main__":
    verify(read())
    if sys.argv[1:2] == ["soon"]:
        sys.exit(not soon(read(), read(sys.argv[2]), datetime.now(timezone.utc)))
    if len(sys.argv) > 1 and not PATH.read_text().startswith(Path(sys.argv[1]).read_text()):
        sys.exit("ledger history was rewritten")
    print(f"ledger ok: {len(read())} rows")
