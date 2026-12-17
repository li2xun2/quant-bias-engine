import type {
  AiBriefResponse,
  BiasConfigMap,
  CandlesResponse,
  HistoryResponse,
  LivePortfolioResponse,
  PairBiasConfig,
  PriceAlertRule,
  Timeframe,
  WavesMap,
} from '@/types';

const nowSec = Math.floor(Date.now() / 1000);

const BASE_PRICES: Record<string, number> = {
  'BTC/USDT:USDT': 88420,
  'ETH/USDT:USDT': 2945,
  'SOL/USDT:USDT': 142.8,
  'XAU/USDT:USDT': 3682.4,
  'MSTR/USDT:USDT': 186.5,
  'QQQ/USDT:USDT': 518.2,
};

const TF_SECONDS: Record<Timeframe, number> = {
  '15m': 900,
  '1h': 3600,
  '4h': 14400,
  '1d': 86400,
  '3d': 259200,
  '1w': 604800,
};

function seededNoise(seed: number): number {
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x) - 0.5;
}

function computeLogEma(closes: number[], span: number): number[] {
  const alpha = 2 / (span + 1);
  const out: number[] = [];
  let prev = Math.log(Math.max(closes[0] ?? 1, 1e-9));
  for (let i = 0; i < closes.length; i++) {
    const val = Math.log(Math.max(closes[i], 1e-9));
    prev = i === 0 ? val : alpha * val + (1 - alpha) * prev;
    out.push(Math.exp(prev));
  }
  return out;
}

class DemoStateStore {
  bias: BiasConfigMap = {
    _global: { max_total_layers: 6.0 },
    'BTC/USDT:USDT': {
      bias: 'SHORT',
      mode: 'SWING',
      initial_layers: 1.0,
      add_layers: 0.5,
      max_layers: 2.0,
      manual_sl: 91200,
      note: '4H 对数均线死叉，观察 85,400 前低支撑',
    },
    'ETH/USDT:USDT': {
      bias: 'AUTO',
      mode: 'AUTO',
      initial_layers: 1.0,
      add_layers: 0.5,
      max_layers: 2.0,
      manual_sl: null,
      note: 'V40a 自动调度长短双核',
    },
    'SOL/USDT:USDT': {
      bias: 'SHORT',
      mode: 'SCALP',
      initial_layers: 0.5,
      add_layers: 0.5,
      max_layers: 1.5,
      manual_sl: 151.0,
      note: '15m 极值反抽回归 EMA20',
    },
    'XAU/USDT:USDT': {
      bias: 'LONG',
      mode: 'SWING',
      initial_layers: 1.0,
      add_layers: 0.5,
      max_layers: 2.0,
      manual_sl: 3610,
      note: '避险买盘延续，追踪止盈上移',
    },
    'MSTR/USDT:USDT': {
      bias: 'SHORT',
      mode: 'SWING',
      initial_layers: 0.5,
      add_layers: 0.5,
      max_layers: 1.5,
      manual_sl: null,
      note: '高 Beta 跟随 BTC 结构空',
    },
    'QQQ/USDT:USDT': {
      bias: 'NEUTRAL',
      mode: 'SWING',
      initial_layers: 0.5,
      add_layers: 0.5,
      max_layers: 1.0,
      manual_sl: null,
      note: '等待财报周方向明朗',
    },
  };

  openTrades = [
    {
      trade_id: 41,
      pair: 'BTC/USDT:USDT',
      is_short: true,
      open_rate: 89650.0,
      current_rate: 88420.0,
      stop_loss_abs: 91120.0,
      stake_amount: 42.5,
      leverage: 5.0,
      profit_pct: 6.86,
      profit_abs: 2.92,
      enter_tag: 'mtf_15m_short_confluence',
      open_date: '2026-12-17 04:15:00',
      amount: 0.0024,
    },
    {
      trade_id: 43,
      pair: 'XAU/USDT:USDT',
      is_short: false,
      open_rate: 3654.2,
      current_rate: 3682.4,
      stop_loss_abs: 3628.5,
      stake_amount: 31.8,
      leverage: 4.0,
      profit_pct: 3.09,
      profit_abs: 0.98,
      enter_tag: 'mtf_15m_long_confluence',
      open_date: '2026-12-17 07:30:00',
      amount: 0.035,
    },
    {
      trade_id: 44,
      pair: 'SOL/USDT:USDT',
      is_short: true,
      open_rate: 141.95,
      current_rate: 142.8,
      stop_loss_abs: 145.6,
      stake_amount: 24.0,
      leverage: 4.0,
      profit_pct: -2.4,
      profit_abs: -0.58,
      enter_tag: 'scalp_mr_short',
      open_date: '2026-12-17 11:00:00',
      amount: 0.67,
    },
  ];

