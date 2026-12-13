import unittest
from r5 import rest, epoch

def game(t, away, home):
    return dict(t=epoch(t)*1000, a=away, h=home)

class RestTest(unittest.TestCase):
    def test_calendar_and_future(self):
        # UTC dates differ by two, Eastern dates by one across spring DST.
        games = {'1':game('2021-03-12T20:00:00Z','C','D'),
                 '2':game('2021-03-13T22:00:00Z','A','B'),
                 '3':game('2021-03-15T00:30:00Z','B','D')}
        self.assertEqual(rest(games), {'1':None,'2':None,'3':1})
        games['4'] = game('2021-03-15T22:00:00Z','A','D')
        self.assertEqual(rest(dict(reversed(list(games.items())))),
                         {'1':None,'2':None,'3':1,'4':-1})

    def test_reject(self):
        a = game('2021-02-02T00:00:00Z','A','B')
        b = game('2021-02-01T22:00:00Z','C','B')
        with self.assertRaises(ValueError):
            rest({'1':a,'2':b})
        with self.assertRaises(ValueError):
            rest({'1':dict(a,h='')})
        with self.assertRaises(ValueError):
            game('2021-02-01T23:00:00','A','B')

if __name__ == '__main__':
    unittest.main()
