export type ViewId = 'overview' | 'terminal' | 'control' | 'analytics' | 'copilot';

export type BiasDirection = 'LONG' | 'NEUTRAL' | 'SHORT' | 'AUTO';
export type EngineMode = 'SWING' | 'SCALP' | 'AUTO';
export type Timeframe = '15m' | '1h' | '4h' | '1d' | '3d' | '1w';

export interface OpenTrade {
  trade_id: number;
  pair: string;
  is_short: boolean;
  open_rate: number;
  current_rate: number;
  stop_loss_abs: number;
  stake_amount: number;
  leverage: number;
  profit_pct: number;
  profit_abs: number;
  enter_tag?: string;
  open_date?: string;
  amount?: number;
}

export interface LivePortfolioResponse {
  ok: boolean;
  state: string;
  runmode: string;
  equity: number;
  starting_capital: number;
  realized_profit: number;
  unrealized_profit: number;
  used_layers: number;
  dd_throttled: boolean;
  equity_ath: number;
  open_trades: OpenTrade[];
  error?: string;
}

export interface PairBiasConfig {
  bias: BiasDirection;
  mode: EngineMode;
  initial_layers: number;
  add_layers: number;
  max_layers: number;
  manual_sl?: number | null;
  note?: string;
}

export interface BiasConfigMap {
  _global?: {
    max_total_layers: number;
  };
  [pair: string]: PairBiasConfig | { max_total_layers: number } | undefined;
}

export interface WavePivot {
  date: string;
  price: number;
}

export interface WaveData {
  ok: boolean;
  dir?: 'UP' | 'DOWN';
  pct?: number;
  last?: number;
  A?: WavePivot;
  B?: WavePivot;
  C?: WavePivot;
  t1?: number;
  t2?: number;
  t3?: number;
  invalid?: number;
  invalidated?: boolean;
  error?: string;
}

export type WavesMap = Record<string, WaveData>;

export interface CandlePoint {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface LinePoint {
  time: number;
  value: number;
}

export interface ChartMarker {
  time: number;
  position: 'aboveBar' | 'belowBar' | 'inBar';
  color: string;
  shape: 'arrowUp' | 'arrowDown' | 'circle' | 'square';
  text: string;
}

export interface ChartOpenTrade {
  trade_id: number;
  is_short: boolean;
  open_rate: number;
  stop_loss: number;
}

export interface WaveOverlayPoint {
  time: number;
  value: number;
  kind: 'H' | 'L';
  label: string;
}

export interface WaveOverlayTargets {
  dir: 'UP' | 'DOWN';
  t1: number;
  t1618: number;
  invalid: number;
}

export interface WaveProjectionPoint {
  time: number;
  value: number;
  label: string;
}

export interface WaveProjection {
  dir: 'UP' | 'DOWN';
  triangle_detected: boolean;
  fib_382: number;
  fib_500: number;
  fib_618: number;
  fib_786: number;
  path: WaveProjectionPoint[];
}

export interface LiquidityZone {
  kind: 'support' | 'resistance';
  low: number;
  high: number;
  touches: number;
  fractal_hits?: number;
  wave_hits?: number;
  last_test?: string;
  dist_pct?: number;
  band_width?: number;
  strength?: string;
  label: string;
  reason?: string;
}

export interface MacroAnchors {
  '4h_ema20'?: number;
  '4h_ema52'?: number;
  '4h_vegas_144'?: number;
  '4h_vegas_169'?: number;
  '12h_ema26'?: number;
  '12h_ema52'?: number;
  '12h_dif'?: number;
  '12h_dea'?: number;
  '12h_zero_axis_3bar'?: number;
  '12h_zero_axis_status'?: string;
  '12h_log_macd'?: string;
}

export interface PriceChannel {
  kind: string;
  is_narrow: boolean;
  width_pct: number;
  r2: number;
  label: string;
  upper: LinePoint[];
  mid: LinePoint[];
  lower: LinePoint[];
}

export interface CandlesResponse {
  ok: boolean;
  pair: string;
  timeframe: Timeframe;
  candles: CandlePoint[];
  ema20: LinePoint[];
  ema52: LinePoint[];
  wave_pivots?: WaveOverlayPoint[];
  wave_targets?: WaveOverlayTargets | null;
  wave_projection?: WaveProjection | null;
  zones?: LiquidityZone[];
  channel?: PriceChannel | null;
  macro_anchors?: MacroAnchors | null;
  open_trade: ChartOpenTrade | null;
  markers: ChartMarker[];
  error?: string;
}

export interface HistoryTrade {
  trade_id: number;
  pair: string;
  symbol: string;
  is_short: boolean;
  open_rate: number;
  close_rate: number;
  stake_amount: number;
  leverage: number;
  profit_abs: number;
  profit_pct: number;
  open_date: string;
  close_date: string;
  enter_tag: string;
  exit_reason: string;
}

export interface HistoryStats {
  starting_capital: number;
  total_trades: number;
  wins: number;
  losses: number;
  win_rate: number;
  profit_factor: number;
  total_realized: number;
  pair_pnl: Record<string, number>;
}

export interface HistoryResponse {
  ok: boolean;
  stats: HistoryStats;
  equity_curve: LinePoint[];
  trades: HistoryTrade[];
  error?: string;
}

export interface AiBriefResponse {
  ok: boolean;
  model?: string;
  updated_at?: string;
  elapsed_sec?: number;
  brief?: string;
  error?: string;
}

export interface PriceAlertRule {
  id: string;
  contract: string;
  op: '<=' | '>=';
  price: number;
  title: string;
  note?: string;
  triggered: boolean;
  triggered_at?: string;
}

export interface RankerItem {
  pair: string;
  last: number;
  ema20_1d: number;
  dist_1d_pct: number;
  ema52_12h: number;
  dist_12h_sl_pct: number;
  dif_12h_pct: number;
  zero_axis_status: string;
  short_score: number;
  verdict: string;
}

export interface RankerResponse {
  ok: boolean;
  updated_at?: string;
  items: RankerItem[];
}

export interface ConnectionSettings {
  apiBase: string;
  token: string;
  demoMode: boolean;
}

export interface ToastItem {
  id: number;
  message: string;
  tone: 'neutral' | 'success' | 'danger';
}
