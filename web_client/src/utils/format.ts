import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';
import type { BiasDirection, EngineMode } from '@/types';

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export const SUPPORTED_PAIRS = [
  'BTC/USDT:USDT',
  'ETH/USDT:USDT',
  'SOL/USDT:USDT',
  'XAU/USDT:USDT',
  'MSTR/USDT:USDT',
  'QQQ/USDT:USDT',
] as const;

export const PAIR_META: Record<string, { symbol: string; name: string; contract: string }> = {
  'BTC/USDT:USDT': { symbol: 'BTC', name: '比特币永续', contract: 'BTC_USDT' },
  'ETH/USDT:USDT': { symbol: 'ETH', name: '以太坊永续', contract: 'ETH_USDT' },
  'SOL/USDT:USDT': { symbol: 'SOL', name: 'Solana 永续', contract: 'SOL_USDT' },
  'XAU/USDT:USDT': { symbol: 'XAU', name: '现货黄金永续', contract: 'XAU_USDT' },
  'MSTR/USDT:USDT': { symbol: 'MSTR', name: 'MicroStrategy 永续', contract: 'MSTR_USDT' },
  'QQQ/USDT:USDT': { symbol: 'QQQ', name: '纳指 100 永续', contract: 'QQQ_USDT' },
};

export function pairSymbol(pair: string): string {
  return PAIR_META[pair]?.symbol ?? pair.split('/')[0] ?? pair;
}

export function pairName(pair: string): string {
  return PAIR_META[pair]?.name ?? '永续合约';
}

export function stripEmoji(text: string): string {
  return text
    .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}]/gu, '')
    .replace(/[ \t]{2,}/g, ' ')
    .trim();
}

export function formatPrice(n: number | null | undefined): string {
  if (n === undefined || n === null || Number.isNaN(n)) return '--';
  const abs = Math.abs(n);
  if (abs >= 10000) return n.toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (abs >= 1000) return n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (abs >= 10) return n.toFixed(2);
  return n.toFixed(4);
}

export function formatUsdt(n: number | null | undefined, signed = false): string {
  if (n === undefined || n === null || Number.isNaN(n)) return '--';
  const prefix = signed ? (n >= 0 ? '+' : '-') : n < 0 ? '-' : '';
  return `${prefix}${Math.abs(n).toFixed(2)}`;
}

export function formatPct(n: number | null | undefined, signed = true): string {
  if (n === undefined || n === null || Number.isNaN(n)) return '--';
  const prefix = signed ? (n >= 0 ? '+' : '-') : n < 0 ? '-' : '';
  return `${prefix}${Math.abs(n).toFixed(2)}%`;
}

export const EXIT_REASON_CN: Record<string, string> = {
  stop_loss: '交易所硬止损',
  stoploss_on_exchange: '交易所硬止损',
  trailing_stop_loss: '移动追踪止盈',
  btc_leader_sl_sync: 'BTC 龙头联动止损',
  force_exit: '手动市价平仓',
  manual_bias_exit: '切换方向平仓',
  manual_tp_target: '目标价自动止盈',
  manual_gate_app_sync: 'Gate 手动平仓同步',
  trend_4h_flip_exit: '4H 趋势翻转离场',
  mr_tp_mid: '短线回归 EMA20 止盈',
  mr_timeout_24h: '短线 24h 超时离场',
  box_tp_fast: '横盘箱体快止盈',
  box_tp_mid: '横盘中轴止盈',
  box_breakout_escape: '箱体变盘撤退',
  emergency_exit: '紧急风控平仓',
  roi: '目标止盈',
};

export const ENTRY_TAG_CN: Record<string, string> = {
  mtf_15m_short_confluence: '4H 共振空',
  mtf_15m_long_confluence: '4H 共振多',
  scout_15m_short_breakout: '破位先遣空',
  scout_15m_long_breakout: '破位先遣多',
  scalp_mr_short: '短线极值空',
  scalp_mr_long: '短线极值多',
  range_box_short: '横盘箱体空',
  range_box_long: '横盘箱体多',
  v26_auto_pullback_long: '自动回踩多',
  v26_auto_pullback_short: '自动反抽空',
  force_entry: '手动开仓',
};

export function formatExitReason(reason?: string | null): string {
  if (!reason || reason === '-') return '--';
  const key = reason.trim().toLowerCase();
  return EXIT_REASON_CN[key] ?? stripEmoji(reason);
}

export function formatEntryTag(tag?: string | null): string {
  if (!tag || tag === '-') return '--';
  const key = tag.trim();
  return ENTRY_TAG_CN[key] ?? stripEmoji(tag);
}

export function biasLabel(bias: BiasDirection): string {
  switch (bias) {
    case 'LONG':
      return '做多';
    case 'SHORT':
      return '做空';
    case 'NEUTRAL':
      return '观望';
    case 'AUTO':
      return '自动';
  }
}

export function modeLabel(mode: EngineMode): string {
  switch (mode) {
    case 'SWING':
      return '长线 SWING';
    case 'SCALP':
      return '短线 SCALP';
    case 'AUTO':
      return '自动 AUTO';
  }
}
