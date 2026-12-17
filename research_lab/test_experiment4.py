import unittest
import pandas as pd
import numpy as np
from timeframe_variants import last_five, exhaustion_flags


class TestFour(unittest.TestCase):
    def test_last_close_and_mismatch(self):
        dates = pd.date_range('2026-11-15', periods=7, freq='5min', tz='UTC')
        frame = pd.DataFrame(dict(date=dates[::3], close=[3,5,7]))
        bars = pd.DataFrame(dict(date=dates, close=[1,2,3,100,5,6,7], open=2, volume=1))
        delta = last_five(frame,bars)
        self.assertEqual(delta.iloc[0],1)
        self.assertTrue(delta.iloc[1:].isna().all())

    def test_exhaustion_ignores_next_4h_open(self):
        dates = pd.date_range('2026-01-01',periods=240,freq='4h',tz='UTC')
        bars = pd.DataFrame(dict(date=dates,close=100+np.sin(np.arange(len(dates))/5)))
        frame = pd.DataFrame(dict(date=dates[150:201]-pd.Timedelta(minutes=15)))
        before = exhaustion_flags(frame,bars)
        self.assertTrue(before['long'].any() and not before['long'].all())
        bars.loc[200:,'close'] = 500
        pd.testing.assert_frame_equal(before,exhaustion_flags(frame,bars))
