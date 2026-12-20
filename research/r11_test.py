import unittest
import io
import zipfile
from r11 import tilt, inputs


class RecencyTest(unittest.TestCase):
    def test_weights(self):
        tip = 2000000
        self.assertEqual(tilt([],tip,60),0)
        self.assertAlmostEqual(tilt([(1000,.4),(1000,.5),(1000,.6)],tip,60),0)
        rows = [(1000,.53),(700,.50),(700,.50)]
        self.assertAlmostEqual(tilt(rows,tip,60),.5)
        self.assertAlmostEqual(tilt(rows[::-1],tip,60),.5)
        self.assertEqual(tilt([(1000,.9),*rows[1:]],tip,60),2)
        with self.assertRaises(ValueError):
            tilt(rows,tip,300)
        with self.assertRaises(ValueError):
            tilt([(1000,float('nan')),*rows[1:]],tip,60)

    def test_cutoff(self):
        with zipfile.ZipFile(io.BytesIO(),'w') as z:
            z.writestr('matches.csv','match_id,tipoff_utc,home_team_id,away_team_id,home_score,away_score\n1,2025-01-01T12:00:00Z,H,A,2,1\n')
            odds='match_id,phase,bookmaker,quote_time_utc,home_odds,away_odds,sequence\n'
            for book in ['A','B','C',' c ']:
                odds+=f'1,prematch,{book},2025-01-01T10:50:00Z,2,2,1\n'
            odds+='1,prematch,A,2025-01-01T05:44:00-06:00,3,2,2\n'
            odds+='1,prematch,A,2025-01-01T11:44:01Z,4,2,3\n'
            z.writestr('odds_moneyline.csv',odds)
            for lag,expected in [(60,.4),(300,.5)]:
                updates=inputs(z,with_updates=True,lag=lag)[1][0][-1]
                self.assertEqual(len(updates),3)
                self.assertEqual(updates[0][1],expected)
            with self.assertRaises(ValueError):
                inputs(z,lag=0)
