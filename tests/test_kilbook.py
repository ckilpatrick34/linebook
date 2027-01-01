import json
import random
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from kilbook import cfb, daily, deep, espn, follow, learn, ledger, live, nba_out, nhl_edge, nhl_out, post, ratings, refit, shop, winners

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
def test_college_total_locks_when_line_opens(monkeypatch, before, vegas, ours, want):
    monkeypatch.setitem(live.CONFIG["cfb"]["total"], "early_flag", 4.0)  # retired live, but the mechanism still serves NBA totals
    line = {"spread": None, "total": vegas, "open_total": 50.0, "over_price": -110}
    b = [{**board(100)[0], "league": "cfb", "markets": live.compare("cfb", {"spread": 0.0, "total": ours}, line)}]
    live.mark_early(b, {"games": [] if before is None else [{"league": "cfb", "id": "1", "markets": before}]})
    got = live.to_lock(b, set(), NOW)
    assert [r["early"] for r in got] == ([True] if want else [])


BOOK = {"book": "DraftKings", "spread": -4.5, "hs": -110.0, "as": -110.0, "total": 220.5, "op": -112.0, "up": -108.0, "hml": -150, "aml": 130,
        "o_spread": -3.5, "o_hs": -105.0, "o_as": -115.0, "o_total": 224.0, "o_op": -110.0, "o_up": -110.0, "o_hml": -130.0, "o_aml": 110.0}


def test_quotes_are_from_the_home_side_and_skip_alternate_lines():
    assert daily.quote(BOOK, "nba", "margin") == (4.5, -110, -110)
    assert daily.quote(BOOK, "nba", "total", True) == (224.0, -110, -110)
    assert daily.quote({**BOOK, "o_op": -450.0}, "nba", "total", True) is None
    assert daily.quote({**BOOK, "hml": None}, "nhl", "margin") is None
    assert daily.fair(-110, -110) == .5 and daily.fair(-150, 130) > .5
    assert daily.prime([{**BOOK, "book": "Other", "total": 1}, BOOK], "nba", "total") == ("DraftKings", (220.5, -112, -108))


@pytest.mark.parametrize("side,home,away,price,want", [("home", 3, 2, -150, ("W", .6667)), ("away", 3, 2, 130, ("L", -1.0)), ("away", 1, 4, 130, ("W", 1.3))])
def test_moneyline_pays_when_the_team_wins(side, home, away, price, want):
    r = ledger.settle(lock(market="moneyline", side=side, vegas=58.0, price=price), home, away, 60.0)
    assert (r["result"], r["units"]) == want and r["clv"] == (2.0 if side == "home" else -2.0)


def snapshot(tmp_path):
    p = {**ratings.TOTAL, "mean": 225}
    for k in ("margin", "total"):
        f = ratings.Filter(k, p)
        for t in "12":
            f._add(("t", t), 0.0, 9.0)
        daily.save(tmp_path / f"nba_{k}.npz", f, season=2027, week=250, names={"1": "A", "2": "B"}, through="2026-12-01", games=5)
    return lambda: daily.Daily("nba", {k: {"params": p} for k in ("margin", "total")}, tmp_path, tmp_path / "games.jsonl")


def test_daily_results_are_learned_once_and_replayed_exactly(tmp_path):
    make = snapshot(tmp_path)
    g = {"id": "9", "day": "2026-12-02", "season": 2027, "stype": 2, "final": True, "neutral": 0, "home_id": "1", "away_id": "2",
         "home_name": "A", "away_name": "B", "home_score": 130, "away_score": 100, "home_sp": None, "away_sp": None}
    a = make()
    before = a.price(g)
    a.add([g, {**g, "id": "8", "stype": 1}, {**g, "id": "7", "day": "2026-12-01"}, {**g, "id": "6", "final": False}], lambda i: [BOOK])
    a.add([g], lambda i: [BOOK])
    b = make()
    assert len(a.done) == len(b.done) == 1  # no preseason, nothing already in the snapshot, nothing twice
    assert a.price(g) == b.price(g) != before
    assert a.price({**g, "home_id": "77"}) is None


def test_daily_total_locks_at_the_open_but_not_later():
    line = {"spread": 4.5, "total": 224.0, "open_spread": 3.5, "open_total": 224.0, "under_price": -108, "home_price": -110}
    b = [{**board(20)[0], "league": "nba", "markets": live.compare("nba", {"spread": 9.0, "total": 219.0}, line)}]
    assert not any(x["flag"] for x in b[0]["markets"].values())
    live.mark_early(b, {"games": [{"league": "nba", "id": "1", "markets": {}}]})
    got = live.to_lock(b, set(), NOW)
    assert [(r["market"], r["side"], r["price"], r["flag"]) for r in got] == [("total", "under", -108, True)]


def test_moneyline_value_is_never_averaged_with_points():
    p = [{"market": "spread", "result": "W", "units": 1, "clv": 1.0}, {"market": "moneyline", "result": "W", "units": 1, "clv": 9.0}]
    assert live.summary(p)["clv"] == 1.0 and live.summary(p[1:])["clv"] == 9.0


def test_line_move_model_replaces_the_gap_rule_where_it_exists():
    line = {"spread": 9.5, "total": 143.5, "open_spread": 9.5, "open_total": 143.5, "home_price": -110, "over_price": -110}
    for bet in (True, False):
        b = [{**board(20)[0], "league": "ncaab", "moves": {"spread": {"by": .9, "bet": bet}, "total": {"by": 0, "bet": False}},
              "markets": live.compare("ncaab", {"spread": 14.0, "total": 160.0}, line)}]
        live.mark_early(b, {"games": [{"league": "ncaab", "id": "1", "markets": {}}]})
        got = live.to_lock(b, set(), NOW)
        assert [(r["market"], r["side"], r["move"]) for r in got] == ([("spread", "home", .9)] if bet else [])


def test_line_move_model_skips_likely_typos():
    d = daily.Daily("ncaab", live.CONFIG["ncaab"], log="/nonexistent")
    home, away = (k[1] for k in list(d.f["margin"].ix) if k[0] == "t" and k[1] in d.moves["teams"] and k[1] in ("150", "153"))
    g = {"id": "x", "day": "2026-12-23", "season": 2027, "neutral": 0, "home_id": home, "away_id": away, "home_score": None, "away_score": None}
    ours = d.price(g)
    line = lambda s, t: {"open_spread": s, "open_total": t, "home_price": -110, "away_price": -110, "over_price": -110, "under_price": -110}
    ok = d.move(g, line(ours["spread"] - 4, ours["total"] - 8))
    wild = d.move(g, line(ours["spread"] - 12, ours["total"] - 20))
    assert ok["spread"] == {"by": ok["spread"]["by"], "bet": True} and ok["total"]["bet"]
    assert wild["spread"]["by"] > ok["spread"]["by"] and not wild["spread"]["bet"] and not wild["total"]["bet"]
    assert d.move(g, {**line(1.0, 140.0), "over_price": None}) == {}


def game(i="1", home=("Kansas", "Kansas Jayhawks"), away=("Indiana State", "Indiana State Sycamores"), hours=5):
    return {"id": i, "league": "ncaab", "kickoff": iso(NOW + timedelta(hours=hours)), "when": NOW + timedelta(hours=hours), "home_names": list(home), "away_names": list(away), "home_name": home[0], "away_name": away[0]}


def test_books_are_matched_to_the_right_game_or_not_at_all():
    gs = [game(), game("2", ("Kansas State", "Kansas State Wildcats"), ("Indiana", "Indiana Hoosiers"))]
    at = gs[0]["when"]
    assert shop.match(gs, "Kansas", "Indiana St.", at) == ("1", False)
    assert shop.match(gs, "Indiana State", "Kansas", at) == ("1", True)
    assert shop.match(gs, "Kansas St", "Indiana", at) == ("2", False)
    assert shop.match(gs, "Kansas", "Indiana", at) is None  # neither game has both
    assert shop.match(gs, "Kansas", "Indiana State", at + timedelta(hours=2)) is None


