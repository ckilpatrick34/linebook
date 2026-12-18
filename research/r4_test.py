import io, unittest, zipfile
from r4 import inputs

class ReplayTest(unittest.TestCase):
    def test_cutoffs(self):
        games='match_id,tipoff_utc,home_team_id,away_team_id,home_score,away_score\n'
        game='1,2021-01-02T00:00:00Z,A,B,99,90\n'
        lines='match_id,bookmaker,sequence,quote_time_utc,phase,home_odds,away_odds\n'
        for b in 'abc':
            lines+=f'1,{b},1,2021-01-01T22:59:00Z,prematch,2,2\n'
            lines+=f'1,{b},2,2021-01-01T23:44:00Z,prematch,3,2\n'
            lines+=f'1,{b},3,2021-01-01T23:45:00Z,prematch,1.5,2\n'
        def replay(g,q,prices=False,probs=False):
            with zipfile.ZipFile(io.BytesIO(),'w') as z:
                z.writestr('matches.csv',games+g)
                z.writestr('odds_moneyline.csv',q)
                return inputs(z, with_prices=prices,with_book_probs=probs)[1]
        self.assertEqual(replay(game,lines)[0][2:4],(.5,.4))
        self.assertEqual(replay(game,lines,True)[0][-2:],(3,2))
        self.assertEqual(replay(game,lines,probs=True)[0][-1],(.4,.4,.4))
        conflict="1,A,2,2021-01-01T18:44:00-05:00,prematch,6,4\n"
        with self.assertRaises(ValueError):replay(game,lines+conflict,True)
        self.assertFalse(replay(game,lines.replace(',c,',',A,')))
        self.assertFalse(replay(game,lines.replace('prematch','inplay')))
        self.assertFalse(replay(game,lines.replace(',2,2',',,2')))
        with self.assertRaises(AssertionError):replay(game*2,lines)
if __name__=='__main__':unittest.main()