  alerts: PriceAlertRule[] = [
    {
      id: 'al_demo_1',
      contract: 'BTC_USDT',
      op: '<=',
      price: 85400,
      title: 'BTC 跌破 85,400 日线波浪 T1 目标区',
      note: '留意止盈减仓或移动止损',
      triggered: false,
    },
    {
      id: 'al_demo_2',
      contract: 'BTC_USDT',
      op: '>=',
      price: 91200,
      title: 'BTC 站上 91,200 空头失效分水岭',
      note: '检查是否切回观望',
      triggered: false,
    },
    {
      id: 'al_demo_3',
      contract: 'XAU_USDT',
      op: '>=',
      price: 3675,
      title: '黄金突破 3,675 前高阻力位',
      note: '已触发提醒',
      triggered: true,
      triggered_at: '2026-12-17 09:40',
    },
  ];

  waves: WavesMap = {
    'BTC/USDT:USDT': {
      ok: true,
      dir: 'DOWN',
      pct: 0.08,
      last: 88420,
      A: { date: '11-12', price: 96800 },
      B: { date: '11-28', price: 86200 },
      C: { date: '12-08', price: 92400 },
      t1: 82284,
      t2: 79748,
      t3: 76450,
      invalid: 92400,
      invalidated: false,
    },
    'ETH/USDT:USDT': {
      ok: true,
      dir: 'DOWN',
      pct: 0.08,
      last: 2945,
      A: { date: '11-10', price: 3420 },
      B: { date: '11-26', price: 2890 },
      C: { date: '12-09', price: 3160 },
      t1: 2670,
      t2: 2549,
      t3: 2394,
      invalid: 3160,
      invalidated: false,
    },
    'SOL/USDT:USDT': {
      ok: true,
      dir: 'DOWN',
      pct: 0.08,
      last: 142.8,
      A: { date: '11-14', price: 176.5 },
      B: { date: '11-30', price: 138.0 },
      C: { date: '12-09', price: 154.2 },
      t1: 120.56,
      t2: 112.76,
      t3: 103.05,
      invalid: 154.2,
      invalidated: false,
    },
    'XAU/USDT:USDT': {
      ok: true,
      dir: 'UP',
      pct: 0.035,
      last: 3682.4,
      A: { date: '11-08', price: 3440 },
      B: { date: '11-25', price: 3660 },
      C: { date: '12-04', price: 3565 },
      t1: 3793,
      t2: 3859,
      t3: 3951,
      invalid: 3565,
      invalidated: false,
    },
    'MSTR/USDT:USDT': {
      ok: true,
      dir: 'DOWN',
      pct: 0.08,
      last: 186.5,
      A: { date: '11-13', price: 238.0 },
      B: { date: '11-29', price: 174.0 },
      C: { date: '12-07', price: 204.5 },
      t1: 149.51,
      t2: 137.1,
      t3: 122.02,
      invalid: 204.5,
      invalidated: false,
    },
    'QQQ/USDT:USDT': {
      ok: true,
      dir: 'UP',
      pct: 0.035,
      last: 518.2,
      A: { date: '11-05', price: 492.0 },
      B: { date: '11-22', price: 524.0 },
      C: { date: '12-02', price: 506.0 },
      t1: 538.9,
      t2: 548.3,
      t3: 561.4,
      invalid: 506.0,
      invalidated: false,
    },
  };

