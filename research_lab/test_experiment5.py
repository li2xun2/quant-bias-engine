import unittest
from unittest.mock import Mock, patch

import pandas as pd
import regime_variants as rv


class TestRegimes(unittest.TestCase):
    def test_efficiency(self):
        for values, expected in [([1, 2, 3], 1), ([1, 2, 1], 0), ([1, 1, 1], 0)]:
            ratio = rv.efficiency(pd.Series(values), 2)
            self.assertTrue(ratio.iloc[:2].isna().all())
            self.assertEqual(ratio.iloc[2], expected)

    def test_atr_boundary(self):
        df = pd.DataFrame(dict(atr_pct_4h=[1.5, 1.51, None], atr_pct_med_4h=1))
        for mask in rv.regime_masks(df, 3):
            self.assertEqual(mask.tolist(), [True, False, False])

    def test_prior_bodies_only(self):
        df = pd.DataFrame(dict(open=2, close=[1, 1, 3, 3, 2], atr=1))
        buy, sell = rv.regime_masks(df, 8)
        self.assertEqual(buy.tolist(), [True, True, False, True, True])
        self.assertEqual(sell.tolist(), [True, True, True, True, False])

    def test_direction(self):
        df = pd.DataFrame(dict(adx_1h=[24, 25, 25], chop=45, log_ema20_slope_4h=[0, 1, -1]))
        buy, sell = rv.regime_masks(df, 9)
        self.assertEqual(buy.tolist(), [True, True, False])
        self.assertEqual(sell.tolist(), [True, False, True])

    def test_size(self):
        model = object.__new__(rv.E10P110)
        model.dp = Mock()
        with patch.object(rv.Target100, 'custom_stake_amount', return_value=100):
            for adx, volume, minimum, expected in [(24, 2, None, 100), (25, 2, 0, 50), (20, 3, 60, 60)]:
                model.dp.get_analyzed_dataframe.return_value = (pd.DataFrame([dict(adx_1h=adx, vol_ratio=volume)]), None)
                self.assertEqual(model.custom_stake_amount('BTC', None, 1, 100, minimum, 200, 1, None, 'long'), expected)

    def test_thresholds(self):
        for i in range(1, 11):
            for floor in (100, 110):
                cls = getattr(rv, f'E{i:02}P{floor}')
                self.assertEqual(cls.threshold, floor/10000)
                self.assertEqual(cls.rule, i if i < 10 else 1)
