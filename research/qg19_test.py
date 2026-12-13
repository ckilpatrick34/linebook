import unittest
from qg19 import audit, collect, key, schedule, stamp

START = '2026-10-24T20:00:00Z'
K = key('Home','Away',START)


def batch(t):
    return [dict(game_id='a', home='Home', away='Away', commence_time=START,
                 snapshot_ts='2026-10-24T'+t+'Z', market='ml', line='',
                 sport='americanfootball_ncaaf', side=s, book=b, american_odds='-105')
            for s in ('home','away') for b in ('draftkings','pinnacle','fanduel')]


def check(rows):
    return dict(audit({K:'1'}, *collect(rows)))['1']


class ScanTest(unittest.TestCase):
    def test_limits(self):
        rows = batch('19:44:00')
        result = check(rows)
        self.assertEqual(result['reason'], 'scan proxy')
        self.assertEqual(result['common_at_recheck'], 0)
        self.assertEqual(check(rows+batch('19:45:30'))['common_at_recheck'], 3)
        self.assertEqual(check(batch('19:43:59.999'))['reason'], 'no scan in minute')
        self.assertEqual(check(batch('19:45:00.001'))['reason'], 'name or game missing')
        self.assertEqual(check(rows+[dict(rows[0], commence_time='2026-10-24T20:10:00Z',
                                        snapshot_ts='2026-10-24T20:01:00Z')]), result)
        self.assertEqual(stamp('2026-10-24T16:00:00-04:00'), K[2])
        with self.assertRaises(ValueError):
            stamp('2026-10-24T20:00:00')

    def test_identity(self):
        rows = batch('19:45:00')
        for changed in [dict(game_id='b'),dict(home='Other'),
                        dict(commence_time='2026-10-24T20:10:00Z')]:
            self.assertIn('ambiguous', check(rows+[dict(rows[0], **changed)])['reason'])
        self.assertEqual(check([])['reason'], 'name or game missing')
        self.assertEqual(check([dict(r,commence_time='2026-10-24T20:05:00Z') for r in rows])['reason'], 'start mismatch')
        with self.assertRaises(ValueError):
            schedule([])

    def test_no_stitching(self):
        rows = batch('19:44:59')
        self.assertEqual(check(rows*2)['latest'], 3)
        self.assertEqual(check(rows+[dict(rows[0],american_odds='120')])['latest'], 2)
        self.assertEqual(check(rows[1:]+[dict(rows[0],american_odds='')])['latest'], 2)
        self.assertEqual(check(rows[:3]+batch('19:45:00')[3:])['latest'], 0)

if __name__ == '__main__':
    unittest.main()
