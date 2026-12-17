import unittest
from sensitivity import monthly
from threshold_variants import Target090, Target110, Target120


class TestSensitivity(unittest.TestCase):
    def test_month_boundary_and_drawdown(self):
        trades = [dict(close_timestamp=i, close_date=date, profit_abs=pnl) for i,date,pnl in
                  [(3,'2026-11-01',-9), (2,'2026-10-31',-20), (1,'2026-10-01',10)]]
        a,b = list(monthly(trades, 100))
        self.assertEqual(a['end'], b['start'])
        self.assertEqual(a['win_pct'], 50)
        self.assertAlmostEqual(a['closed_dd_pct'], 20/110*100)
        self.assertAlmostEqual(b['closed_dd_pct'], 10)
        self.assertEqual(b['end'], 81)

    def test_profit_floors(self):
        self.assertEqual([c.threshold for c in (Target090,Target110,Target120)], [.009,.011,.012])
