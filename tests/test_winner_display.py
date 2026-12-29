from datetime import datetime, timedelta, timezone

import pytest

from kilbook import espn, ledger, winners


@pytest.mark.parametrize("case", ["ok", "home_off", "duplicate_book", "duplicate_event", "provider_mismatch",
                                  "team_mismatch", "event_mismatch", "late_receipt", "no_odds", "invalid_price"])
def test_display_lock(monkeypatch, tmp_path, case):
    now = datetime.now(timezone.utc)
    start = (now + timedelta(hours=2)).isoformat()
    teams = {s: {"homeAway": s, "team": {"id": s, "displayName": s}} for s in ("home", "away")}
    o = {"provider": {"id": "100", "name": "DraftKings"},
         "moneyline": {"home": {"close": {"odds": "-150"}}, "away": {"close": {"odds": "+130"}}},
         **{s + "TeamOdds": {"team": {"id": s}} for s in teams}}
    c = dict(id="1", date=start, timeValid=True, competitors=list(teams.values()), odds=[o],
             status={"type": {"state": "pre"}})
    e = dict(id="1", date=start, season={"year": 2026}, competitions=[c])
    if case == "duplicate_book":
        c["odds"].append(o)
    if case == "provider_mismatch":
        o["provider"]["id"] = "999"
    if case == "team_mismatch":
        o["awayTeamOdds"]["team"]["id"] = "other"
    if case == "event_mismatch":
        c["id"] = "2"
    if case == "no_odds":
        c["odds"] = []
    if case in ("home_off", "invalid_price"):
        o["moneyline"]["home"]["close"]["odds"] = "OFF" if case == "home_off" else "-150.5"
    monkeypatch.setattr(espn, "_json", lambda url: {"events": [e, e] if case == "duplicate_event" else [e]})
    game = dict(espn.scoreboard("nba", now.date())[0], league="nba")
    clock = now - timedelta(seconds=1) if case == "late_receipt" else datetime.now(timezone.utc)
    row, = winners.to_lock([game], {("nba", "1"): dict(side="away", chance=60)}, set(),
                           clock, timedelta(hours=6), ledger.MARGIN)
    q = row["winner_display"]
    assert q["source_at"] is None and len(q["input_sha256"]) == 64
    if case == "ok":
        assert (q["home"], q["away"], row["price"], row["vegas"]) == (-150, 130, 130, 58.0)
        assert q["reason"] is None
    else:
        assert q["reason"] == case and row["price"] is None and "home" not in q
    assert ledger.verify(ledger.append([row], tmp_path / "test.jsonl", clock))
