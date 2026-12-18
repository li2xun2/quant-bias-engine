import { useEffect, useState } from 'react';
import {
  ArrowUpRight,
  CandlestickChart,
  Crosshair,
  Layers,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
  XCircle,
} from 'lucide-react';
import type {
  BiasConfigMap,
  ConnectionSettings,
  HistoryResponse,
  LivePortfolioResponse,
  OpenTrade,
  RankerResponse,
  ViewId,
} from '@/types';
import { fetchRanker } from '@/services/api';
import {
  cn,
  formatEntryTag,
  formatPct,
  formatPrice,
  formatUsdt,
  pairName,
  pairSymbol,
} from '@/utils/format';
import { EquityCurveChart } from '@/components/EquityCurveChart';
import { RiskBar } from '@/components/RiskBar';

interface OverviewViewProps {
  settings: ConnectionSettings;
  portfolio: LivePortfolioResponse | null;
  history: HistoryResponse | null;
  bias: BiasConfigMap;
  onJumpToPair: (pair: string) => void;
  onSelectView: (view: ViewId) => void;
  onRequestForceExit: (trade: OpenTrade) => void;
}

export function OverviewView({
  settings,
  portfolio,
  history,
  bias,
  onJumpToPair,
  onSelectView,
  onRequestForceExit,
}: OverviewViewProps) {
  const [ranker, setRanker] = useState<RankerResponse | null>(null);
  const [loadingRanker, setLoadingRanker] = useState(false);

  const loadRanker = async (force = false) => {
    setLoadingRanker(true);
    try {
      const data = await fetchRanker(settings, force);
      if (data.ok) setRanker(data);
    } catch {
      // ignore transient error
    } finally {
      setLoadingRanker(false);
    }
  };

  useEffect(() => {
    void loadRanker(false);
  }, [settings.apiBase, settings.token, settings.demoMode]);
  const equity = portfolio?.equity ?? 0;
  const startCap = portfolio?.starting_capital ?? 100;
  const realized = portfolio?.realized_profit ?? 0;
  const unrealized = portfolio?.unrealized_profit ?? 0;
  const netPnl = realized + unrealized;
  const netPct = startCap > 0 ? (netPnl / startCap) * 100 : 0;
  const usedLayers = portfolio?.used_layers ?? 0;
  const maxLayers = bias._global?.max_total_layers ?? 10.0;
  const layerRatio = Math.min(100, (usedLayers / Math.max(maxLayers, 0.1)) * 100);
  const openTrades = portfolio?.open_trades ?? [];
  const curve = history?.equity_curve ?? [];

  return (
    <div className="space-y-5">
      {/* Top Hero Row: 8-col Equity Strip + 4-col Mini Sparkline */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Hero Equity Strip */}
        <section className="xl:col-span-8 rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-5 flex flex-col justify-between gap-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="text-[11.5px] font-medium uppercase tracking-[0.06em] text-[rgba(235,235,245,0.46)]">
                实盘账户总净值
              </div>
              <div className="mt-1.5 flex items-baseline gap-2.5">
                <span className="font-mono text-[36px] leading-none font-semibold tracking-[-0.03em] text-white tabular-nums">
                  {formatUsdt(equity)}
                </span>
                <span className="font-mono text-[13px] font-medium text-[rgba(235,235,245,0.46)]">
                  USDT
                </span>
                <span
                  className={cn(
                    'ml-1 inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[12px] font-medium tabular-nums',
                    netPnl >= 0
                      ? 'bg-[#30D158]/15 text-[#30D158]'
                      : 'bg-[#FF453A]/15 text-[#FF453A]',
                  )}
                >
                  {netPnl >= 0 ? (
                    <TrendingUp className="h-3.5 w-3.5" strokeWidth={1.75} />
                  ) : (
                    <TrendingDown className="h-3.5 w-3.5" strokeWidth={1.75} />
                  )}
                  {formatUsdt(netPnl, true)} U ({formatPct(netPct)})
                </span>
              </div>
            </div>

            {/* V24a Drawdown Throttle Badge */}
            <div
              className={cn(
                'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px] font-medium',
                portfolio?.dd_throttled
                  ? 'bg-[#FF9F0A]/12 border-[#FF9F0A]/30 text-[#FF9F0A]'
                  : 'bg-[#30D158]/12 border-[#30D158]/30 text-[#30D158]',
              )}
            >
              {portfolio?.dd_throttled ? (
                <ShieldAlert className="h-3.5 w-3.5" strokeWidth={1.75} />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} />
              )}
              <span>{portfolio?.dd_throttled ? '回撤减速 0.6x' : '全速 1.0x'}</span>
            </div>
          </div>

          {/* 3 Compact KPI Subcards */}
          <div className="grid grid-cols-3 gap-3">
            <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-3.5 py-2.5">
              <div className="text-[11px] text-[rgba(235,235,245,0.5)]">已实现落袋</div>
              <div
                className={cn(
                  'mt-1 font-mono text-[15px] font-semibold tabular-nums',
                  realized >= 0 ? 'text-[#30D158]' : 'text-[#FF453A]',
                )}
              >
                {formatUsdt(realized, true)} U
              </div>
            </div>
            <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-3.5 py-2.5">
              <div className="text-[11px] text-[rgba(235,235,245,0.5)]">当前未实现</div>
              <div
                className={cn(
                  'mt-1 font-mono text-[15px] font-semibold tabular-nums',
                  unrealized >= 0 ? 'text-[#30D158]' : 'text-[#FF453A]',
                )}
              >
                {formatUsdt(unrealized, true)} U
              </div>
            </div>
            <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-3.5 py-2.5">
              <div className="text-[11px] text-[rgba(235,235,245,0.5)]">历史高水位 ATH</div>
              <div className="mt-1 font-mono text-[15px] font-semibold text-white tabular-nums">
                {portfolio?.equity_ath ? `${formatUsdt(portfolio.equity_ath)} U` : '--'}
              </div>
            </div>
          </div>

          {/* Portfolio Exposure Bar */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-[12px]">
              <span className="flex items-center gap-1.5 text-[rgba(235,235,245,0.62)]">
                <Layers className="h-3.5 w-3.5 text-[#0A84FF]" strokeWidth={1.6} />
                <span>组合名义暴露层数</span>
              </span>
              <span className="font-mono tabular-nums text-white">
                <span className="font-semibold text-[#0A84FF]">{usedLayers.toFixed(2)}</span>
                <span className="text-[rgba(235,235,245,0.42)]"> / {maxLayers.toFixed(1)} 层</span>
              </span>
            </div>
            <div className="h-2 rounded-full bg-[#141416] border border-white/[0.06] overflow-hidden">
              <div
                className={cn(
                  'h-full rounded-full transition-all duration-300',
                  layerRatio >= 85
                    ? 'bg-[#FF453A]'
                    : layerRatio >= 65
                      ? 'bg-[#FF9F0A]'
                      : 'bg-[#0A84FF]',
                )}
                style={{ width: `${Math.max(layerRatio, usedLayers > 0 ? 3 : 0)}%` }}
              />
            </div>
          </div>
        </section>

        {/* Mini Equity Sparkline Card */}
        <section className="xl:col-span-4 rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <div>
              <div className="text-[13px] font-semibold text-white">净值曲线趋势</div>
              <div className="text-[11.5px] text-[rgba(235,235,245,0.46)] mt-0.5">
                已平仓累计净值走势
              </div>
            </div>
            <button
              type="button"
              onClick={() => onSelectView('analytics')}
              className="inline-flex items-center gap-1 rounded-lg bg-[#2C2C2E] px-2.5 py-1 text-[11.5px] font-medium text-white hover:bg-[#3A3A3C] transition-colors"
            >
              <span>完整复盘</span>
              <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.6} />
            </button>
          </div>

          <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-2 py-1.5 overflow-hidden">
            <EquityCurveChart data={curve} height={116} compact />
          </div>

          <div className="grid grid-cols-3 gap-2 pt-1 border-t border-white/[0.06] text-center">
            <div>
              <div className="text-[10.5px] text-[rgba(235,235,245,0.44)]">累计成交</div>
              <div className="mt-0.5 font-mono text-[13px] font-semibold text-white tabular-nums">
                {history?.stats.total_trades ?? 0} 笔
              </div>
            </div>
            <div>
              <div className="text-[10.5px] text-[rgba(235,235,245,0.44)]">历史胜率</div>
              <div className="mt-0.5 font-mono text-[13px] font-semibold text-[#30D158] tabular-nums">
                {(history?.stats.win_rate ?? 0).toFixed(1)}%
              </div>
            </div>
            <div>
              <div className="text-[10.5px] text-[rgba(235,235,245,0.44)]">盈亏比 PF</div>
              <div className="mt-0.5 font-mono text-[13px] font-semibold text-[#0A84FF] tabular-nums">
                {(history?.stats.profit_factor ?? 0).toFixed(2)}
              </div>
            </div>
          </div>
        </section>
      </div>

      {/* Active Positions Section */}
      <section className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.06]">
          <div className="flex items-center gap-2.5">
            <h2 className="text-[14.5px] font-semibold text-white">当前活跃持仓</h2>
            <span className="rounded-full bg-[#141416] border border-white/[0.08] px-2 py-0.5 font-mono text-[11.5px] text-[rgba(235,235,245,0.72)] tabular-nums">
              {openTrades.length} 笔
            </span>
          </div>
          <span className="hidden sm:inline text-[12px] text-[rgba(235,235,245,0.44)]">
            点击标的跳转看盘视图联动 K 线
          </span>
        </div>

        {openTrades.length === 0 ? (
          <div className="py-16 px-6 text-center space-y-2">
            <div className="text-[14px] font-medium text-[rgba(235,235,245,0.76)]">
              当前无活跃持仓
            </div>
            <div className="text-[12.5px] text-[rgba(235,235,245,0.42)]">
              策略引擎正在后台持续监控 6 个标的的多周期信号与风控条件
            </div>
          </div>
        ) : (
          <div className="divide-y divide-white/[0.06]">
            {openTrades.map((trade) => {
              const sym = pairSymbol(trade.pair);
              const nominal = trade.stake_amount * trade.leverage;
              const isPos = trade.profit_abs >= 0;
              return (
                <div
                  key={trade.trade_id}
                  className="p-5 hover:bg-white/[0.02] transition-colors"
                >
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-center">
                    {/* Pair & Entry Tag */}
                    <div className="lg:col-span-3 flex items-center gap-3 min-w-0">
                      <button
                        type="button"
                        onClick={() => onJumpToPair(trade.pair)}
                        className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#141416] border border-white/[0.08] font-mono text-[12px] font-semibold text-white hover:border-[#0A84FF]/60 transition-colors"
                        title={`在看盘视图查看 ${sym}`}
                      >
                        {sym}
                      </button>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <button
                            type="button"
                            onClick={() => onJumpToPair(trade.pair)}
                            className="text-[14px] font-semibold text-white hover:text-[#0A84FF] transition-colors"
                          >
                            {sym}
                          </button>
                          <span
                            className={cn(
                              'rounded-md px-1.5 py-0.5 text-[11px] font-medium',
                              trade.is_short
                                ? 'bg-[#FF453A]/15 text-[#FF453A]'
                                : 'bg-[#30D158]/15 text-[#30D158]',
                            )}
                          >
                            {trade.is_short ? '做空' : '做多'} {trade.leverage}x
                          </span>
                          <span className="font-mono text-[11px] text-[rgba(235,235,245,0.42)]">
                            #{trade.trade_id}
                          </span>
                        </div>
                        <div className="mt-1 flex items-center gap-2 text-[11.5px] text-[rgba(235,235,245,0.5)]">
                          <span>{pairName(trade.pair)}</span>
                          <span className="text-white/20">·</span>
                          <span className="rounded bg-[#141416] px-1.5 py-0.5 text-[10.5px] text-[rgba(235,235,245,0.72)]">
                            {formatEntryTag(trade.enter_tag)}
                          </span>
                        </div>
                      </div>
                    </div>

                    {/* Metrics: Price & Size */}
                    <div className="lg:col-span-3 grid grid-cols-2 gap-4 font-mono tabular-nums">
                      <div className="min-w-0">
                        <div className="font-sans text-[11px] text-[rgba(235,235,245,0.44)]">
                          最新 / 入场价
                        </div>
                        <div className="mt-0.5 text-[13px] font-semibold text-white truncate">
                          {formatPrice(trade.current_rate)}
                        </div>
                        <div className="text-[11px] text-[rgba(235,235,245,0.46)] truncate">
                          入场 {formatPrice(trade.open_rate)}
                        </div>
                      </div>
                      <div className="min-w-0">
                        <div className="font-sans text-[11px] text-[rgba(235,235,245,0.44)]">
                          名义 / 保证金
                        </div>
                        <div className="mt-0.5 text-[13px] font-semibold text-white truncate">
                          {nominal.toFixed(1)} U
                        </div>
                        <div className="text-[11px] text-[rgba(235,235,245,0.46)] truncate">
                          保证金 {trade.stake_amount.toFixed(2)} U
                        </div>
                      </div>
                    </div>

                    {/* Visual Risk Bar */}
                    <div className="lg:col-span-3">
                      <RiskBar
                        isShort={trade.is_short}
                        openRate={trade.open_rate}
                        currentRate={trade.current_rate}
                        stopLoss={trade.stop_loss_abs}
                      />
                    </div>

                    {/* PnL + Actions */}
                    <div className="lg:col-span-3 flex items-center justify-between lg:justify-end gap-3">
                      <div className="text-left lg:text-right font-mono tabular-nums">
                        <div
                          className={cn(
                            'text-[14.5px] font-semibold',
                            isPos ? 'text-[#30D158]' : 'text-[#FF453A]',
                          )}
                        >
                          {formatUsdt(trade.profit_abs, true)} U
                        </div>
                        <div
                          className={cn(
                            'text-[11.5px]',
                            isPos ? 'text-[#30D158]/80' : 'text-[#FF453A]/80',
                          )}
                        >
                          {formatPct(trade.profit_pct)}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => onJumpToPair(trade.pair)}
                          title="查看 K 线图"
                          className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#141416] border border-white/[0.08] text-[rgba(235,235,245,0.72)] hover:text-white hover:border-white/[0.18] transition-colors"
                        >
                          <CandlestickChart className="h-3.5 w-3.5" strokeWidth={1.6} />
                        </button>
                        <button
                          type="button"
                          onClick={() => onRequestForceExit(trade)}
                          className="inline-flex items-center gap-1 h-8 rounded-lg bg-[#FF453A]/12 border border-[#FF453A]/30 px-2.5 text-[12px] font-medium text-[#FF453A] hover:bg-[#FF453A]/20 transition-colors"
                        >
                          <XCircle className="h-3.5 w-3.5" strokeWidth={1.6} />
                          <span>市价平仓</span>
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Optimal Short/Macro Risk-Reward Pair Ranker */}
      <section className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Crosshair className="h-4 w-4 text-[#FFB340]" strokeWidth={1.7} />
            <div>
              <h3 className="text-[14px] font-semibold text-white">
                最优性价比选币雷达（1D 压力墙 &amp; 12H 止损成本）
              </h3>
              <p className="text-[11.5px] text-[rgba(235,235,245,0.48)]">
                横向对比各标的距 1D EMA20 与 12H EMA52 止损距离，点击行直接查看 K 线与流动性区
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => void loadRanker(true)}
            disabled={loadingRanker}
            className="inline-flex items-center gap-1.5 h-7 rounded-lg bg-[#141416] border border-white/[0.08] px-2.5 text-[11.5px] text-[rgba(235,235,245,0.72)] hover:text-white transition-colors"
          >
            <RefreshCw className={cn('h-3 w-3', loadingRanker && 'animate-spin text-[#0A84FF]')} strokeWidth={1.7} />
            <span>刷新雷达</span>
          </button>
        </div>

        {ranker && ranker.items.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse font-mono text-[12px] tabular-nums">
              <thead>
                <tr className="border-b border-white/[0.07] text-[10.5px] font-sans text-[rgba(235,235,245,0.44)]">
                  <th className="py-2 pr-3 font-medium">标的</th>
                  <th className="py-2 px-3 font-medium">现价</th>
                  <th className="py-2 px-3 font-medium">距 1D EMA20</th>
                  <th className="py-2 px-3 font-medium">12H EMA52 止损距</th>
                  <th className="py-2 px-3 font-medium">12H 零轴状态</th>
                  <th className="py-2 px-3 font-medium">性价比分</th>
                  <th className="py-2 pl-3 font-medium">研判建议</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05]">
                {ranker.items.map((item, idx) => (
                  <tr
                    key={item.pair}
                    onClick={() => onJumpToPair(item.pair)}
                    className="cursor-pointer hover:bg-white/[0.03] transition-colors"
                  >
                    <td className="py-2.5 pr-3">
                      <div className="flex items-center gap-2">
                        {idx === 0 && item.short_score >= 75 && (
                          <span className="h-1.5 w-1.5 rounded-full bg-[#FFB340]" />
                        )}
                        <span className="font-semibold text-white">{pairSymbol(item.pair)}</span>
                        <span className="font-sans text-[11px] text-[rgba(235,235,245,0.42)]">
                          {pairName(item.pair)}
                        </span>
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-white">{formatPrice(item.last)}</td>
                    <td className="py-2.5 px-3">
                      <span
                        className={cn(
                          item.dist_1d_pct >= 0 && item.dist_1d_pct <= 4
                            ? 'text-[#FFB340] font-semibold'
                            : 'text-[rgba(235,235,245,0.72)]',
                        )}
                      >
                        {item.dist_1d_pct >= 0 ? '+' : ''}
                        {item.dist_1d_pct.toFixed(2)}%
                      </span>
                    </td>
                    <td className="py-2.5 px-3">
                      <span
                        className={cn(
                          item.dist_12h_sl_pct > 0 && item.dist_12h_sl_pct <= 7.5
                            ? 'text-[#5DE27B] font-semibold'
                            : 'text-[rgba(235,235,245,0.68)]',
                        )}
                      >
                        {formatPrice(item.ema52_12h)} ({item.dist_12h_sl_pct >= 0 ? '+' : ''}
                        {item.dist_12h_sl_pct.toFixed(1)}%)
                      </span>
                    </td>
                    <td className="py-2.5 px-3 font-sans text-[11.5px] text-[rgba(235,235,245,0.68)]">
                      {item.zero_axis_status} ({item.dif_12h_pct >= 0 ? '+' : ''}
                      {item.dif_12h_pct.toFixed(2)}%)
                    </td>
                    <td className="py-2.5 px-3">
                      <span
                        className={cn(
                          'inline-block rounded-md px-1.5 py-0.5 text-[11px] font-semibold',
                          item.short_score >= 80
                            ? 'bg-[#FF9F0A]/20 text-[#FFB340]'
                            : item.short_score >= 65
                              ? 'bg-[#30D158]/15 text-[#5DE27B]'
                              : 'bg-white/[0.06] text-[rgba(235,235,245,0.64)]',
                        )}
                      >
                        {item.short_score}
                      </span>
                    </td>
                    <td className="py-2.5 pl-3 font-sans text-[11.5px] text-[rgba(235,235,245,0.8)]">
                      {item.verdict}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="rounded-xl bg-[#141416] border border-white/[0.06] py-5 text-center text-[12px] text-[rgba(235,235,245,0.48)]">
            {loadingRanker ? '正在拉取多标的 1D/12H 结构坐标...' : '暂无雷达数据，点击右上角刷新'}
          </div>
        )}
      </section>
    </div>
  );
}