  historyTrades = [
    {
      trade_id: 40,
      pair: 'BTC/USDT:USDT',
      symbol: 'BTC',
      is_short: true,
      open_rate: 91840,
      close_rate: 89410,
      stake_amount: 40.0,
      leverage: 5.0,
      profit_abs: 5.29,
      profit_pct: 13.23,
      open_date: '2026-12-15 16:30',
      close_date: '2026-12-16 14:20',
      enter_tag: 'mtf_15m_short_confluence',
      exit_reason: 'trailing_stop_loss',
    },
    {
      trade_id: 39,
      pair: 'ETH/USDT:USDT',
      symbol: 'ETH',
      is_short: true,
      open_rate: 3110,
      close_rate: 2992,
      stake_amount: 35.0,
      leverage: 4.0,
      profit_abs: 5.31,
      profit_pct: 15.17,
      open_date: '2026-12-14 08:15',
      close_date: '2026-12-15 10:45',
      enter_tag: 'scout_15m_short_breakout',
      exit_reason: 'trailing_stop_loss',
    },
    {
      trade_id: 38,
      pair: 'SOL/USDT:USDT',
      symbol: 'SOL',
      is_short: true,
      open_rate: 149.2,
      close_rate: 151.4,
      stake_amount: 25.0,
      leverage: 4.0,
      profit_abs: -1.47,
      profit_pct: -5.89,
      open_date: '2026-12-13 19:00',
      close_date: '2026-12-14 02:10',
      enter_tag: 'scalp_mr_short',
      exit_reason: 'stop_loss',
    },
    {
      trade_id: 37,
      pair: 'XAU/USDT:USDT',
      symbol: 'XAU',
      is_short: false,
      open_rate: 3588.5,
      close_rate: 3648.0,
      stake_amount: 38.0,
      leverage: 4.0,
      profit_abs: 2.52,
      profit_pct: 6.63,
      open_date: '2026-12-11 11:00',
      close_date: '2026-12-13 09:30',
      enter_tag: 'mtf_15m_long_confluence',
      exit_reason: 'trailing_stop_loss',
    },
    {
      trade_id: 36,
      pair: 'MSTR/USDT:USDT',
      symbol: 'MSTR',
      is_short: true,
      open_rate: 201.4,
      close_rate: 188.9,
      stake_amount: 28.0,
      leverage: 4.0,
      profit_abs: 6.95,
      profit_pct: 24.82,
      open_date: '2026-12-09 14:45',
      close_date: '2026-12-11 04:00',
      enter_tag: 'mtf_15m_short_confluence',
      exit_reason: 'trend_4h_flip_exit',
    },
    {
      trade_id: 35,
      pair: 'SOL/USDT:USDT',
      symbol: 'SOL',
      is_short: true,
      open_rate: 156.8,
      close_rate: 148.2,
      stake_amount: 26.0,
      leverage: 4.0,
      profit_abs: 5.7,
      profit_pct: 21.94,
      open_date: '2026-12-07 20:15',
      close_date: '2026-12-09 06:30',
      enter_tag: 'scalp_mr_short',
      exit_reason: 'mr_tp_mid',
    },
    {
      trade_id: 34,
      pair: 'ETH/USDT:USDT',
      symbol: 'ETH',
      is_short: true,
      open_rate: 3060,
      close_rate: 3102,
      stake_amount: 30.0,
      leverage: 4.0,
      profit_abs: -1.65,
      profit_pct: -5.49,
      open_date: '2026-12-06 04:30',
      close_date: '2026-12-06 22:15',
      enter_tag: 'mtf_15m_short_confluence',
      exit_reason: 'btc_leader_sl_sync',
    },
    {
      trade_id: 33,
      pair: 'BTC/USDT:USDT',
      symbol: 'BTC',
      is_short: true,
      open_rate: 93250,
      close_rate: 90480,
      stake_amount: 42.0,
      leverage: 5.0,
      profit_abs: 6.24,
      profit_pct: 14.85,
      open_date: '2026-12-04 09:00',
      close_date: '2026-12-05 21:45',
      enter_tag: 'mtf_15m_short_confluence',
      exit_reason: 'trailing_stop_loss',
    },
  ];

