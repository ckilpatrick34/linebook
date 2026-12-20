import unittest
import numpy as np
from r10 import pressure, forecast

class PressureTest(unittest.TestCase):
    def test_direction(self):
        p=np.array([.6,.4,.5,.8,.2])
        home=np.array([1.6,2.4,2,1.1,5])
        away=np.array([2.4,1.6,2,5,1.1])
        x=pressure(p,home,away)
        np.testing.assert_allclose(x,[5/6,-5/6,0,2,-2])
        np.testing.assert_allclose(pressure(1-p,away,home),-x)

    def test_invalid(self):
        for bad in (0,1,np.nan,np.inf):
            with self.assertRaises(ValueError):
                pressure(np.array([.7]),[bad],[3.])

    def test_purge(self):
        t=np.arange(250)*86400000
        month=np.where(t<t[220],'train','test')
        y=np.arange(250)%2
        p=np.linspace(.2,.8,len(t))
        x=pressure(p,1/(p*1.03),1/((1-p)*1.03))
        f=forecast(t,month,p,y,x)
        self.assertTrue(np.isnan(f[:220]).all())
        self.assertTrue(np.isfinite(f[220:]).all())
        y[219:]=1-y[219:]
        np.testing.assert_allclose(f[220:],forecast(t,month,p,y,x)[220:])
