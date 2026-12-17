"""Track B only. Overlay risk controls without changing V41c signals or exits."""
from datetime import timedelta
from freqtrade.persistence import Trade
from HumanBiasExecutionStrategy import HumanBiasExecutionStrategy


def step_level(level, dd):
    # Hysteresis: defensive thresholds 5/10/15%, recovery 3/7/12%.
    while level < 3 and dd >= (.05,.10,.15)[level] - 1e-10:
        level += 1
    while level and dd <= (.03,.07,.12)[level-1] + 1e-10:
        level -= 1
    return level


def reduce_size(stake, factor, minimum):
    if stake is None or stake <= 0 or factor == 1:
        return stake
    scaled = stake * factor
    return scaled if scaled >= (minimum or 0) else 0.


class G01(HumanBiasExecutionStrategy):
    pass


class RiskOverlay(G01):
    rule = 0

    def closed_state(self, now):
        # Only earlier settlements. Aggregate simultaneous closes before updating peaks.
        if getattr(self,'_checked_at',None) == now:
            return self._state
        trades = sorted((t for t in Trade.get_trades_proxy(is_open=False) if t.close_date_utc < now),
                        key=lambda t:(t.close_date_utc,t.id))
        loss = (len(trades)>=3 and now-trades[-1].close_date_utc < timedelta(hours=24)
                and all(t.close_profit_abs < 0 for t in trades[-3:]))
        by_time = {}
        for t in trades:
            by_time[t.close_date_utc] = by_time.get(t.close_date_utc,0.) + t.close_profit_abs
        peak = balance = float(self.config['dry_run_wallet'])
        level = dd = 0
        for profit in by_time.values():
            balance += profit
            peak = max(peak,balance)
            dd = 1-balance/peak
            level = step_level(level,dd)
        self._state = loss, dd, level
        self._checked_at = now
        return self._state

    def factor(self,pair,now,side,adding):
        if self.rule==6:
            frame,_ = self.dp.get_analyzed_dataframe(pair,self.timeframe)
            last = frame.iloc[-1]
            return .5 if last.atr_pct_4h > 1.5*last.atr_pct_med_4h else 1.
        if self.rule==7:
            if adding:
                return 1.
            count = sum(t.is_short == (side=='short') for t in Trade.get_trades_proxy(is_open=True))
            return 0. if count>=2 else 1.
        loss,dd,level = self.closed_state(now)
        if self.rule==2:
            return 0. if loss and not adding else 1.
        if self.rule==3:
            return .5 if loss else 1.
        if self.rule==4:
            return .7 if dd>=.05-1e-10 else 1.
        if self.rule==5:
            return 0. if adding and dd>=.10-1e-10 else 1.
        if self.rule==8:
            if adding and level>=2:
                return 0.
            return (1.,.75,.50,.25)[level]
        raise ValueError(self.rule)

    def custom_stake_amount(self,pair,current_time,current_rate,proposed_stake,min_stake,max_stake,
                            leverage,entry_tag,side,**kwargs):
        stake = super().custom_stake_amount(pair,current_time,current_rate,proposed_stake,min_stake,
                                            max_stake,leverage,entry_tag,side,**kwargs)
        if not stake:
            return 0.
        return reduce_size(stake,self.factor(pair,current_time,side,False),min_stake)

    def adjust_trade_position(self,trade,current_time,current_rate,current_profit,min_stake,max_stake,
                              current_entry_rate,current_exit_rate,current_entry_profit,current_exit_profit,**kwargs):
        size = super().adjust_trade_position(trade,current_time,current_rate,current_profit,min_stake,max_stake,
                                             current_entry_rate,current_exit_rate,current_entry_profit,
                                             current_exit_profit,**kwargs)
        if size is None or size<=0:
            return size
        side = 'short' if trade.is_short else 'long'
        return reduce_size(size,self.factor(trade.pair,current_time,side,True),min_stake) or None


class G02(RiskOverlay):
    rule = 2


class G03(RiskOverlay):
    rule = 3


class G04(RiskOverlay):
    rule = 4


class G05(RiskOverlay):
    rule = 5


class G06(RiskOverlay):
    rule = 6


class G07(RiskOverlay):
    rule = 7


class G08(RiskOverlay):
    rule = 8
