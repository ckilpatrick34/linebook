import numpy as np
from r12 import DAY, surprise

t = np.array([0,DAY,2*DAY,3*DAY])
months = np.array(['a','a','b','b'])
teams = [('h','a'),('x','h'),('a','h'),('h','z')]
m = np.full(4,.5)
w = np.array([1,0,1,0])
x = surprise(t,months,teams,m,w)
# Day one is inside the embargo. Day two cannot influence its own fold.
weight = np.exp2(-2/30)
expected = weight*.5/(10+weight)*10
np.testing.assert_allclose(x,[0,0,-2*expected,expected])
np.testing.assert_allclose(x,surprise(t,months,teams,m,[1,1,0,1]))
np.testing.assert_allclose(-x,surprise(t,months,teams,m,1-w))
for bad in [0,1,np.nan,np.inf]:
    with np.testing.assert_raises(ValueError):
        surprise(t,months,teams,np.full(4,bad),w)
with np.testing.assert_raises(ValueError):
    surprise(t,months,[('a','a')]*4,m,w)
