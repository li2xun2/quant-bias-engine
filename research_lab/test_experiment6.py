import unittest
from experiment6 import conflict, regime, streak


class TestAudit(unittest.TestCase):
    def test_regime_boundaries_ignore_entry_bar(self):
        ts = 8*86400_000
        prior = ts-900_000
        for price,expected in [(105,'up'),(100,'range'),(95,'down')]:
            prices = {prior:(price,),prior-7*86400_000:(100,),ts:(200,)}
            self.assertEqual(regime(prices,ts),expected)

    def test_conflict_half_open(self):
        t = dict(open_timestamp=10,pair='BTC',is_short=True)
        a = dict(open_timestamp=5,close_timestamp=10,pair='BTC',is_short=False)
        self.assertFalse(conflict(t,[a])['blocked'])
        a.update(open_timestamp=10,close_timestamp=20)
        self.assertTrue(conflict(t,[a])['opposite'])
        self.assertTrue(conflict(t,[dict(a,pair=p) for p in ['A','B','C']])['full'])

    def test_streak_by_close(self):
        rows=[dict(close_timestamp=t,profit_abs=v) for t,v in [(2,-1),(1,1),(3,-1),(4,0),(5,-1)]]
        self.assertEqual(streak(rows),2)
        self.assertEqual(streak([]),0)
