import unittest
from qg40 import match, frozen, project


class Schedule(unittest.TestCase):
    def setUp(self):
        self.games = [['e','c','2026-09-01T00:00:00-05:00',['1','North State'],['2','South']]]
        self.ids = [['k','north-state','south',1788238800000,1]]
        self.summary = {'k':dict(valid=True,day='2026-09-01',paired=3,five=1,sync=False)}

    def status(self):
        return match(self.games,self.ids,self.summary)['k']['status']

    def test_direction_and_time(self):
        self.assertEqual(self.status(),'matched')
        self.ids[0][3]+=1
        self.assertEqual(self.status(),'kickoff mismatch')
        self.ids[0][3]-=1
        self.games[0][3:]=self.games[0][3:][::-1]
        self.assertEqual(self.status(),'reversed')
        self.games[0][2]='2026-09-01T05:00'
        with self.assertRaises(ValueError):
            self.status()

    def test_duplicate_and_missing(self):
        self.games.append(self.games[0])
        with self.assertRaises(ValueError):
            self.status()
        self.games.pop()
        self.ids.append(['b',*self.ids[0][1:]])
        self.summary['b']=self.summary['k']
        self.assertEqual(self.status(),'duplicate source')
        self.games[0][4].append('North State')
        self.assertEqual(self.status(),'ambiguous name')
        self.ids[0][1]=None
        self.assertEqual(self.status(),'unknown name')
        self.ids[0][-1]=2
        self.assertEqual(self.status(),'unstable')
        with self.assertRaises(ValueError):
            frozen(b'changed','wrong')

    def test_projection(self):
        game = dict(id='c',date=self.games[0][2],competitors=[
            dict(homeAway=side,id=i,team=dict(location=name),score='sealed')
            for side,i,name in [('home','1','North State'),('away','2','South')]])
        data = dict(week=dict(number=1),season=dict(year=2026,type=2),
                    events=[dict(id='e',competitions=[game])])
        self.assertNotIn('sealed',str(project(data,1)))
        with self.assertRaises(ValueError):
            project(data,2)
