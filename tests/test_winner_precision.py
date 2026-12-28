from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from kilbook import ledger, live, winners


@pytest.mark.parametrize("p", [0.00001234567, 0.48, 0.5, 0.789123456789, 0.999987654321])
def test_home_probability_survives_lock(tmp_path, p):
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    g = dict(league="wcbb", id="1", kickoff=live.utc(now + timedelta(hours=2)),
             home_name="H", away_name="A", tbd=False)
    call = winners.pick(g, SimpleNamespace(chance=lambda row: p))
    assert call["side"] == ("home" if p >= .5 else "away")
    assert call["chance"] == round(100 * max(p, 1 - p), 1)

    def locks(x):
        return winners.to_lock([g], {("wcbb", "1"): x}, set(), now, live.LOCK_WINDOW, ledger.MARGIN)

    row, = locks(call)
    legacy, = locks(dict(side=call["side"], chance=call["chance"]))
    assert row == {**legacy, "home_probability": p}
    path = tmp_path / "winner.jsonl"
    ledger.append([row], path, now)
    saved, = ledger.verify(ledger.read(path))
    assert saved["home_probability"] == p


@pytest.mark.parametrize("p", [None, float("nan"), float("inf"), -1, 0, 1, 2])
def test_unscorable_probability_abstains(p):
    assert winners.pick({"id": "1"}, SimpleNamespace(chance=lambda row: p)) is None
