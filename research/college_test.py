from datetime import date, datetime, timezone
import unittest
from college import football_days, apply_prior


class FootballTest(unittest.TestCase):
    def test_date(self):
        t=datetime(2026,1,1,1,tzinfo=timezone.utc).timestamp()*1000
        game=dict(id='g',t=t,h='a',a='b',neutral=False,y=14,x=7)
        self.assertEqual(list(football_days(2025,[game])),[date(2025,12,31)])
        self.assertFalse(football_days(2025,[dict(game,x=14)]))
        with self.assertRaises(ValueError):
            football_days(2025,[game,game])
        with self.assertRaises(ValueError):
            football_days(2024,[game])

    def test_purge(self):
        ratings={'a':0,'b':0}
        last={}
        queue=[(date(2025,11,d),'a','b',d) for d in range(1,5)]
        waiting=apply_prior(queue,date(2025,11,3),ratings,last)
        self.assertEqual(ratings,{'a':1,'b':-1})
        self.assertEqual(last['a'],date(2025,11,1))
        self.assertEqual(len(waiting),3)
        apply_prior(waiting,date(2025,11,4),ratings,last)
        self.assertEqual(ratings['a'],3)
