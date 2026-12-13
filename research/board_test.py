import copy
import json
import unittest
from datetime import datetime, timezone
from hashlib import sha256
from board import check, clock


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


class TestBoard(unittest.TestCase):
    def setUp(self):
        self.game = dict(id="1", k="NBA", t=1900000, H="A", A="B")
        self.boards = []
        for t in (995, 1030):
            books = [dict(key=k, kind="sportsbook", last_update=stamp(t-5), markets=dict(
                h2h=[dict(name="A",price=-110),dict(name="B",price=105)]))
                for k in ("draftkings","bet365","fanduel")]
            fixture = dict(id="src",sport_key="nba",home_team="A",away_team="B",
                           commence_time=stamp(1900), in_play=False,bookmakers=books)
            self.boards.append(dict(generated_at=stamp(t),sport_key="nba", fixtures=[fixture]))
        self.event = self.boards[0]["fixtures"][0]
        self.books = self.event["bookmakers"]

    def run_check(self, **override):
        pair = []
        for i, b in enumerate(self.boards):
            raw = json.dumps(b).encode()
            meta = dict(request=[990,1030][i], receipt=[998,1035][i], status=200,
                        sha256=sha256(raw).hexdigest())
            if not i:
                meta.update(override)
            pair.append((meta,raw))
        result = check(self.game, "src", pair)
        self.assertFalse(result["verified"])
        return result["timing"]

    def test_clock(self):
        self.assertTrue(self.run_check())
        self.assertEqual(clock("1970-01-01T01:00+01:00"),0)
        self.assertFalse(self.run_check(receipt=1000.001))
        self.assertFalse(self.run_check(status=503))
        self.assertFalse(self.run_check(sha256="changed"))

    def test_duplicate(self):
        self.books.append(copy.deepcopy(self.books[0]))
        self.assertFalse(self.run_check())
        self.books.pop()
        self.boards[0]["fixtures"].append(self.event)
        self.assertFalse(self.run_check())

    def test_changed(self):
        for field,val in [("id","other"),("home_team","B"),("in_play",True),
                          ("commence_time",stamp(1910))]:
            old = self.event[field]
            self.event[field] = val
            self.assertFalse(self.run_check())
            self.event[field] = old

    def test_stale(self):
        for t in (None,"1970-01-01",stamp(939),stamp(959),stamp(996)):
            self.books[0]["last_update"] = t
            self.assertFalse(self.run_check())
        self.books[0]["last_update"] = stamp(960)
        self.assertTrue(self.run_check())

    def test_refresh(self):
        self.boards[1]["fixtures"][0]["bookmakers"][0]["last_update"] = stamp(990)
        self.assertFalse(self.run_check())

    def test_missing(self):
        self.books[0]["markets"]["h2h"].pop()
        self.assertFalse(self.run_check())
        self.books[0]["markets"] = None
        self.assertFalse(self.run_check())

class RefreshTest(unittest.TestCase):
    def test_predecision_cache(self):
        case = TestBoard()
        case.setUp()
        board = case.boards[1]
        for b in board["fixtures"][0]["bookmakers"]:
            b["last_update"] = stamp(999)
        board["generated_at"] = stamp(999)
        self.assertFalse(case.run_check())

    def test_refresh_boundaries(self):
        case = TestBoard()
        case.setUp()
        board = case.boards[1]
        board["generated_at"] = stamp(1029.999)
        self.assertFalse(case.run_check())
        board["generated_at"] = stamp(1030)
        book = board["fixtures"][0]["bookmakers"][0]
        book["last_update"] = stamp(1000)
        self.assertFalse(case.run_check())
        book["last_update"] = stamp(1000.001)
        self.assertTrue(case.run_check())