  getPortfolio(): LivePortfolioResponse {
    const realized = this.historyTrades.reduce((acc, t) => acc + t.profit_abs, 0);
    const unrealized = this.openTrades.reduce((acc, t) => acc + t.profit_abs, 0);
    const startingCapital = 100.0;
    const equity = Number((startingCapital + realized + unrealized).toFixed(2));
    const nominal = this.openTrades.reduce((acc, t) => acc + t.stake_amount * t.leverage, 0);
    const usedLayers = Number((nominal / Math.max(equity, 1)).toFixed(2));
    return {
      ok: true,
      state: 'running',
      runmode: 'demo',
      equity,
      starting_capital: startingCapital,
      realized_profit: Number(realized.toFixed(2)),
      unrealized_profit: Number(unrealized.toFixed(2)),
      used_layers: usedLayers,
      dd_throttled: false,
      equity_ath: Math.max(equity, 132.45),
      open_trades: [...this.openTrades],
    };
  }

  getHistory(): HistoryResponse {
    const startingCap = 100.0;
    const chronological = [...this.historyTrades].reverse();
    let eq = startingCap;
    const curve: { time: number; value: number }[] = [];
    const pairPnl: Record<string, number> = {};
    let wins = 0;
    let grossWin = 0;
    let grossLoss = 0;

    chronological.forEach((t, idx) => {
      const ts = nowSec - (chronological.length - idx) * 86400;
      if (idx === 0) {
        curve.push({ time: ts - 86400, value: startingCap });
      }
      eq += t.profit_abs;
      curve.push({ time: ts, value: Number(eq.toFixed(2)) });
      pairPnl[t.symbol] = Number(((pairPnl[t.symbol] ?? 0) + t.profit_abs).toFixed(2));
      if (t.profit_abs > 0) {
        wins += 1;
        grossWin += t.profit_abs;
      } else {
        grossLoss += Math.abs(t.profit_abs);
      }
    });

    const total = this.historyTrades.length;
    return {
      ok: true,
      stats: {
        starting_capital: startingCap,
        total_trades: total,
        wins,
        losses: total - wins,
        win_rate: total > 0 ? Number(((wins / total) * 100).toFixed(1)) : 0,
        profit_factor: grossLoss > 0 ? Number((grossWin / grossLoss).toFixed(2)) : 99,
        total_realized: Number(this.historyTrades.reduce((a, b) => a + b.profit_abs, 0).toFixed(2)),
        pair_pnl: pairPnl,
      },
      equity_curve: curve,
      trades: [...this.historyTrades],
    };
  }

  getCandles(pair: string, timeframe: Timeframe, limit = 160): CandlesResponse {
    const step = TF_SECONDS[timeframe];
    const target = BASE_PRICES[pair] ?? 100;
    const pairSeed = pair.split('').reduce((a, c) => a + c.charCodeAt(0), 0);
    const candles = [];
    let price = target * (pair.startsWith('XAU') || pair.startsWith('QQQ') ? 0.96 : 1.05);

    for (let i = 0; i < limit; i++) {
      const t = Math.floor(nowSec / step) * step - (limit - 1 - i) * step;
      const vol = target * (pair.startsWith('XAU') || pair.startsWith('QQQ') ? 0.0022 : 0.0052);
      const n1 = seededNoise(pairSeed * 1000 + i * 7 + step);
      const n2 = seededNoise(pairSeed * 2000 + i * 13 + step);
      const open = price;
      const remaining = Math.max(1, limit - 1 - i);
      // Brownian bridge pull toward target price so final candle connects smoothly with zero spike
      const bridgePull = (target - open) / remaining;
      const dampedNoise = n1 * vol * Math.min(1, remaining / 10);
      const close = i === limit - 1 ? target : Math.max(open + bridgePull + dampedNoise, target * 0.5);
      const high = Math.max(open, close) + Math.abs(n2) * vol * 0.55;
      const low = Math.min(open, close) - Math.abs(seededNoise(pairSeed + i * 19)) * vol * 0.55;
      candles.push({
        time: t,
        open: Number(open.toFixed(4)),
        high: Number(high.toFixed(4)),
        low: Number(low.toFixed(4)),
        close: Number(close.toFixed(4)),
      });
      price = close;
    }

    const closes = candles.map((c) => c.close);
    const e20 = computeLogEma(closes, 20);
    const e52 = computeLogEma(closes, 52);

    const active = this.openTrades.find((t) => t.pair === pair);
    const markers = [];
    if (candles.length > 40) {
      markers.push({
        time: candles[candles.length - 36].time,
        position: active?.is_short === false ? ('belowBar' as const) : ('aboveBar' as const),
        color: active?.is_short === false ? '#30D158' : '#FF453A',
        shape: active?.is_short === false ? ('arrowUp' as const) : ('arrowDown' as const),
        text: active ? `#${active.trade_id} ${active.is_short ? '空' : '多'}` : '#39 空',
      });
      markers.push({
        time: candles[candles.length - 72].time,
        position: 'belowBar' as const,
        color: '#0A84FF',
        shape: 'circle' as const,
        text: '平 +5.29U',
      });
    }
    markers.sort((a, b) => a.time - b.time);

    return {
      ok: true,
      pair,
      timeframe,
      candles,
      ema20: candles.map((c, i) => ({ time: c.time, value: Number(e20[i].toFixed(4)) })),
      ema52: candles.map((c, i) => ({ time: c.time, value: Number(e52[i].toFixed(4)) })),
      open_trade: active
        ? {
            trade_id: active.trade_id,
            is_short: active.is_short,
            open_rate: active.open_rate,
            stop_loss: active.stop_loss_abs,
          }
        : null,
      markers,
    };
  }

