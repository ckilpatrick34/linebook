import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from kilbook import ledger, live, ratings

NOW = datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)
iso = live.utc


def lock(i=1, **k):
    return {"type": "lock", "id": f"nfl-{i}-spread", "league": "nfl", "game": str(i), "kickoff": iso(NOW + timedelta(hours=3)),
            "home": "A", "away": "B", "market": "spread", "side": "home", "ours": 6.0, "vegas": 3.0, "gap": 3.0,
            "price": -110, "flag": True, "book": "X", **k}


def board(hours=3, state="pre"):
    m = {"spread": {"ours": 6.0, "vegas": 3.0, "open": 3.0, "gap": 3.0, "side": "home", "price": -110, "flag": True, "early": False}}
    return [{"league": "nfl", "id": "1", "kickoff": iso(NOW + timedelta(hours=hours)), "tbd": False, "state": state,
             "home": {"name": "A"}, "away": {"name": "B"}, "book": "X", "markets": m}]


def season(n=60):
    r = np.random.default_rng(0)
    d = pd.date_range("2024-09-01", periods=n // 4, freq="7D").strftime("%Y-%m-%d").repeat(4)
    g = pd.DataFrame({"gameday": d, "season": 2024, "week": np.arange(n) // 4 + 1, "home_team": list("ABCD") * (n // 4),
                      "away_team": list("EFGH") * (n // 4), "home_qb": None, "away_qb": None, "neutral": 0, "dome": 0,
                      "result": r.normal(0, 13, n), "total": r.normal(44, 13, n), "spread_line": r.normal(0, 5, n),
                      "total_line": r.normal(44, 4, n), "epa_margin": np.nan, "epa_total": np.nan})
    return g


@pytest.mark.parametrize("kind,p", [("margin", ratings.MARGIN), ("total", ratings.TOTAL)])
def test_prediction_ignores_own_game_and_same_day(kind, p):
    g = season()
    base = ratings.run(g, kind, p)[0]
    h = g.copy()
    h.loc[40:43, ["result", "total", "spread_line", "total_line"]] += 30
    new = ratings.run(h, kind, p)[0]
    assert np.array_equal(base[:44], new[:44])  # that day and earlier: unchanged
    assert not np.allclose(base[44:], new[44:])  # later days learn from it


def test_locks_only_inside_window_and_before_kickoff():
    assert len(live.to_lock(board(3), set(), NOW)) == 1
    assert live.to_lock(board(7), set(), NOW) == []
    assert live.to_lock(board(-1), set(), NOW) == []
    assert live.to_lock(board(.05), set(), NOW) == []
    assert live.to_lock(board(3, "in"), set(), NOW) == []
    assert live.to_lock(board(3), {"nfl-1-spread"}, NOW) == []


def test_ledger_refuses_late_duplicate_and_edited_rows(tmp_path):
    p = tmp_path / "l.jsonl"
    ledger.append([lock(1), lock(2)], p, NOW)
    before = p.read_text()
    for bad in (lock(1), lock(3, kickoff=iso(NOW)), {"type": "grade", "id": "nope"}):
        with pytest.raises(ValueError):
            ledger.append([bad], p, NOW)
    assert p.read_text() == before
    p.write_text(before.replace('"vegas":3.0', '"vegas":2.0', 1))
    with pytest.raises(ValueError):
        ledger.verify(ledger.read(p))


@pytest.mark.parametrize("side,vegas,home,away,close,price,want", [
    ("home", 3.0, 27, 20, 4.5, -110, ("W", .9091, 1.5)),
    ("away", 3.0, 27, 20, 4.5, -110, ("L", -1.0, -1.5)),
    ("away", 3.0, 23, 20, 2.0, 105, ("P", 0.0, 1.0)),
    ("away", -3.0, 20, 24, -4.0, 120, ("W", 1.2, 1.0)),
])
def test_settle_spread(side, vegas, home, away, close, price, want):
    r = ledger.settle(lock(side=side, vegas=vegas, price=price), home, away, close)
    assert (r["result"], r["units"], r["clv"]) == want


@pytest.mark.parametrize("side,want", [("over", ("W", 1.5)), ("under", ("L", -1.5))])
def test_settle_total(side, want):
    r = ledger.settle(lock(market="total", side=side, vegas=44.5), 27, 20, 46.0)
    assert (r["result"], r["clv"]) == want


def test_grades_once_and_voids_cancelled():
    rows = [lock(1), lock(2)]
    final = {("nfl", "1"): {"status": "STATUS_FINAL", "final": True, "home_score": 27, "away_score": 20},
             ("nfl", "2"): {"status": "STATUS_CANCELED", "final": False}}
    g = live.to_grade(rows, final, lambda *_: {"spread": 4.0})
    assert [x["result"] for x in g] == ["W", "V"]
    assert live.to_grade(rows + g, final, lambda *_: None) == []


def test_record_counts_flagged_picks_only(tmp_path):
    p = tmp_path / "l.jsonl"
    rows = ledger.append([lock(1), lock(2, flag=False), lock(3)], p, NOW)
    rows = ledger.append([{"type": "grade", "id": "nfl-1-spread", **ledger.settle(lock(1), 27, 20, 4.0)},
                          {"type": "grade", "id": "nfl-2-spread", **ledger.settle(lock(2), 20, 27, 2.0)}], p, NOW + timedelta(hours=8))
    r = live.record(rows)
    assert (r["flagged"]["w"], r["flagged"]["l"], r["flagged"]["pending"], r["flagged"]["clv"], r["flagged"]["beat_close"]) == (1, 0, 1, 1.0, 100.0)
    assert (r["all"]["w"], r["all"]["l"]) == (1, 1)


def test_missing_line_is_not_compared():
    assert live.compare("nfl", {"spread": 3.0, "total": 44.0}, None) == {}


def test_published_ledger_and_record_agree():
    rows = ledger.verify(ledger.read())
    assert json.loads((live.ROOT / "data" / "record.json").read_text()) == json.loads(json.dumps(live.record(rows)))


@pytest.mark.parametrize("before,vegas,ours,want", [
    ({}, 50.0, 54.0, True),            # line just appeared, still at its opener
    (None, 50.0, 54.0, False),         # game never seen before: the line may be old
    ({"total": {}}, 50.0, 54.0, False),  # line was already there last time
    ({}, 51.0, 54.0, False),           # already moved
    ({}, 50.0, 52.0, False),           # gap too small
])
def test_college_total_locks_when_line_opens(before, vegas, ours, want):
    line = {"spread": None, "total": vegas, "open_total": 50.0, "over_price": -110}
    b = [{**board(100)[0], "league": "cfb", "markets": live.compare("cfb", {"spread": 0.0, "total": ours}, line)}]
    live.mark_early(b, {"games": [] if before is None else [{"league": "cfb", "id": "1", "markets": before}]})
    got = live.to_lock(b, set(), NOW)
    assert [r["early"] for r in got] == ([True] if want else [])
