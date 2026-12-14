import unittest
from qg31 import freeze, assess


class TestLock(unittest.TestCase):
    def setUp(self):
        self.base = [(s,-1,'a',1.9,False,False) for s in ('over','under')]

    def test_lock(self):
        items = [('a','a',-5,-1,False),('b','b',-2,-1,False),
                 ('c','c',-2,-2,False)]
        self.assertEqual(freeze(items[::-1]),('b','b'))
        self.assertEqual(freeze(items+[('a','a',1,10,True)]),('b','b'))
        self.assertIsNone(freeze(items[:2]+[('d','b',-1,-1,False)]))
        self.assertIsNone(freeze(items[:2]+[('c','c',-30000002,-2,False)]))

    def test_refresh(self):
        over=('over',1,'a',2.1,False,False)
        under=('under',30000000,'a',1.8,False,False)
        pair=self.base+[over,under]
        self.assertEqual(assess('a',pair),('paired',[(1.9,2.1,1.9),(1.9,1.8,1.8)]))
        self.assertEqual(assess('a',self.base+[over])[0],'partial')
        self.assertEqual(assess('a',self.base+[('under',30000001,*under[2:])])[0],'silent')
        for change,expected in [
            (('over',2,'a',1.01,False,True),'flagged'),
            (('over',2,'other',2,False,False),'invalid'),
            (('over',2,'a',2,None,False),'invalid'),
            (('over',1,'a',2,False,False),'conflict')]:
            self.assertEqual(assess('a',pair+[change])[0],expected)
