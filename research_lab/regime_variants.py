"""Track B: vary entry filters or size, never the SCALP exit rules."""
from profit_variants import Target100


def efficiency(close, length=20):
    path = close.diff().abs().rolling(length).sum()
    return close.diff(length).abs().div(path.clip(lower=1e-12))


def regime_masks(df, rule):
    if rule == 2:
        ok = df.adx_1h < 25
    elif rule == 3:
        ok = df.atr_pct_4h <= 1.5 * df.atr_pct_med_4h
    elif rule == 4:
        ok = df.chop >= 45
    elif rule == 5:
        width = (df.bb_upper - df.bb_lower) / df.close
        ok = width <= 1.5 * width.shift(1).rolling(96).median()
    elif rule == 6:
        ok = df.vol_ratio <= 2
    elif rule == 7:
        ok = efficiency(df.close) <= .4
    elif rule == 8:
        # Previous two bars before the reversal: directional bodies >= 1 ATR.
        body = (df.close - df.open) / df.atr
        return (~((body.shift(1) <= -1) & (body.shift(2) <= -1)),
                ~((body.shift(1) >= 1) & (body.shift(2) >= 1)))
    elif rule == 9:
        ranging = (df.adx_1h < 25) & (df.chop >= 45)
        trending = df.adx_1h >= 25
        return (ranging | (trending & (df.log_ema20_slope_4h > 0)),
                ranging | (trending & (df.log_ema20_slope_4h < 0)))
    else:
        raise ValueError(rule)
    return ok, ok


class E01P100(Target100):
    rule = 1

    def populate_entry_trend(self, dataframe, metadata):
        if self.rule == 1:
            return super().populate_entry_trend(dataframe, metadata)
        long, short = self._mechanical_directions(dataframe)
        buy, sell = regime_masks(dataframe, self.rule)
        return self._scalp_entries(dataframe, long & buy, short & sell)


class E02P100(E01P100):
    rule = 2


class E03P100(E01P100):
    rule = 3


class E04P100(E01P100):
    rule = 4


class E05P100(E01P100):
    rule = 5


class E06P100(E01P100):
    rule = 6


class E07P100(E01P100):
    rule = 7


class E08P100(E01P100):
    rule = 8


class E09P100(E01P100):
    rule = 9


class E10P100(E01P100):
    def custom_stake_amount(self, pair, current_time, current_rate, proposed_stake,
                            min_stake, max_stake, leverage, entry_tag, side, **kwargs):
        stake = super().custom_stake_amount(pair, current_time, current_rate, proposed_stake,
                                            min_stake, max_stake, leverage, entry_tag, side, **kwargs)
        if stake <= 0:
            return 0.0
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        last = df.iloc[-1]
        if last.adx_1h >= 25 or last.vol_ratio > 2:
            return min(stake, max(min_stake or 0, stake / 2))
        return stake


class E01P110(E01P100):
    threshold = .011


class E02P110(E02P100):
    threshold = .011


class E03P110(E03P100):
    threshold = .011


class E04P110(E04P100):
    threshold = .011


class E05P110(E05P100):
    threshold = .011


class E06P110(E06P100):
    threshold = .011


class E07P110(E07P100):
    threshold = .011


class E08P110(E08P100):
    threshold = .011


class E09P110(E09P100):
    threshold = .011


class E10P110(E10P100):
    threshold = .011
