import unittest
from qg29 import audit, pairs


def batch(t, end=None):
    return [(book,side,t,end or t,1.9,False)
            for book in ('pinnacle','caesars','draftkings') for side in 'AB']


class CFBClock(unittest.TestCase):
    def test_boundaries(self):
        a=batch(40000)
        self.assertTrue(audit(a+batch(130000),100000)['renewed'])
        self.assertFalse(audit(a+batch(130001),100000)['renewed'])
        self.assertFalse(audit(batch(39999),100000)['sync'])
        self.assertFalse(audit(a+batch(70001)[:1],100000)['sync'])
        self.assertTrue(audit(a+batch(70000)[:1],100000)['sync'])

    def test_no_interpolation(self):
        self.assertEqual(pairs(batch(1,110000),100000),pairs(batch(1),100000))
        self.assertFalse(audit(batch(1,110000),100000)['sync'])
        self.assertTrue(audit(batch(1,100000),100000)['sync'])

    def test_removed_missing_duplicate(self):
        a=batch(99000)
        for value,flag in [(1.9,True),(None,False),(1.9,None),(float("nan"),False)]:
            bad=('caesars','A',100000,100000,value,flag)
            self.assertFalse(audit(a+[bad],100000)['sync'])
        self.assertFalse(audit(a+[('caesars','A',99000,99000,2.1,False)],100000)['sync'])
        self.assertFalse(audit(a[:-1]*2,100000)['sync'])
        self.assertTrue(audit(list(reversed(a+a)),100000)['sync'])
