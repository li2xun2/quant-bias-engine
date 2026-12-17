"""Entry-only filters on top of the unchanged mechanical SCALP direction."""
from pathlib import Path
import pandas as pd
import numpy as np
import talib
from profit_variants import Target100


def last_five(frame, bars):
    # An open-labelled 15m row at 12:00 can use 12:10-12:15, never 12:15-12:20.
    index = frame.date + pd.Timedelta(minutes=10)
    last = bars.set_index('date').reindex(index)
    last.index = frame.index
    valid = last.close.eq(frame.close) & last.volume.gt(0)
    return (last.close - last.open).where(valid)


def exhaustion_flags(frame, bars):
    # Use the archived 4h warmup, not just the 80 bars loaded by the base class.
    groups = bars.set_index('date').close.resample('12h', label='right')
    closes = groups.last().where(groups.count() == 3).dropna()
    hist = pd.Series(talib.MACD(np.log(closes.to_numpy()))[2], index=closes.index)
    ready = hist.shift(2).notna()
    bull = (hist > 0) & (hist < hist.shift()) & (hist.shift() < hist.shift(2))
    bear = (hist < 0) & (hist > hist.shift()) & (hist.shift() > hist.shift(2))
    flags = pd.DataFrame({'long': ready & ~bull, 'short': ready & ~bear})
    aligned = flags.reindex(frame.date + pd.Timedelta(minutes=15), method='ffill',
                            tolerance=pd.Timedelta(minutes=705)).fillna(False)
    aligned.index = frame.index
    return aligned


class M01P100(Target100):
    five = slope = exhaustion = daily = False

    def populate_entry_trend(self, dataframe, metadata):
        long, short = self._mechanical_directions(dataframe)
        if self.slope:
            slope = dataframe['log_ema20_slope_4h']
            long &= slope > 0
            short &= slope < 0
        if self.exhaustion:
            coin = metadata['pair'].split('/')[0]
            bars = pd.read_feather(Path('/lab/data/gate/futures') / f'{coin}_USDT_USDT-4h-futures.feather')
            flags = exhaustion_flags(dataframe, bars)
            long &= flags['long']
            short &= flags['short']
        if self.daily:
            long &= dataframe.close_1d > dataframe.ema20_1d
            short &= dataframe.close_1d < dataframe.ema20_1d
        if self.five:
            coin = metadata['pair'].split('/')[0]
            bars = pd.read_feather(Path('/lab/m5') / f'{coin}_USDT_USDT-5m-futures.feather')
            delta = last_five(dataframe, bars)
            long &= delta > 0
            short &= delta < 0
        return self._scalp_entries(dataframe, long, short)


class M02P100(M01P100):
    five = True


class M03P100(M01P100):
    slope = True


class M04P100(M03P100):
    five = True


class M05P100(M03P100):
    exhaustion = True


class M06P100(M03P100):
    daily = True


class M07P100(M06P100):
    five = True


class M01P110(M01P100):
    threshold = .011


class M02P110(M02P100):
    threshold = .011


class M03P110(M03P100):
    threshold = .011


class M04P110(M04P100):
    threshold = .011


class M05P110(M05P100):
    threshold = .011


class M06P110(M06P100):
    threshold = .011


class M07P110(M07P100):
    threshold = .011
