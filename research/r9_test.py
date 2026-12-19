import unittest
from r9 import spreads


class SpreadTest(unittest.TestCase):
    def setUp(self):
        self.games = {'g': {'t': 3600000}}
        self.rows = [dict(match_id='g', bookmaker=b, phase='prematch', line_slot='1',
                          quote_time_utc='1970-01-01T01:44:00+01:00', sequence='0',
                          line=str(n), home_odds='1.9', away_odds='1.95')
                     for n,b in enumerate('ABC')]

    def test_cutoff(self):
        self.assertEqual(spreads(self.rows,self.games,60),{'g':1})
        self.assertEqual(spreads(self.rows,self.games,61),{})
        self.assertEqual(spreads([],self.games,60),{})

    def test_invalid(self):
        self.assertEqual(spreads(self.rows[:2]+[self.rows[0]|dict(bookmaker=' a ')],self.games,60),{})
        for change in [dict(phase='inplay'),dict(line_slot='2'),
                       dict(line='nan'),dict(home_odds=''),dict(away_odds='1')]:
            self.assertEqual(spreads(self.rows[:2]+[self.rows[2]|change],self.games,60),{})

    def test_correction(self):
        revised = self.rows[0]|dict(sequence='1',line='5')
        self.assertEqual(spreads([revised]+self.rows,self.games,60),{'g':2})
        with self.assertRaises(ValueError):
            spreads(self.rows+[self.rows[0]|dict(line='5')],self.games,60)
        with self.assertRaises(KeyError):
            spreads([revised|dict(match_id='unknown')],self.games,60)