def test_fair_chance_removes_the_cut():
    assert abs(shop.fair(-110, -110) - .5) < 1e-6
    assert abs(shop.fair(-200, 170) + shop.fair(170, -200) - 1) < 1e-6
    assert shop.fair(-200, 170) > .64


def feed(monkeypatch, price, fair_home=.52, line=-4.5):
    monkeypatch.setattr(shop, "LEAGUES", {"ncaab": shop.LEAGUES["ncaab"]})
    monkeypatch.setattr(shop, "pinnacle", lambda lg, g: {("1", "spread", line): (fair_home, 1 - fair_home, -110, -110, True)})
    monkeypatch.setattr(shop, "bovada", lambda lg, g: [("1", "spread", line, "home", shop.decimal(price), "Bovada")])
    monkeypatch.setattr(shop, "kalshi", lambda lg, g: [("1", "spread", line - 1, "home", 3.0, "Kalshi")])  # another number: not comparable


@pytest.mark.parametrize("price,bought", [(-110, 0), (-105, 1), (100, 1), (150, 0)])  # -0.7%, +1.5%, +4%, +30% (too good)
def test_shop_buys_only_believable_edges(monkeypatch, price, bought):
    feed(monkeypatch, price)
    locks, _ = shop.run([game()], [], NOW, {})
    assert len(locks) == bought
    if bought:
        assert (locks[0]["vegas"], locks[0]["line"], locks[0]["book"]) == (4.5, -4.5, "Bovada")
    assert shop.run([game(hours=.05)], [], NOW, {})[0] == []


def test_shop_pick_is_bought_once_tracked_and_graded_at_the_last_fair_price(monkeypatch, tmp_path):
    feed(monkeypatch, 100)
    locks, _ = shop.run([game()], [], NOW, {})
    rows = ledger.append(locks, tmp_path / "l.jsonl", NOW)
    feed(monkeypatch, 100, fair_home=.55)
    again, last = shop.run([game()], rows, NOW + timedelta(hours=1), {})
    assert again == [] and last["ncaab-1-shop"]["fair"] == .55
    final = {("ncaab", "1"): {"status": "STATUS_FINAL", "final": True, "home_score": 80, "away_score": 75}}
    g = live.to_grade(rows, final, None, last)
    assert (g[0]["result"], g[0]["units"], g[0]["value"]) == ("W", 1.0, 10.0)
    r = live.record(ledger.append(g, tmp_path / "l.jsonl", NOW + timedelta(hours=9)))
    assert r["shop"]["w"] == 1 and r["shop"]["value"] == 10.0 and r["flagged"]["w"] == 0


def test_one_book_down_leaves_the_other(monkeypatch):
    def down(lg, games):
        raise TimeoutError("down")
    feed(monkeypatch, 100)
    monkeypatch.setattr(shop, "kalshi", down)
    assert len(shop.run([game()], [], NOW, {})[0]) == 1


def price_row(i, edge, value, pred=None, book="Kalshi", day=0):
    at = NOW + timedelta(days=day, minutes=i)
    return {"league": "ncaab", "game": str(i), "market": "total", "side": "over", "line": 140.5, "book": book, "price": 100, "fair": .5, "edge": edge, "main": False,
            "at": learn.stamp(at), "kickoff": learn.stamp(at + timedelta(hours=5)), "hours": 5.0, "last": .5, "seen": "", "preds": {} if pred is None else {"1": pred}, "value": value}


def test_learner_finds_the_book_whose_edges_are_real():
    rng = random.Random(1)
    rows = [price_row(i, e := rng.uniform(-.01, .05), (100 * e if b == "Kalshi" else -3) + rng.gauss(0, 3), book=b) for i, b in enumerate(["Kalshi", "Bovada"] * 300)]
    w = learn.fit(rows)
    assert learn.fit(rows[:150]) is None
    assert learn.predict(w, price_row(0, .03, None)) > 1.5 > 0 > learn.predict(w, price_row(0, .03, None, book="Bovada"))


@pytest.mark.parametrize("n,worth,live", [(149, 3, False), (150, 3, True), (299, 3, True), (150, 0, False), (150, -3, False)])
def test_version_earns_its_place_only_at_a_check(n, worth, live):
    rng, one = random.Random(2), learn.FOUNDERS[0]
    rows = [price_row(i, .012, worth + rng.gauss(0, 4), pred=2.0) for i in range(n)]
    j = learn.judge(rows, one)
    assert (j["live"], j["bets"]) == (live, n)
    assert not learn.judge(rows, {**one, "id": 2})["bets"]  # another version gets no credit for these
    # Beating nothing is not enough: it must also beat the fixed rule over the same period.
    better = [{**price_row(10_000 + i, .02, worth + 5, pred=0.0), "at": rows[1]["at"], "kickoff": rows[1]["kickoff"]} for i in range(50)]
    assert not learn.judge(rows + better, one)["live"]


def test_bar_rises_with_every_version_and_check():
    assert 2.7 < learn.bar(1, 1) < learn.bar(1, 2) < learn.bar(7, 2) < learn.bar(40, 9)
    p = lambda k, j: 1 - learn.NormalDist().cdf(learn.bar(k, j))
    assert sum(p(k, j) for k in range(1, 60) for j in range(1, 60)) < .01


def grown(n=400):
    """Prices where Kalshi is right and Pinnacle is noise; version 1 bets well, version 3 badly, the rest never."""
    rng = random.Random(5)
    rows = [{**price_row(i, rng.uniform(-.01, .05), 0, day=i % 20), "kal": rng.uniform(-.04, .04)} for i in range(n)]
    return [{**r, "value": round(100 * r["kal"] + rng.gauss(0, 2), 2), "preds": {"1": 2.0 if r["kal"] > .01 else -2.0, "3": 2.0 if r["kal"] < -.01 else -2.0}} for r in rows]


def test_weakest_version_is_replaced_by_a_changed_copy_of_the_best(tmp_path):
    state = learn.Learner(tmp_path, NOW).herd.state
    rows = grown()
    assert learn.evolve(state, rows, NOW + timedelta(days=6)) is None and learn.evolve(state, rows[:299], NOW + timedelta(days=8)) is None
    born = learn.evolve(state, rows, NOW + timedelta(days=8))
    assert (born["id"], born["from"], state["retired"][0]["id"], len(state["versions"])) == (7, 1, 3, 6)
    assert learn.judge(rows, born)["bets"] == 0  # its record starts at zero
    assert learn.evolve(state, rows, NOW + timedelta(days=9)) is None


def test_live_version_is_never_retired(monkeypatch, tmp_path):
    state = learn.Learner(tmp_path, NOW).herd.state
    real = learn.judge
    monkeypatch.setattr(learn, "judge", lambda c, v: {**real(c, v), "live": v["id"] == 3})
    learn.evolve(state, grown(), NOW + timedelta(days=8))
    assert 3 in [v["id"] for v in state["versions"]]


def test_drift_is_how_far_pinnacle_moved_toward_the_bet(monkeypatch, tmp_path):
    for minutes, want in ((15, 2.0), (90, None)):
        d = tmp_path / str(minutes)
        d.mkdir()
        feed(monkeypatch, 100, fair_home=.50)
        shop.run([game()], [], NOW, {}, learn.Learner(d, NOW, d))
        feed(monkeypatch, 100, fair_home=.52)
        shop.run([game()], [], NOW + timedelta(minutes=minutes), {}, look := learn.Learner(d, NOW, d))
        assert look.fresh[0]["drift"] == want


