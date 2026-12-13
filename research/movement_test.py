import unittest
from movement import coverage, epoch

class MovementTest(unittest.TestCase):
    def test_boundaries(self):
        game = dict(match_id='A',tipoff_utc='2025-12-01T00:00:00Z')
        row = dict(match_id='A',bookmaker='Book',phase='prematch',
                   quote_time_utc='2025-11-30T17:44:00-06:00',home_odds='2',away_odds='1.9')
        changes = [row,dict(row,bookmaker=' BOOK '),
                   dict(row,bookmaker='late',quote_time_utc='2025-11-30T23:45:00Z'),
                   dict(row,bookmaker='missing',away_odds=''),
                   dict(row,bookmaker='stale',quote_time_utc='2025-11-30T23:43:00Z'),
                   dict(row,bookmaker='inplay',phase='inplay')]
        result = coverage([game,dict(game,match_id='empty')],changes)
        self.assertEqual(result['A'][15],{'book'})
        self.assertEqual(result['A']['before15'],{'book','stale'})
        self.assertFalse(result['empty'][15])
        with self.assertRaises(ValueError):
            coverage([game,game],[])
        with self.assertRaises(ValueError):
            coverage([],changes)
        with self.assertRaises(ValueError):
            epoch('2025-11-30T23:44:00')

if __name__=='__main__':
    unittest.main()
