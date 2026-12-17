"""Lab-only entry gates and shared-wallet experiments."""
from datetime import timedelta

from freqtrade.persistence import Trade
from freqtrade.strategy import informative
from HumanBiasExecutionStrategy import HumanBiasExecutionStrategy
from profit_variants import Target100


class F01(Target100):
    pass


class F02(F01):
    def populate_entry_trend(self, dataframe, metadata):
        buy, sell = self._mechanical_directions(dataframe)
        flat = (dataframe.adx_1h < 25) & (dataframe.chop >= 45)
        return self._scalp_entries(dataframe, buy & flat, sell & flat)


class F03(F01):
    @informative('1d')
    def populate_indicators_1d(self, dataframe, metadata):
        frame = super().populate_indicators_1d(dataframe, metadata)
        frame['daily_delta'] = frame.ema20.diff()
        return frame

    def populate_entry_trend(self, dataframe, metadata):
        buy, sell = self._mechanical_directions(dataframe)
        slope = dataframe.daily_delta_1d
        return self._scalp_entries(dataframe, buy & (slope > 0), sell & (slope < 0))


def btc_change(frame, btc):
    prices = btc.set_index('date').close
    now = frame.date.map(prices)
    past = (frame.date - timedelta(hours=12)).map(prices)
    return now / past - 1


class F04(F01):
    def populate_entry_trend(self, dataframe, metadata):
        btc = self.dp.get_pair_dataframe(pair='BTC/USDT:USDT', timeframe='15m')
        change = btc_change(dataframe, btc)
        buy, sell = self._mechanical_directions(dataframe)
        return self._scalp_entries(dataframe, buy & (change > -.03), sell & (change < .03))


def cooling(trades, now):
    closed = sorted((t for t in trades if t.close_date_utc < now), key=lambda t:t.close_date_utc)
    return (len(closed)>=3 and now-closed[-1].close_date_utc < timedelta(hours=24)
            and all(t.close_profit_abs < 0 for t in closed[-3:]))


class F05(F01):
    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force, current_time,
                            entry_tag, side, **kwargs):
        if cooling(Trade.get_trades_proxy(is_open=False), current_time):
            return False
        return super().confirm_trade_entry(pair, order_type, amount, rate, time_in_force,
                                           current_time, entry_tag, side, **kwargs)


class F06(F01):
    def custom_stake_amount(self, pair, current_time, current_rate, proposed_stake,
                            min_stake, max_stake, leverage, entry_tag, side, **kwargs):
        stake = super().custom_stake_amount(pair,current_time,current_rate,proposed_stake,
                                            min_stake,max_stake,leverage,entry_tag,side,**kwargs)
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        last = df.iloc[-1]
        if not (last.atr_pct_4h > 0 and last.atr_pct_med_4h > 0):
            return 0.0
        scale = max(.5, min(1., last.atr_pct_med_4h / last.atr_pct_4h))
        return min(stake, max(min_stake or 0, stake * scale))


def extra(tag):
    return bool(tag and tag.startswith('scalp_mr_') and tag.endswith('_lab7'))


class F07(HumanBiasExecutionStrategy):
    reserve = 1

    def populate_entry_trend(self, dataframe, metadata):
        frame = super().populate_entry_trend(dataframe, metadata)
        idle = (frame.enter_long != 1) & (frame.enter_short != 1)
        buy, sell = self._mechanical_directions(frame)
        self._scalp_entries(frame, idle & buy, idle & sell)
        added = idle & ((frame.enter_long == 1) | (frame.enter_short == 1))
        frame.loc[added,'enter_tag'] = frame.loc[added,'enter_tag'] + '_lab7'
        return frame

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force, current_time,
                            entry_tag, side, **kwargs):
        if extra(entry_tag) and self.reserve:
            if len(Trade.get_trades_proxy(is_open=True)) >= self.config['max_open_trades'] - self.reserve:
                return False
        return super().confirm_trade_entry(pair, order_type, amount, rate, time_in_force,
                                           current_time, entry_tag, side, **kwargs)

    def custom_stoploss(self, pair, trade, current_time, current_rate, current_profit, after_fill, **kwargs):
        if extra(trade.enter_tag):
            return -.025 * trade.leverage if after_fill else None
        return super().custom_stoploss(pair,trade,current_time,current_rate,current_profit,after_fill,**kwargs)

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        reason = super().custom_exit(pair,trade,current_time,current_rate,current_profit,**kwargs)
        if extra(trade.enter_tag) and reason=='mr_tp_mid' and current_profit/trade.leverage < .01:
            return None
        return reason


class F08(F07):
    reserve = 0