def test_learner_writes_a_price_once_tracks_it_and_settles_it(monkeypatch, tmp_path):
    feed(monkeypatch, 100)
    look = learn.Learner(tmp_path)
    shop.run([game()], [], NOW, {}, look)
    assert len(look.open) == 1
    feed(monkeypatch, 100, fair_home=.525)  # small move: refreshed, and written again only when it crosses a step
    shop.run([game()], [], NOW + timedelta(hours=4, minutes=30), {}, look := learn.Learner(tmp_path))
    assert {r["last"] for r in look.open.values()} == {.525}
    shop.run([], [], NOW + timedelta(hours=6), {}, look := learn.Learner(tmp_path))
    assert not look.open and {r["value"] for r in look.closed} == {5.0, None} and learn.Learner(tmp_path).closed == look.closed


def test_stale_last_price_teaches_nothing(monkeypatch, tmp_path):
    feed(monkeypatch, 100)
    shop.run([game()], [], NOW, {}, learn.Learner(tmp_path))
    shop.run([], [], NOW + timedelta(hours=6), {}, look := learn.Learner(tmp_path))
    assert [r["value"] for r in look.closed] == [None]


def test_only_the_leading_version_posts(monkeypatch, tmp_path):
    feed(monkeypatch, 100)
    monkeypatch.setattr(learn, "predict", lambda w, r, inputs: 3.0)
    for k, (lead, rules) in enumerate(((None, ["shop"]), (3, ["shop", "learned"]))):
        (d := tmp_path / str(k)).mkdir()
        look = learn.Learner(d, NOW)
        look.herd.weights = {v["id"]: {"one": 1} for v in look.herd.state["versions"]}
        look.herd.leader = lambda: lead
        assert [r["rule"] for r in shop.run([game()], [], NOW, {}, look)[0]] == rules


def test_fixed_rule_stops_itself_when_losing():
    lock = [{"type": "lock", "id": str(i), "rule": "shop"} for i in range(100)]
    grade = lambda v: [{"type": "grade", "id": str(i), "value": v + i % 3} for i in range(100)]
    assert shop.stopped(lock + grade(-4)) and not shop.stopped(lock + grade(-1)) and not shop.stopped(lock[:99] + grade(-4)[:99])


def test_kalshi_middle_is_a_signal_not_a_price(monkeypatch, tmp_path):
    feed(monkeypatch, -115, fair_home=.50)  # dear by Pinnacle, cheap by Kalshi
    monkeypatch.setattr(shop, "kalshi", lambda lg, g: [("1", "spread", -4.5, "away", .42, "middle")])
    found, _ = shop.look("ncaab", [game()])
    assert [(o["book"], o["edge"], o["kal"]) for o in found] == [("Bovada", -.0652, .0843)]
    assert shop.run([game()], [], NOW, {}, look := learn.Learner(tmp_path))[0] == [] and len(look.open) == 1


def test_learner_can_side_with_kalshi():
    rng = random.Random(3)
    rows = [{**price_row(i, rng.uniform(-.05, .05), 0), "kal": rng.uniform(-.05, .05)} for i in range(400)]
    rows = [{**r, "value": 80 * r["kal"] + 10 * r["edge"] + rng.gauss(0, 2)} for r in rows]
    w = learn.fit(rows)
    assert w["kal"] > .6 and w["edge"] < .3


def test_chance_at_a_number_pinnacle_dropped():
    bell = learn.NormalDist()
    ref = {("1", "total", n): (1 - bell.cdf((n - 140.3) / 17),) for n in (138, 138.5, 139, 139.5, 140, 140.5, 141)}
    ref |= {("1", "spread", n): (bell.cdf((n + 6.2) / 11),) for n in (-7, -6.5, -6, -5.5)}
    assert shop.chance(ref, "ncaab", "1", "total", 139) == ref["1", "total", 139][0]
    assert abs(shop.chance(ref, "ncaab", "1", "total", 144.5) - (1 - bell.cdf(4.2 / 17))) < .002
    assert abs(shop.chance(ref, "ncaab", "1", "spread", -9.5) - bell.cdf(-3.3 / 11)) < .002
    assert shop.chance(ref, "ncaab", "1", "total", 160) is None  # too far
    assert shop.chance(ref, "nfl", "1", "spread", -9.5) is None and shop.chance(ref, "nhl", "1", "total", 144.5) is None  # not trusted there
    assert shop.chance({k: v for k, v in list(ref.items())[:2]}, "ncaab", "1", "total", 144.5) is None


def tick(minute, lo, hi):
    return {"end_period_ts": int(NOW.timestamp()) + 60 * minute, "price": {"low_dollars": str(lo), "high_dollars": str(hi)}}


@pytest.mark.parametrize("yes,price,candle,want", [
    (True, .48, tick(5, .48, .50), "at"), (True, .48, tick(5, .47, .50), "through"), (True, .48, tick(5, .49, .50), None),
    (False, .48, tick(5, .50, .52), "at"), (False, .48, tick(5, .50, .53), "through"), (False, .48, tick(5, .40, .51), None),
    (True, .48, tick(1, .40, .50), None),  # the minute it was posted in
    (True, .48, tick(90, .40, .50), None),  # after it was pulled
])
def test_posted_price_is_filled_only_when_the_market_goes_through_it(yes, price, candle, want):
    start = int(NOW.timestamp()) + 60
    assert post.touched([candle], {"yes": yes, "price": price}, start, start + 1800) == want


def test_posting_life_cycle(monkeypatch, tmp_path):
    offers = [("1", "spread", -4.5, "home", (.48, "T1", True, .49), "post"), ("1", "spread", -4.5, "away", (.50, "T1", False, .51), "post")]
    feed(monkeypatch, -115, fair_home=.50)
    monkeypatch.setattr(shop, "kalshi", lambda lg, g: offers)
    calls = []
    def get(url):
        calls.append(url)
        return {"markets": [{"market_ticker": "T1", "candlesticks": [tick(5, .46, .5)]}]}
    p = post.Poster(tmp_path, get)
    p.check(NOW)
    shop.run([game()], [], NOW, {}, None, p)
    assert calls == [] and [(o["side"], o["price"], o["edge"]) for o in p.open.values() if not o.get("scout")] == [("home", .48, .0323)]  # the other side is not cheap
    assert sorted((o["side"], o["edge"]) for o in p.open.values() if o.get("scout")) == [("away", -.0087), ("home", .0323)]
    later = NOW + timedelta(minutes=15)
    p = post.Poster(tmp_path, get)
    p.check(later)
    feed(monkeypatch, -115, fair_home=.46)
    monkeypatch.setattr(shop, "kalshi", lambda lg, g: offers)
    shop.run([game()], [], NOW + timedelta(hours=4, minutes=30), {}, None, p)
    assert [k for k in p.filled] == ["ncaab-1-spread", "ncaab-1-spread-home-scout"]  # taken once each
    assert "ncaab-1-spread" not in p.open
    p = post.Poster(tmp_path, get)
    shop.run([], [], NOW + timedelta(hours=6), {}, None, p)
    r = p.report()
    assert (r["filled"], r["games"], r["passed"]) == (1, 1, False) and r["value"] == round(100 * (.46 / post.cost(.48, "ncaab", "spread") - 1), 2) < 0


@pytest.mark.parametrize("n,worth,passed,stopped", [(149, 2, False, False), (150, 2, True, False), (150, 0, False, False), (150, -2, False, True)])
def test_posting_is_judged_only_at_a_check(tmp_path, n, worth, passed, stopped):
    rng = random.Random(4)
    p = post.Poster(tmp_path, None)
    p.done = [{"key": str(i), "league": "nba", "game": str(i), "kickoff": str(1000 + i), "value": worth + rng.gauss(0, 5)} for i in range(n)]
    assert (p.report()["passed"], p.report()["stopped"]) == (passed, stopped)


