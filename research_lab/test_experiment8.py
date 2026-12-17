import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from risk_variants import G02,G03,G04,G05,G06,G07,G08,Trade,step_level,reduce_size


class TestRisk(unittest.TestCase):
    now=datetime(2026,10,1,tzinfo=timezone.utc)

    def test_recovery(self):
        level=0
        for dd,expected in [(.05,1),(.04,1),(.10,2),(.15,3),(.13,3),(.12,2),(.07,1),(.03,0),(.21,3),(.01,0)]:
            level=step_level(level,dd)
            self.assertEqual(level,expected)

    def test_settled_only(self):
        obj=object.__new__(G08)
        obj.config={'dry_run_wallet':1000}
        def trade(i,hours,net):
            return SimpleNamespace(id=i,close_date_utc=self.now-timedelta(hours=hours),close_profit_abs=net)
        trades=[trade(1,6,200),trade(2,6,-200),trade(3,4,-30),trade(4,3,-50),trade(5,1,-20),trade(6,0,500)]
        with patch.object(Trade,'get_trades_proxy',return_value=trades):
            loss,dd,level=obj.closed_state(self.now)
            self.assertTrue(loss)
            self.assertAlmostEqual(dd,.1)
            self.assertEqual(level,2)
            self.assertEqual(obj.factor('BTC',self.now,'long',True),0)
            self.assertEqual(obj.factor('BTC',self.now,'long',False),.5)
            self.assertFalse(obj.closed_state(self.now+timedelta(minutes=15))[0])

    def test_cooldown_expiry(self):
        obj=object.__new__(G02)
        obj.config={'dry_run_wallet':1000}
        trades=[SimpleNamespace(id=i,close_date_utc=self.now-timedelta(hours=24+i),close_profit_abs=-1) for i in range(3)]
        with patch.object(Trade,'get_trades_proxy',return_value=trades):
            self.assertFalse(obj.closed_state(self.now)[0])

    def test_initial_vs_add(self):
        for cls,initial,addition in [(G02,0,1),(G03,.5,.5),(G04,.7,.7),(G05,1,0),(G08,.25,0)]:
            obj=object.__new__(cls)
            obj.closed_state=lambda now:(True,.18,3)
            self.assertEqual(obj.factor('SOL',self.now,'short',False),initial)
            self.assertEqual(obj.factor('SOL',self.now,'short',True),addition)

    def test_direction(self):
        obj=object.__new__(G07)
        with patch.object(Trade,'get_trades_proxy',return_value=[SimpleNamespace(is_short=True)]*2):
            self.assertEqual(obj.factor('BTC',self.now,'short',False),0)
            self.assertEqual(obj.factor('BTC',self.now,'short',True),1)
            self.assertEqual(obj.factor('BTC',self.now,'long',False),1)

    def test_minimum(self):
        self.assertEqual(reduce_size(20,.5,11),0)
        self.assertEqual(reduce_size(20,.5,10),10)
        self.assertEqual(reduce_size(-20,.25,None),-20)
        self.assertIsNone(reduce_size(None,.5,None))

    def test_volatility(self):
        import pandas as pd
        obj=object.__new__(G06)
        for ratio,expected in [(1.5,1),(1.51,.5)]:
            frame=pd.DataFrame([dict(atr_pct_4h=ratio,atr_pct_med_4h=1)])
            obj.dp=SimpleNamespace(get_analyzed_dataframe=lambda *args:(frame,None))
            self.assertEqual(obj.factor('ETH',self.now,'long',True),expected)
