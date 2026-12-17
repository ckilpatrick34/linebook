import unittest
import numpy as np
from r6 import bands, forecast


class Calibration(unittest.TestCase):
    def test_sides_and_boundary(self):
        _, price, sign = bands(np.array([.3,.7,.5,.31]), [3,1.3,3,2.99], [1.3,4,3,1.4])
        np.testing.assert_array_equal(sign, [1,-1,0,0])
        np.testing.assert_array_equal(price,[3,4,3,2.99])
        with self.assertRaises(ValueError):
            bands(np.array([.2]),[np.nan],[1.1])

    def test_purge_and_future_labels(self):
        t = np.arange(205)*86400000
        month = np.array([0]*201+[1]*4)
        m = np.linspace(.2,.8,len(t))
        y = np.arange(len(t))%2
        sign = np.sign(.5-m)
        a = forecast(t,month,m,y,sign)
        y[200:] = 1-y[200:]
        b = forecast(t,month,m,y,sign)
        self.assertTrue(np.isnan(a[:201]).all() and np.isfinite(a[201:]).all())
        np.testing.assert_array_equal(a,b)