def test_nhl_totals_have_no_posting_fee():
    assert post.cost(.5, "nhl", "total") == .5 and post.cost(.5, "nhl", "moneyline") == post.cost(.5, "nba", "total") == .5 + .0175 / 4


def test_a_price_is_never_graded_against_itself(monkeypatch, tmp_path):
    feed(monkeypatch, 100)
    shop.run([game()], [], NOW, {}, learn.Learner(tmp_path))
    r = json.loads((tmp_path / "watch.json").read_text()).popitem()[1]
    assert learn.worth({**r, "seen": r["at"], "kickoff": learn.stamp(NOW + timedelta(minutes=30))}, 2.0) is None
    assert learn.worth({**r, "seen": learn.stamp(NOW + timedelta(minutes=15)), "kickoff": learn.stamp(NOW + timedelta(minutes=30))}, 2.0) == 4.0
    (tmp_path / "learned.jsonl").write_text(json.dumps({**r, "seen": r["at"], "value": 4.0}) + "\n")
    assert learn.Learner(tmp_path).closed[0]["value"] is None
    late = learn.Learner(tmp_path / "..", NOW)
    late.open = {}
    shop.run([game(hours=.4)], [], NOW, {}, late)
    assert not late.open


def test_unpublished_lock_goes_out_before_its_game(tmp_path):
    lock = {"type": "lock", "id": "a", "kickoff": iso(NOW + timedelta(hours=1))}
    assert not ledger.soon([lock], [], NOW) and ledger.soon([lock], [], NOW + timedelta(minutes=40)) and not ledger.soon([lock], [lock], NOW + timedelta(minutes=40))


def test_draftkings_prices_from_the_scoreboard():
    now = lambda line, odds: {"close": {"line": line, "odds": odds}, "open": {"line": "-1.5", "odds": "-110"}}
    c = {"odds": [{"provider": {"name": "DraftKings"}, "moneyline": {"home": {"close": {"odds": "-148"}}, "away": {"close": {"odds": "OFF"}}},
                   "pointSpread": {"home": now("-3.5", "-103"), "away": now("+3.5", "EVEN")}, "total": {"over": now("o207.5", "-112"), "under": now("u207.5", "-108")}}]}
    assert espn.draftkings(c) == [("moneyline", 0.0, "home", -148), ("spread", -3.5, "home", -103), ("spread", -3.5, "away", 100), ("total", 207.5, "over", -112), ("total", 207.5, "under", -108)]
    assert espn.draftkings({}) == espn.draftkings({"odds": [None]}) == []


def test_follower_sides_with_kalshi_at_a_slower_book(monkeypatch, tmp_path):
    feed(monkeypatch, -105, fair_home=.50)  # dear by Pinnacle
    monkeypatch.setattr(shop, "kalshi", lambda lg, g: [("1", "spread", -4.5, "away", .46, "middle")])  # Kalshi: home .54
    go = lambda when, games: shop.run(games, [], when, {}, None, None, f := follow.Follower(tmp_path)) and f
    dk = [("spread", -4.5, "home", -120), ("spread", -4.5, "away", 100)]
    f = go(NOW, [{**game(), "dk": dk}])
    assert [(o["book"], o["side"], o["price"], o["kalshi"], o["edge"], o["lasted"]) for o in f.open.values()] == [("Bovada", "home", -105, .54, .0543, None)]
    f.close(NOW, {})
    feed(monkeypatch, -115, fair_home=.55)  # the price is gone, and Pinnacle has come round
    f = go(NOW + timedelta(hours=4, minutes=30), [game()])
    f.close(NOW + timedelta(hours=6), {})
    f = follow.Follower(tmp_path)
    assert not f.open and (f.done[0]["lasted"], f.done[0]["value"], f.done[0]["units"]) == (False, 7.38, None)
    f.close(NOW + timedelta(hours=9), {("ncaab", "1"): {"final": True, "home_score": 80, "away_score": 75}})
    r = follow.Follower(tmp_path).report()["Bovada"]
    assert (r["games"], r["settled"], r["units"], r["lasting"]) == (1, 1, .95, 0)
    assert not go(NOW, [game(hours=.3)]).open  # too late to be graded


@pytest.mark.parametrize("side,line,pay,want", [("home", -4.5, 2.0, True), ("home", -4, 2.0, True), ("home", -5, 2.0, False), ("away", -5, 2.0, True), ("away", -4, 2.0, False), ("home", -4.5, 1.9, False)])
def test_a_price_lasts_only_if_it_is_still_as_good(side, line, pay, want):
    assert follow.as_good({"side": side, "line": -4.5, "pay": 2.0}, line, pay) == want
    assert follow.as_good({"side": "over", "line": 140, "pay": 2.0}, 139, 2.0) and not follow.as_good({"side": "under", "line": 140, "pay": 2.0}, 139, 2.0)


@pytest.mark.parametrize("n,worth,lasted,passed,stopped", [(49, 3, True, False, False), (50, 3, True, True, False), (50, 3, False, False, False), (50, 0, True, False, False), (50, -3, True, False, True)])
def test_following_is_judged_only_at_a_check(tmp_path, n, worth, lasted, passed, stopped):
    rng, f = random.Random(6), follow.Follower(tmp_path)
    f.done = [{"league": "nba", "game": str(i), "book": "Bovada", "kickoff": str(1000 + i), "value": worth + rng.gauss(0, 4), "lasted": lasted, "units": None} for i in range(n)]
    r = f.report()
    assert (r["Bovada"]["passed"], r["Bovada"]["stopped"], r["DraftKings"]["games"]) == (passed, stopped, 0)


