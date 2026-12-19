import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from r8 import residual, forecast, slate


class R8Test(unittest.TestCase):
    def test_feature(self):
        market = np.full(4,.5)
        np.testing.assert_allclose(residual(np.array([.01,.99,.5,np.nan]),market),[-1,1,0,0])
        with self.assertRaises(ValueError):
            residual(market,np.array([0,.5,.5,.5]))

    def test_purge(self):
        t = np.arange(250)*86400000
        month = np.where(t<t[220],'train','test')
        y = np.arange(250)%2
        market = np.linspace(.3,.7,len(t))
        def predict(labels):
            return forecast(t,month,market,labels,residual(1-market,market))[220:]
        p = predict(y)
        self.assertTrue(np.isfinite(p).all())
        y[219:] = 1-y[219:]
        np.testing.assert_array_equal(p,predict(y))

    def test_code_guard(self):
        src = Path('api/slate.mjs').read_text()
        with patch.object(Path,'read_text',return_value=src+'\n// unrelated change'):
            self.assertEqual(slate({}),{})
        for line in ['function train(', 'const cutoff=']:
            with patch.object(Path,'read_text',return_value=src.replace(line,line+' ',1)):
                with self.assertRaises(ValueError):
                    slate({})


if __name__=='__main__':
    unittest.main()