  getAiBrief(): AiBriefResponse {
    const nowStr = new Date().toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
    return {
      ok: true,
      model: 'deepseek-v4-1-flash (Demo)',
      updated_at: nowStr,
      brief: [
        '### 1. 当前市场体制',
        '加密主流处于 **4H 弱势调整与分化结构**，BTC 对数 EMA20 持续位于 EMA52 下方；现货黄金（XAU）维持独立多头趋势，呈现典型的跨资产对冲格局。',
        '',
        '### 2. 推荐组合配置',
        '- **BTC / MSTR**：维持 `SHORT + SWING`，保留硬止损与 V39b 龙头联动防御，避免在反抽中段追空。',
        '- **ETH**：建议启用 V40a `AUTO + AUTO` 自动调度，在 4H 共振与 15m 均值回归之间零冲突切换。',
        '- **SOL**：保持 `SHORT + SCALP`，利用 15m 极端偏离回归 EMA20 快速落袋。',
        '- **XAU**：维持 `LONG + SWING`，随结构低点上移追踪止盈。',
        '',
        '### 3. 核心多空分水岭',
        '- `BTC` 空头失效分水岭：**92,400**（日线波浪 C 点），下方第一目标 `T1 = 82,284`。',
        '- `ETH` 强压力区：**3,160**，未有效站稳前以逢高防御为主。',
        '- `XAU` 多头生命线：**3,565**，上方延伸目标 `T1 = 3,793`。',
        '',
        '### 4. 未来 12-24 小时最大风险',
        '> 留意 12H MACD 底背离触发的短线空头回补反抽，组合名义暴露建议控制在 **6.0 层以内**，严禁手动撤除交易所硬止损。',
      ].join('\n'),
    };
  }

  updateGlobalCap(maxTotalLayers: number): BiasConfigMap {
    this.bias._global = { max_total_layers: maxTotalLayers };
    return { ...this.bias };
  }

  updatePairBias(pair: string, config: PairBiasConfig): BiasConfigMap {
    this.bias[pair] = { ...config };
    return { ...this.bias };
  }

  forceExit(tradeId: number): { ok: boolean } {
    const idx = this.openTrades.findIndex((t) => t.trade_id === tradeId);
    if (idx !== -1) {
      const [closed] = this.openTrades.splice(idx, 1);
      this.historyTrades.unshift({
        trade_id: closed.trade_id,
        pair: closed.pair,
        symbol: closed.pair.split('/')[0],
        is_short: closed.is_short,
        open_rate: closed.open_rate,
        close_rate: closed.current_rate,
        stake_amount: closed.stake_amount,
        leverage: closed.leverage,
        profit_abs: closed.profit_abs,
        profit_pct: closed.profit_pct,
        open_date: closed.open_date ?? '2026-12-17 08:00',
        close_date: new Date().toISOString().slice(0, 16).replace('T', ' '),
        enter_tag: closed.enter_tag ?? 'manual',
        exit_reason: 'force_exit',
      });
    }
    return { ok: true };
  }

  saveAlerts(rules: PriceAlertRule[]): PriceAlertRule[] {
    this.alerts = [...rules];
    return [...this.alerts];
  }
}

export const demoStore = new DemoStateStore();