def results(n=2400, teams=12, seed=8):
    """Made-up seasons where better teams win more and home field is worth 3 points."""
    rng = random.Random(seed)
    skill, rows = {str(i): rng.gauss(0, 7) for i in range(teams)}, []
    for i in range(n):
        h, a = rng.sample(sorted(skill), 2)
        rows.append({"day": (datetime(2022, 11, 1) + timedelta(days=i // 4 + (i // 800) * 160)).date().isoformat(), "season": 2023 + i // 800, "home_team": h, "away_team": a, "home_qb": None, "away_qb": None,
                     "neutral": 0, "epa_margin": None, "margin": round(3 + skill[h] - skill[a] + rng.gauss(0, 12)) or 1})
    return skill, rows


def test_winner_model_learns_teams_and_is_honest_about_its_chances():
    skill, rows = results()
    w = winners.Winners(json.loads(winners.SETTINGS.read_text())["nba"])
    w.run(rows[:1600])
    w.train()
    _, X = w.run(rows[1600:])
    p, won = 1 / (1 + winners.np.exp(-X @ w.w)), winners.np.array([r["margin"] > 0 for r in rows[1600:]])
    assert ((p > .5) == won).mean() > .64 and abs(winners.np.maximum(p, 1 - p).mean() - ((p > .5) == won).mean()) < .05
    best, worst = max(skill, key=skill.get), min(skill, key=skill.get)
    ask = lambda h, a: w.chance({**rows[-1], "day": "2027-01-01", "home_team": h, "away_team": a})
    assert ask(best, worst) > .8 > .5 > ask(worst, best) and ask("new", best) is None


def test_winner_model_never_sees_a_price_or_the_future():
    _, rows = results(400)
    w = lambda rs: winners.Winners(json.loads(winners.SETTINGS.read_text())["nba"]).run(rs)[1]
    changed = [{**r, "margin": -r["margin"]} if r["day"] == rows[-1]["day"] else {**r, "fav": .9, "lines": {"margin": 50}} for r in rows]
    assert (w(rows) == w(changed)).all()  # prices and the day's own results change nothing


def test_winner_snapshot_resumes_where_it_stopped(tmp_path):
    _, rows = results(1200)
    day = rows[900]["day"]
    p = json.loads(winners.SETTINGS.read_text())["nba"]
    a, whole = winners.Winners(p), winners.Winners(p)
    whole.run(rows)
    a.run([r for r in rows if r["day"] < day])
    winners.snapshot(a, tmp_path / "s.npz")
    b = winners.resume("nba", [{**r, "home_score": r["margin"], "away_score": 0} for r in rows if r["day"] >= day], tmp_path / "s.npz")
    assert abs(b.chance({**rows[-1], "day": "2024-06-01"}) - whole.train().chance({**rows[-1], "day": "2024-06-01"})) < .002


def test_winner_is_locked_once_graded_and_kept_apart_from_bets(tmp_path):
    g = {**game(), "tbd": False, "dk": [("moneyline", 0.0, "home", -150), ("moneyline", 0.0, "away", 130)]}
    bare = {**game("2"), "tbd": False}
    calls = {("ncaab", "1"): {"side": "away", "chance": 61.0}, ("ncaab", "2"): {"side": "home", "chance": 70.0}}
    lock = lambda now, locked=(): winners.to_lock([g, bare], calls, set(locked), now, live.LOCK_WINDOW, ledger.MARGIN)
    rows = lock(NOW)
    assert [(r["side"], r["price"], r["vegas"]) for r in rows] == [("away", 130, 58.0), ("home", None, None)]
    assert lock(NOW, [r["id"] for r in rows]) == lock(NOW - timedelta(hours=2)) == lock(NOW + timedelta(hours=5)) == []
    led = ledger.append(rows, tmp_path / "l.jsonl", NOW)
    final = {("ncaab", i): {"status": "STATUS_FINAL", "final": True, "home_score": 60, "away_score": 70} for i in "12"}
    r = live.record(ledger.append(live.to_grade(led, final, None), tmp_path / "l.jsonl", NOW + timedelta(hours=9)))
    a = r["winners"]["all"]
    assert (a["right"], a["wrong"], a["both"], a["us"], a["favorite"], a["units"], a["priced"]) == (1, 1, 1, 100.0, 0.0, 1.3, 1)
    assert r["picks"] == [] and r["all"]["w"] == r["shop"]["w"] == 0


def deep_game(hours=20, total=150.5, over=-110, i="1"):
    dk = [] if total is None else [("total", total, "over", over), ("total", total, "under", -110)]
    return {**game(i, hours=hours), "dk": dk}


def deep_look(monkeypatch, tmp_path, g, seen, by=8, now=NOW):
    (tmp_path / "deep_stack.json").write_text(json.dumps({"ncaab": {k: {"mu": [0] * 4, "sd": [1] * 4, "w": [.25] * 4, "b": 0, "spread": 17} for k in ("margin", "total")}}))
    monkeypatch.setattr(deep, "STATE", tmp_path)
    return deep.look([g], {"ncaab": {"1": {"margin": [3] * 4, "total": [150.5 + by] * 4}}}, seen, now, ledger.MARGIN)


def test_deep_model_bets_only_on_a_line_it_has_just_seen_appear(monkeypatch, tmp_path):
    seen = {}
    assert deep_look(monkeypatch, tmp_path, deep_game(), seen) == []  # already there at our first look: not new
    seen = {}
    assert deep_look(monkeypatch, tmp_path, deep_game(total=None), seen) == [] and seen["ncaab-1-total"] is False
    r, = deep_look(monkeypatch, tmp_path, deep_game(), seen)
    assert (r["side"], r["vegas"], r["ours"], r["price"], r["flag"]) == ("over", 150.5, 158.5, -110, True)
    assert deep_look(monkeypatch, tmp_path, deep_game(), seen) == []  # one chance
    assert deep_look(monkeypatch, tmp_path, deep_game(total=None), seen) == [] and seen["ncaab-1-total"] is True  # a line that vanishes and returns is not new


@pytest.mark.parametrize("by,over,side", [(8, -110, "over"), (-8, -110, "under"), (1, -110, None), (8, -170, None), (3, -140, None)])
def test_deep_model_needs_a_price_worth_more_than_it_costs(monkeypatch, tmp_path, by, over, side):
    got = deep_look(monkeypatch, tmp_path, deep_game(over=over), {"ncaab-1-total": False}, by)
    assert [r["side"] for r in got] == ([side] if side else [])


def test_deep_pick_is_graded_on_results_and_on_the_closing_line(monkeypatch, tmp_path):
    rows = ledger.append(deep_look(monkeypatch, tmp_path, deep_game(), {"ncaab-1-total": False}), tmp_path / "l.jsonl", NOW)
    final = {("ncaab", "1"): {"status": "STATUS_FINAL", "final": True, "home_score": 80, "away_score": 75}}
    g, = live.to_grade(rows, final, lambda lg, i: {"total": 153.5})
    assert (g["result"], g["clv"]) == ("W", 3.0) and 2 < g["value"] < 10
    r = live.record(ledger.append([g], tmp_path / "l.jsonl", NOW + timedelta(hours=30)))
    assert r["deep"]["w"] == 1 and r["deep"]["next"] == 100 and r["flagged"]["w"] == r["all"]["w"] == 0


@pytest.mark.parametrize("n,worth,passed,stopped", [(99, 5, False, False), (100, 5, True, False), (100, 0, False, False), (100, -5, False, True)])
def test_deep_model_is_judged_only_at_a_check(n, worth, passed, stopped):
    rng = random.Random(9)
    v = deep.verdict([{"kickoff": str(i), "id": str(i), "value": worth + rng.gauss(0, 10)} for i in range(n)])
    assert (v["passed"], v["stopped"]) == (passed, stopped)


def test_deep_model_reads_only_the_past():
    rng, stat = random.Random(1), len(deep.STAT)
    rows = [{"id": str(i), "season": 2027, "neutral": 0, "home_team": h, "away_team": a, "home_qb": None, "away_qb": None, "dome": 0, "day": i // 2, "week": i // 14, "margin": rng.gauss(3, 10), "total": rng.gauss(140, 10)}
            for i in range(60) for h, a in [rng.sample("ABCD", 2)]]
    def made(rows, scale):
        box = {}
        for r in rows:
            for t in (r["home_team"], r["away_team"]):
                ps = [(f"{t}{k}", 20.0 + k, k < 5, np.arange(1, stat + 1) * (scale if r["day"] >= 18 else 1.0)) for k in range(7)]
                box.setdefault(r["id"], {})[t] = (np.sum([p[3] for p in ps], 0), ps)
        g = pd.DataFrame(rows)
        par = json.loads((live.ROOT / "kilbook" / "config.json").read_text())["ncaab"]
        K = {(k, l): deep.kalman(g, k, par[k]["params"], 1, False) for k in ("margin", "total") for l in (False, True)}
        return deep.build(g, box, K, 1)
    a = made(rows, 1.0)
    b = made([{**r, "margin": float("nan"), "total": float("nan")} if r["day"] >= 18 else r for r in rows], 9.0)  # everything from day 18 on is changed or missing
    upto = [i for i, r in enumerate(rows) if r["day"] <= 19]  # with a day's lag, day 19 still knows nothing of day 18
    assert a[0].iloc[upto].equals(b[0].iloc[upto]) and (a[1][upto] == b[1][upto]).all() and (a[2][upto] == b[2][upto]).all()
    assert (a[1][-1] != b[1][-1]).any()


def test_the_board_keeps_the_shape_chaptiv_reads():
    """The Chaptiv app reads data/board.json from the main branch (its src/linebook.js). Moving or renaming these breaks its Linebook page."""
    b = json.loads((live.ROOT / "data" / "board.json").read_text())
    ledger.when(b["updated"])
    for g in b["games"]:
        assert g["league"] and g["id"] and g["home"]["name"] and g["away"]["name"] and isinstance(g["tbd"], bool)
        ledger.when(g["kickoff"])
        for m in g["markets"].keys() & {"spread", "total"}:
            assert {"ours", "vegas"} <= g["markets"][m].keys()


def test_college_football_spreads_from_plays_expire(tmp_path):
    p, now = tmp_path / "ours.json", datetime(2026, 12, 23, tzinfo=timezone.utc)
    assert cfb.ours(p, now) == {}
    for days, want in ((1, {"7": -3.5}), (4, {})):
        p.write_text(json.dumps({"made": (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"), "games": {"7": -3.5}}))
        assert cfb.ours(p, now) == want


def test_college_football_model_reads_only_the_past():
    rng = random.Random(2)
    def row(i, h, a):
        r = {"gameday": str(datetime(2012, 9, 1).date() + timedelta(days=i // 3)), "season": 2012 + (i >= 45), "week": i // 12, "home_team": h, "away_team": a, "neutral": 0, "dome": 0, "playoff": 0,
             "result": rng.gauss(3, 14), "total": rng.gauss(55, 12), "spread_line": rng.gauss(3, 7), "total_line": 55.0}
        for s, t in (("home", h), ("away", a)):
            r |= {f"{s}_{c}": rng.uniform(1, 9) for c in ("epa", "clean", "sp", "turns", "ep", "er", "good")} | {f"{s}_n": 60.0, f"{s}_np": 30.0, f"{s}_nr": 30.0, f"{s}_qb": f"{t} {rng.randint(1, 2)}"}
        return r
    g = pd.DataFrame([row(i, *rng.sample("ABCDEFG", 2)) for i in range(90)])
    day = g.gameday[60]
    later = g.gameday >= day
    changed = g.copy()
    for c in ["result", "total", "spread_line", *(c for c in g if c[:5] in ("home_", "away_") and g[c].dtype.kind == "f")]:
        changed.loc[later, c] = -5.0
    changed.loc[later, ["home_qb", "away_qb"]] = "Somebody Else"
    out = []
    for d in (g, changed):  # the point values are fitted once on 2006-2020 and fixed, so both versions share them
        s = cfb.signals(g).assign(**{c: d[c] for c in d})
        fresh = cfb.signals(d)
        s["home_guess"], s["away_guess"] = fresh.home_guess, fresh.away_guess
        s.loc[later, ["epa_margin", "luck_margin", "epa_total", "luck_total"]] *= 1.0 if d is g else -3.0
        b = cfb.base(s)
        out.append(cfb.features(s, b["margin"], b["total"]))
    upto = g.gameday <= day
    assert (out[0][upto].d_clean != 0).any() and out[0][upto].equals(out[1][upto]) and not out[0].equals(out[1])


def test_standing_orders_are_checked_in_requests_kalshi_accepts(tmp_path):
    now = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
    p = post.Poster(tmp_path, None, now=now)
    o = {"at": (now - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ"), "kickoff": "2026-12-24T00:00:00Z", "price": .4, "yes": True, "fair": .5}
    p.open, asked = {str(i): {**o, "ticker": f"T{i}"} for i in range(120)}, []
    def get(url):
        q = dict(x.split("=") for x in url.split("?")[1].split("&"))
        n = q["market_tickers"].split(",")
        assert len(n) * (int(q["end_ts"]) - int(q["start_ts"])) / 60 <= 10000
        asked.extend(n)
        return {"markets": []}
    p.get = get
    p.check(now)
    assert len(asked) == 120 and p.open == {}


def test_nba_line_knows_who_is_out(tmp_path):
    r = nba_out.Rosters()
    star = lambda t: [(f"{t}{k}", 34.0 if k < 2 else 25.0, 25.0 if k == 0 else 9.0) for k in range(9)]
    for d in range(1, 8):
        r.learn(d, {"1": star("a"), "2": star("b")})
    r.learn(8, {"3": [("a8", 25.0, 9.0)]})  # traded
    t = r.teams()
    assert t["1"]["moved"] == ["a8"] and t["2"]["moved"] == []
    line = lambda h=(), a=(): nba_out.price(3.0, t["1"], t["2"], 9, set(h), set(a))
    assert line(["a0"]) < line() - 1 and line(a=["b0"]) > line() + 1 and line(["nobody"]) == line()

    now = datetime(2026, 12, 23, 23, 40, tzinfo=timezone.utc)
    (tmp_path / "nba_rosters.json").write_text(json.dumps({"made": "2026-12-23T12:00:00Z", "through": "2026-12-22", "teams": {k: t[k] for k in "12"}}))
    g = {"id": "9", "kickoff": "2026-12-24T00:00Z", "tbd": False, "home_id": 1, "away_id": 2, "day": str(datetime.fromordinal(9).date())}
    page = {"injuries": [{"id": "1", "injuries": [{"status": s, "athlete": {"links": [{"href": f"https://x/nba/player/_/id/{i}/n"}]}} for s, i in (("Out", 77), ("Day-To-Day", 78))]}]}
    assert nba_out.listed_out(page) == {"1": ["77"]}
    watch = lambda games, done, at: nba_out.watch(games, {"9": 3.0}, done, tmp_path, at, lambda url: page)
    read = lambda: json.loads((tmp_path / "nba_out.json").read_text())
    watch([g], [], now - timedelta(hours=3))
    assert read() == {}  # too early
    watch([g], [], now)
    assert read()["9"]["old"] == 3.0 and set(read()["9"]["out"]) == {"77", "a8"}
    kept = read()["9"]
    watch([g], [], now + timedelta(minutes=25))  # already started
    assert read()["9"] == kept
    over = [{"id": "9", "home_score": 110, "away_score": 100, "lines": {"margin": 4.5}}]
    for _ in range(2):
        watch([], over, now + timedelta(hours=4))
    rows = [json.loads(x) for x in (tmp_path / "nba_out.jsonl").read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["margin"] == 10 and rows[0]["close"] == 4.5 and rows[0]["new"] == kept["new"]


def test_nhl_chance_knows_shots_goalies_and_rest(tmp_path):
    assert nhl_out.key("Jacob Markström") == nhl_out.key("J. Markstrom") != nhl_out.key("Jake Allen")
    f = nhl_out.Form()
    for d in range(1, 40, 2):  # A outshoots B every time; its goalie stops more
        f.learn(d, 2027, [(0, {"home": ("AAA", "g one", [("g one", 20.0, 19.0)]), "away": ("BBB", "h two", [("h two", 36.0, 32.0)])})])
    o = f.out()
    p = lambda h="G. One", a="H. Two", day=45, home="AAA", away="BBB": nhl_out.chance(.5, o, home, away, (h, a), day)
    assert p() > .5 > p(home="BBB", away="AAA", h="H. Two", a="G. One")
    assert p(h=None, a=None) == pytest.approx(p(), abs=.01)  # not announced: his team's usual goaltending
    assert p(h="Nobody Known") < p()
    o["teams"]["AAA"]["day"] = 44
    assert p() < nhl_out.chance(.5, f.out(), "AAA", "BBB", ("G. One", "H. Two"), 45)  # played yesterday

    now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
    (tmp_path / "nhl_form.json").write_text(json.dumps({"made": "2026-12-26T06:00:00Z", **f.out()}))
    g = {"id": "5", "kickoff": "2026-12-27T00:00Z", "tbd": False, "home_abbr": "AAA", "away_abbr": "BBB", "home_sp_name": None, "away_sp_name": None, "day": "2026-12-26"}
    look = lambda at, price, done=(), games=(g,): nhl_out.watch(games, {"5": 50.0}, {"5": {"home_price": price, "away_price": 100}}, done, tmp_path, at)
    read = lambda: json.loads((tmp_path / "nhl_out.json").read_text())["5"]
    look(now, -110)
    look(now + timedelta(hours=6), -150)
    assert read()["first"]["home"] == -110 and "last" not in read()
    look(now + timedelta(hours=11, minutes=30), -130)
    look(now + timedelta(hours=12, minutes=5), -999)  # started
    assert read()["first"]["home"] == -110 and read()["last"]["home"] == -130
    over = [{"id": "5", "home_score": 3, "away_score": 1, "lines": {"margin": 0.5}}]
    look(now + timedelta(hours=16), 0, over, ())
    look(now + timedelta(hours=17), 0, over, ())
    rows = [json.loads(x) for x in (tmp_path / "nhl_out.jsonl").read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["margin"] == 2 and 50 < rows[0]["close"] < 65


def test_nhl_site_chance_falls_back_and_undoes_itself(tmp_path):
    now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
    g = {"id": "5", "home_abbr": "AAA", "away_abbr": "BBB", "day": "2026-12-26"}
    team = {"ref": 0.0, "shots": 10.0, "day": 0}
    shown = lambda at=now: nhl_out.shown([g], {"5": 50.0}, tmp_path, at)
    assert shown() == {}  # no form file: the plain rating stays
    (tmp_path / "nhl_form.json").write_text(json.dumps({"made": "2026-12-26T06:00:00Z", "teams": {"AAA": team, "BBB": team | {"shots": 0.0}}, "goalies": {}}))
    assert shown()["5"] > 55 and shown(now + timedelta(hours=40)) == {}
    log = lambda new, n: (tmp_path / "nhl_out.jsonl").write_text((json.dumps({"id": "1", "margin": 1, "last": {"old": 55, "new": new}}) + "\n") * n)
    for new, n, on in ((50, 299, True), (50, 300, False), (60, 300, True)):
        log(new, n)
        assert bool(shown()) is on
    log(60, 300)
    with open(tmp_path / "nhl_out.jsonl", "a") as f:  # decided once, on the first 300
        f.write((json.dumps({"id": "2", "margin": -1, "last": {"old": 55, "new": 99}}) + "\n") * 50)
    assert shown()


def test_nhl_edge_keeps_the_best_price_and_grades_it(tmp_path):
    r = nhl_edge.form([(2026, "AAA", "BBB", 3.0)] * 30 + [(2027, "BBB", "AAA", nhl_edge.HFA)])
    assert r["AAA"] == -r["BBB"] > 0.5
    now, start = datetime(2026, 12, 26, 12, tzinfo=timezone.utc), datetime(2026, 12, 27, 0, tzinfo=timezone.utc)
    (tmp_path / "nhl_form.json").write_text(json.dumps({"made": "2026-12-26T06:00:00Z", "teams": {t: {"day": 0} for t in ("AAA", "BBB")}, "xg": {"AAA": 1.0, "BBB": -1.0}}))
    g = {"id": "5", "start": start, "tbd": False, "home_abbr": "AAA", "away_abbr": "BBB", "day": "2026-12-26"}
    def see(at, fair, offers=()):
        e = nhl_edge.Edge(tmp_path)
        e.see({"5": g}, offers, {("5", "moneyline", 0): (fair, 1 - fair, -105, -105, True)}, at, shop.decimal)
        e.close([], at)
        return e.open["5"]
    o = see(now, .50, [("5", "home", 2.1, "Bovada"), ("5", "home", 2.0, "Kalshi"), ("6", "away", 9.0, "Kalshi")])
    assert o["first"]["home"] == [2.1, "Bovada"] and o["first"]["away"][1] == "Pinnacle" and .55 < o["first"]["new"] < .6 and "last" not in o
    see(now + timedelta(hours=11, minutes=30), .52)
    o = see(now + timedelta(hours=13), .9)  # started: nothing changes
    assert o["close"] == .52 and o["last"]["fair"] == .52 and o["first"]["fair"] == .5
    for _ in range(2):
        nhl_edge.Edge(tmp_path).close([{"id": "5", "home_score": 3, "away_score": 1}], now + timedelta(hours=16))
    rows = [json.loads(x) for x in (tmp_path / "nhl_edge.jsonl").read_text().splitlines()]
    assert len(rows) == 1 and nhl_edge.report(rows, "first") == [(pytest.approx(1.1), pytest.approx(.52 * 2.1 - 1))]


def played(n=700, wild=1.0, seed=4):
    """Finished games between teams with steady strengths, and closing lines that know them."""
    rng = np.random.default_rng(seed)
    r = {str(i): x for i, x in enumerate(rng.normal(0, 8, 12))}
    out = []
    for i in range(n):
        h, a = rng.choice(12, 2, replace=False).astype(str)
        d = datetime(2026, 12, 2) + timedelta(days=i // 10)
        true = r[h] - r[a] + 2.5
        y = round(true + wild * rng.normal(0, 13))
        out.append({"id": str(i), "day": d.strftime("%Y-%m-%d"), "season": 2027, "week": i // 70, "neutral": 0, "dome": 0, "home_team": h, "away_team": a, "home_qb": None, "away_qb": None,
                    "home_score": 200 + y, "away_score": 200, "lines": {"margin": true + rng.normal(0, 1), "total": None}})
    return out


def blank(tmp_path, p):
    f = ratings.Filter("margin", p)
    daily.save(tmp_path / "nba_margin.npz", f, season=2027, week=-1, names={}, through="2026-12-01", games=0)


BAD = {**ratings.MARGIN, "s_line": 60.0, "s_score": 1.5, "q_week": 40.0, "mean": 225}  # believes every single score far too much


def race(tmp_path, base, rows):
    m, notes = {}, []
    for n in range(150, len(rows) + 1, 50):
        m, new = refit.step(m, "nba", "margin", base, rows[:n], tmp_path)
        notes += new
    return m, notes


def test_better_settings_take_over_and_only_on_games_they_never_saw(tmp_path):
    blank(tmp_path, BAD)
    rows = played()
    m, notes = race(tmp_path, BAD, rows)
    won = [x for x in m["past"] if x["won"]]
    assert won and m["version"] == won[-1]["version"] and "is now in use" in " ".join(notes)
    assert all(x["games"] >= refit.EVERY for x in won)
    before, after = (refit.walk("nba", "margin", p, rows, tmp_path) for p in (BAD, m["settings"]))
    assert refit.compare(rows, "margin", before, after)[0] > 0
    assert all(e["born"] >= m["since"] for e in m["entrants"])  # new competitors start from zero


def test_equal_settings_never_take_over(monkeypatch, tmp_path):
    blank(tmp_path, ratings.MARGIN)
    monkeypatch.setattr(refit, "changed", lambda p, rng: {**p, "s_line": p["s_line"] * 1.0001})
    m, _ = race(tmp_path, ratings.MARGIN, played(500))
    assert m["version"] == 0 and m["settings"] is None


def test_refit_never_reads_a_result_before_its_game(tmp_path):
    blank(tmp_path, ratings.MARGIN)
    rows = played(60)
    a = refit.walk("nba", "margin", ratings.MARGIN, rows, tmp_path)
    last = rows[-1]["day"]
    b = refit.walk("nba", "margin", ratings.MARGIN, [r if r["day"] < last else {**r, "home_score": 900, "lines": {"margin": 99.0, "total": None}} for r in rows], tmp_path)
    assert a == b


def test_new_settings_reach_the_board_but_not_a_running_test(tmp_path, monkeypatch):
    make = snapshot(tmp_path)
    d = make()
    d.names = {}
    d.add([{"id": "9", "day": "2026-12-02", "season": 2027, "stype": 2, "final": True, "neutral": 0, "home_id": "1", "away_id": "2",
            "home_name": "A", "away_name": "B", "home_score": 130, "away_score": 100, "home_sp": None, "away_sp": None}], lambda i: [BOOK])
    raw = {"id": "1", "day": "2026-12-04", "season": 2027, "neutral": 0, "home_id": "1", "away_id": "2", "home_score": None, "away_score": None}
    line = {"spread": 4.5, "total": 224.0, "open_spread": 3.5, "open_total": 224.0}
    real = daily.Daily
    monkeypatch.setattr(daily, "Daily", lambda lg, c, log: real(lg, c, tmp_path, log))
    config = {"nba": {k: {"params": d.f[k].p} for k in ("margin", "total")}}
    chosen = {f"nba-{k}": {"version": 3, "settings": {**d.f[k].p, "s_score": 1.0, "s_line": 99.0}} for k in ("margin", "total")}
    ours = d.price(raw)
    b = [{"league": "nba", "id": "1", "ours": {m: ours[m] for m in ("spread", "total")}, "markets": live.compare("nba", ours, line)}]
    b[0]["markets"]["total"]["flag"] = True
    refit.show(b, {("nba", "1"): (raw, line)}, {"nba": d}, config, live.compare, chosen)
    x = b[0]["markets"]
    assert x["spread"]["ours"] != ours["spread"] and x["spread"]["settings"] == 3 and x["spread"]["gap"] == round(x["spread"]["ours"] - 4.5, 1)
    assert x["total"]["ours"] == ours["total"] and "settings" not in x["total"]


def test_unpriced_keeps_schedule_separate():
    game = dict(league="ncaab", id="1", kickoff="2026-12-27T13:00:00-06:00", neutral=False,
                home_name="Home", away_name="Away", tbd=False, dk=None)
    corrected = dict(game, home_name="Corrected")
    earlier = dict(game, id="2", kickoff="2026-12-27T18:00:00Z")
    board = [dict(game, league="wcbb", book=None)]
    snapshot = json.dumps(board)
    gaps = live.unpriced([game, earlier, corrected, *board], board)
    assert [g["id"] for g in gaps] == ["2", "1"]
    assert gaps[1]["home_name"] == "Corrected"
    assert set(gaps[1]) == set(game) - {"dk"}
    assert json.dumps(board) == snapshot
    assert live.unpriced([], []) == live.unpriced(board, board) == []


def test_nhl_schedule_holds(monkeypatch):
    game = dict(league="nhl", id="1", day="2026-12-28", home_abbr="WPG", away_abbr="SJ",
                kickoff="2026-12-28T18:00:00-06:00", tbd=False)
    row = dict(id=2, homeTeam={"abbrev": "WPG"}, awayTeam={"abbrev": "SJS"},
               startTimeUTC="2026-12-29T00:00Z", gameState="FUT", gameScheduleState="OK")

    def check(*rows):
        monkeypatch.setattr(espn, "_json", lambda *a, **kw: {"gameWeek": [{"date": game["day"], "games": rows}]})
        return live.nhl_schedule_holds([game, {"league": "nba"}], game["day"])

    assert check(row) == {}
    assert check(row, row) and check(row, dict(row, id=3)) and check()
    for change in [dict(startTimeUTC=None), dict(startTimeUTC="2026-12-29T00:00"),
                   dict(startTimeUTC="2026-12-29T01:00Z"), dict(gameState="LIVE"),
                   dict(gameScheduleState="PPD"), dict(awayTeam={"abbrev": "SEA"})]:
        assert check(dict(row, **change)) == {"1": "Start time unconfirmed" if "awayTeam" not in change else "Schedule match uncertain"}
    monkeypatch.setattr(espn, "_json", lambda *a, **kw: pytest.fail("unexpected fetch"))
    assert live.nhl_schedule_holds([{"league": "nba"}], game["day"]) == {}

    def down(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(espn, "_json", down)
    assert live.nhl_schedule_holds([game], game["day"]) == {"1": "Schedule unavailable"}


def test_price_picks_leave_the_front_page_once_stopped():
    lock = lambda i: {"type": "lock", "id": f"nba-{i}-shop", "rule": "shop", "league": "nba", "game": str(i), "kickoff": "2026-12-25T00:00Z", "home": "A", "away": "B", "market": "total", "side": "over", "ours": .5, "vegas": 200, "gap": .02, "price": -110, "flag": True}
    grade = lambda i, v: {"type": "grade", "id": f"nba-{i}-shop", "home": 101, "away": 100, "close": .5, "result": "W", "units": .9, "clv": None, "value": v}
    rows = lambda n, v: [x for i in range(n) for x in (lock(i), grade(i, v + (i % 2)))]
    assert not live.record(rows(99, -5))["shop_stopped"] and live.record(rows(100, -5))["shop_stopped"] and not live.record(rows(100, 5))["shop_stopped"]
    assert "shop_stopped" in (live.ROOT / "site" / "app.js").read_text()


def test_only_new_code_interrupts_the_live_loop():
    assert "cancel-in-progress: ${{ github.event_name == 'push' }}" in (live.ROOT / ".github" / "workflows" / "live.yml").read_text()


def test_a_stopped_posting_test_still_feeds_its_learner_and_grades_its_fills(tmp_path):
    now, start = datetime(2026, 12, 31, 12, tzinfo=timezone.utc), datetime(2026, 12, 31, 20, tzinfo=timezone.utc)
    done = [{"key": str(i), "league": "nba", "game": str(i), "kickoff": str(1000 + i), "at": "a", "seen": "b", "value": -3 + i % 2} for i in range(150)]
    offers = lambda: [{"game": "9", "market": "total", "line": 220.5, "side": "over", "price": .47, "ticker": "T", "yes": True, "mid": .5}]
    for rows, kinds in ((done[:149], {True, False}), (done, {True})):
        p = post.Poster(tmp_path, None, now=now)
        p.done, p.off = rows, False
        p.off = p.report()["stopped"]
        p.filled = {"held": {"league": "nba", "game": "9", "market": "total", "line": 220.5, "side": "over", "last": .5}}
        p.see("nba", {"9": {"start": start}}, offers(), {("9", "total", 220.5): (.5, .5, 0, 0, True)}, now, lambda *a: .52)
        assert {bool(o.get("scout")) for o in p.open.values()} == kinds and p.filled["held"]["last"] == .52
    assert "poster.report()[\"stopped\"] else" not in (live.ROOT / "kilbook" / "live.py").read_text()


def test_every_new_college_line_is_written_down_with_the_rule_that_aims_at_the_close(monkeypatch, tmp_path):
    made, seen = {"ncaab": {"1": {"margin": [3] * 4, "total": [170.5] * 4}}}, {"ncaab-1-total": False}
    deep.look([deep_game()], made, seen, NOW, ledger.MARGIN, log := [])
    r, = log
    assert (r["id"], r["line"], r["x"], r["bet"]) == ("ncaab-1-total", 150.5, [170.5] * 4, True) and 1 < r["by"] < 20  # 20 over the line: it should move up, but not all the way
    deep.look([deep_game()], made, seen, NOW, ledger.MARGIN, again := [])
    assert again == []
    z = {"mu": [0], "sd": [1], "w": [1], "b": 0}
    assert not deep.aim(z, [150.9], (150.5, -110, -110), 17)["bet"] and deep.aim(z, [147.5], (150.5, -110, -110), 17) == {"by": -3.0, "bet": True}
    assert "data/deep_looks.jsonl" in (live.ROOT / "scripts" / "loop.sh").read_text()
