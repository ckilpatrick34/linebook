import unittest
from r7 import disagreement


class BookDispersion(unittest.TestCase):
    def test_direction_scale_and_cap(self):
        self.assertAlmostEqual(disagreement([.29,.30,.31]),1)
        self.assertAlmostEqual(disagreement([.71,.69,.70]),-1)
        self.assertEqual(disagreement([.1,.3,.49]),3)
        self.assertEqual(disagreement([.2,.5,.8]),0)
        self.assertEqual(disagreement([.2,.2,.4]),0)

    def test_missing(self):
        for values in ([.1,.2],[.1,None,.2],[.1,.2,1],[.1,0,.2]):
            with self.assertRaises(ValueError):
                disagreement(values)
