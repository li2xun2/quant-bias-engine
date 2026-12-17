import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
import pandas as pd
from allocation_variants import F07, F08, HumanBiasExecutionStrategy, Trade, btc_change, cooling, extra
from experiment7 import attribution


class TestAllocation(unittest.TestCase):
    def test_cooldown(self):
        now = datetime(2026,1,5,tzinfo=timezone.utc)
        def closed(hours,net=-1):
            return SimpleNamespace(close_date_utc=now-timedelta(hours=hours),close_profit_abs=net)
        self.assertFalse(cooling([closed(30),closed(26),closed(24)],now))
        self.assertTrue(cooling([closed(30),closed(26),closed(23),closed(0,1)],now))
        self.assertFalse(cooling([closed(30),closed(26),closed(23,1)],now))

    def test_btc_exact_timestamp(self):
        dates = pd.date_range('2026-01-01',periods=51,freq='15min',tz='UTC')
        btc = pd.DataFrame(dict(date=dates,close=100.))
        btc.loc[48,'close']=104
        btc.loc[50,'close']=200
        values = btc_change(btc.iloc[48:50],btc.drop(index=1))
        self.assertAlmostEqual(values.iloc[0],.04)
        self.assertTrue(pd.isna(values.iloc[1]))

    def test_reserve_for_extra_only(self):
        with patch.object(Trade,'get_trades_proxy',return_value=[1,2]), \
             patch.object(HumanBiasExecutionStrategy,'confirm_trade_entry',return_value=True):
            for cls,expected in [(F07,False),(F08,True)]:
                obj=object.__new__(cls)
                obj.config={'max_open_trades':3}
                args=['BTC','limit',1,100,'GTC',None]
                self.assertEqual(obj.confirm_trade_entry(*args,'scalp_mr_long_lab7','long'),expected)
                self.assertTrue(obj.confirm_trade_entry(*args,'scalp_mr_long','long'))

    def test_main_wins_same_bar(self):
        obj=object.__new__(F07)
        frame=pd.DataFrame(dict(enter_long=[1,0],enter_short=[0,0],enter_tag=['main','']))
        def add(df,buy,sell):
            df.loc[buy,'enter_long']=1
            df.loc[buy,'enter_tag']='scalp_mr_long'
        with patch.object(HumanBiasExecutionStrategy,'populate_entry_trend',return_value=frame), \
             patch.object(obj,'_mechanical_directions',return_value=(True,False)), \
             patch.object(obj,'_scalp_entries',side_effect=add):
            result=obj.populate_entry_trend(frame,{})
        self.assertEqual(result.enter_tag.tolist(),['main','scalp_mr_long_lab7'])
        self.assertFalse(extra('scalp_mr_long'))

    def test_bridge(self):
        def t(ts,p,tag='main'):
            return dict(pair='BTC',open_timestamp=ts,is_short=False,enter_tag=tag,profit_abs=p)
        data=attribution([t(1,20),t(2,-3)],[t(1,17),t(3,4),t(4,-5,'scalp_mr_long_lab7')])
        self.assertEqual(data['missing_effect'],3)
        self.assertEqual(data['shared_effect'],-3)
        self.assertEqual(data['delta_net'],-1)

    def test_month_without_candidate_trades(self):
        from experiment7 import month_delta
        result=month_delta([dict(month='2026-01',net=2)], [dict(month='2026-02',net=5)])
        self.assertEqual([m['delta_net'] for m in result],[2,-5])
        self.assertEqual(result[-1]['count'],0)
