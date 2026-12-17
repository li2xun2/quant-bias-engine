import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowDownUp, CandlestickChart, Filter } from 'lucide-react';
import type { HistoryResponse } from '@/types';
import {
  cn,
  formatEntryTag,
  formatExitReason,
  formatPct,
  formatPrice,
  formatUsdt,
  pairSymbol,
  SUPPORTED_PAIRS,
} from '@/utils/format';
import { EquityCurveChart } from '@/components/EquityCurveChart';

interface AnalyticsViewProps {
  history: HistoryResponse | null;
  onJumpToPair: (pair: string) => void;
}

type DirectionFilter = 'ALL' | 'LONG' | 'SHORT';
type OutcomeFilter = 'ALL' | 'WIN' | 'LOSS';
type SortField = 'time' | 'pnl';

export function AnalyticsView({ history, onJumpToPair }: AnalyticsViewProps) {
  const [symbolFilter, setSymbolFilter] = useState<string>('ALL');
  const [dirFilter, setDirFilter] = useState<DirectionFilter>('ALL');
  const [outcomeFilter, setOutcomeFilter] = useState<OutcomeFilter>('ALL');
  const [sortField, setSortField] = useState<SortField>('time');
  const [sortAsc, setSortAsc] = useState(false);

  const trades = history?.trades ?? [];
  const stats = history?.stats;
  const curve = history?.equity_curve ?? [];

  const bestTrade = useMemo(() => {
    if (!trades.length) return null;
    return trades.reduce((best, cur) => (cur.profit_abs > best.profit_abs ? cur : best), trades[0]);
  }, [trades]);

  const worstTrade = useMemo(() => {
    if (!trades.length) return null;
    return trades.reduce(
      (worst, cur) => (cur.profit_abs < worst.profit_abs ? cur : worst),
      trades[0],
    );
  }, [trades]);

  const pairBarData = useMemo(() => {
    const map = stats?.pair_pnl ?? {};
    return Object.entries(map)
      .map(([symbol, pnl]) => ({ symbol, pnl: Number(pnl.toFixed(2)) }))
      .sort((a, b) => b.pnl - a.pnl);
  }, [stats]);

  const filteredTrades = useMemo(() => {
    const list = trades.filter((t) => {
      if (symbolFilter !== 'ALL' && t.symbol !== symbolFilter) return false;
      if (dirFilter === 'LONG' && t.is_short) return false;
      if (dirFilter === 'SHORT' && !t.is_short) return false;
      if (outcomeFilter === 'WIN' && t.profit_abs <= 0) return false;
      if (outcomeFilter === 'LOSS' && t.profit_abs > 0) return false;
      return true;
    });

    const sorted = [...list].sort((a, b) => {
      if (sortField === 'pnl') {
        return sortAsc ? a.profit_abs - b.profit_abs : b.profit_abs - a.profit_abs;
      }
      return sortAsc ? a.trade_id - b.trade_id : b.trade_id - a.trade_id;
    });

    return sorted;
  }, [trades, symbolFilter, dirFilter, outcomeFilter, sortField, sortAsc]);

  const toggleSort = (field: SortField) => {
    if (sortField === field) {
      setSortAsc((v) => !v);
    } else {
      setSortField(field);
      setSortAsc(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* KPI Summary Bar */}
      <section className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4">
          <div className="text-[11.5px] text-[rgba(235,235,245,0.48)]">累计平仓笔数</div>
          <div className="mt-1.5 font-mono text-[22px] font-semibold text-white tabular-nums">
            {stats?.total_trades ?? 0}
          </div>
          <div className="mt-1 font-mono text-[11px] text-[rgba(235,235,245,0.44)] tabular-nums">
            胜 {stats?.wins ?? 0} / 负 {stats?.losses ?? 0}
          </div>
        </div>

        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4">
          <div className="text-[11.5px] text-[rgba(235,235,245,0.48)]">历史胜率</div>
          <div className="mt-1.5 font-mono text-[22px] font-semibold text-[#30D158] tabular-nums">
            {(stats?.win_rate ?? 0).toFixed(1)}%
          </div>
          <div className="mt-1 text-[11px] text-[rgba(235,235,245,0.44)]">已平仓统计</div>
        </div>

        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4">
          <div className="text-[11.5px] text-[rgba(235,235,245,0.48)]">盈亏比 (PF)</div>
          <div className="mt-1.5 font-mono text-[22px] font-semibold text-[#0A84FF] tabular-nums">
            {(stats?.profit_factor ?? 0).toFixed(2)}
          </div>
          <div className="mt-1 text-[11px] text-[rgba(235,235,245,0.44)]">总盈利 / 总亏损</div>
        </div>

        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4">
          <div className="text-[11.5px] text-[rgba(235,235,245,0.48)]">累计已实现净盈亏</div>
          <div
            className={cn(
              'mt-1.5 font-mono text-[22px] font-semibold tabular-nums',
              (stats?.total_realized ?? 0) >= 0 ? 'text-[#30D158]' : 'text-[#FF453A]',
            )}
          >
            {formatUsdt(stats?.total_realized ?? 0, true)} U
          </div>
          <div className="mt-1 font-mono text-[11px] text-[rgba(235,235,245,0.44)] tabular-nums">
            基准 {stats?.starting_capital ?? 100} U
          </div>
        </div>

        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4">
          <div className="text-[11.5px] text-[rgba(235,235,245,0.48)]">最佳单笔</div>
          <div className="mt-1.5 font-mono text-[20px] font-semibold text-[#30D158] tabular-nums">
            {bestTrade ? `${formatUsdt(bestTrade.profit_abs, true)} U` : '--'}
          </div>
          <div className="mt-1 font-mono text-[11px] text-[rgba(235,235,245,0.44)]">
            {bestTrade ? `${bestTrade.symbol} #${bestTrade.trade_id}` : '暂无记录'}
          </div>
        </div>

        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4">
          <div className="text-[11.5px] text-[rgba(235,235,245,0.48)]">最大单笔回撤</div>
          <div className="mt-1.5 font-mono text-[20px] font-semibold text-[#FF453A] tabular-nums">
            {worstTrade ? `${formatUsdt(worstTrade.profit_abs, true)} U` : '--'}
          </div>
          <div className="mt-1 font-mono text-[11px] text-[rgba(235,235,245,0.44)]">
            {worstTrade ? `${worstTrade.symbol} #${worstTrade.trade_id}` : '暂无记录'}
          </div>
        </div>
      </section>

      {/* Dual Charts Row */}
      <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Left: Cumulative Equity Curve */}
        <div className="xl:col-span-7 rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-[14px] font-semibold text-white">累计净值曲线</h2>
              <p className="text-[11.5px] text-[rgba(235,235,245,0.46)] mt-0.5">
                以 {stats?.starting_capital ?? 100} USDT 基准起算的已实现净值演变
              </p>
            </div>
            <span className="font-mono text-[11.5px] text-[rgba(235,235,245,0.52)]">
              TradingView Area
            </span>
          </div>
          <div className="rounded-xl overflow-hidden border border-white/[0.06] bg-[#141416]">
            <EquityCurveChart data={curve} height={240} />
          </div>
        </div>

        {/* Right: Per-Pair PnL Horizontal Bar Chart */}
        <div className="xl:col-span-5 rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-5 flex flex-col justify-between space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-[14px] font-semibold text-white">分标的盈亏归因</h2>
              <p className="text-[11.5px] text-[rgba(235,235,245,0.46)] mt-0.5">
                各永续合约累计已实现盈亏分布 (USDT)
              </p>
            </div>
          </div>

          <div className="h-[240px] w-full rounded-xl bg-[#141416] border border-white/[0.06] p-3">
            {pairBarData.length === 0 ? (
              <div className="flex h-full items-center justify-center text-[12px] text-[rgba(235,235,245,0.42)]">
                暂无分标的统计数据
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={pairBarData}
                  layout="vertical"
                  margin={{ top: 6, right: 20, left: 6, bottom: 6 }}
                >
                  <CartesianGrid
                    strokeDasharray="3 3"
                    horizontal={false}
                    stroke="rgba(255,255,255,0.06)"
                  />
                  <XAxis
                    type="number"
                    tick={{ fill: 'rgba(235,235,245,0.5)', fontSize: 11 }}
                    axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
                    tickLine={false}
                  />
                  <YAxis
                    type="category"
                    dataKey="symbol"
                    width={48}
                    tick={{ fill: '#FFFFFF', fontSize: 11.5, fontFamily: 'SF Mono, monospace' }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <ReferenceLine x={0} stroke="rgba(255,255,255,0.18)" />
                  <Tooltip
                    cursor={{ fill: 'rgba(255,255,255,0.04)' }}
                    contentStyle={{
                      backgroundColor: '#1C1C1E',
                      border: '1px solid rgba(255,255,255,0.12)',
                      borderRadius: '10px',
                      fontSize: '12px',
                      color: '#FFFFFF',
                    }}
                    formatter={(value: number) => [`${formatUsdt(value, true)} USDT`, '累计盈亏']}
                  />
                  <Bar dataKey="pnl" radius={[4, 4, 4, 4]} barSize={20}>
                    {pairBarData.map((entry) => (
                      <Cell
                        key={entry.symbol}
                        fill={entry.pnl >= 0 ? '#30D158' : '#FF453A'}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </section>

      {/* Filterable & Sortable Historical Orders Ledger */}
      <section className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 border-b border-white/[0.06]">
          <div className="flex items-center gap-2">
            <h2 className="text-[14.5px] font-semibold text-white">历史成交账本</h2>
            <span className="rounded-full bg-[#141416] border border-white/[0.08] px-2 py-0.5 font-mono text-[11px] text-[rgba(235,235,245,0.68)] tabular-nums">
              {filteredTrades.length} / {trades.length}
            </span>
          </div>

          {/* Filters */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5 rounded-lg bg-[#141416] border border-white/[0.08] px-2.5 h-8 text-[12px]">
              <Filter className="h-3.5 w-3.5 text-[rgba(235,235,245,0.45)]" strokeWidth={1.5} />
              <select
                aria-label="按标的筛选"
                value={symbolFilter}
                onChange={(e) => setSymbolFilter(e.target.value)}
                className="bg-transparent text-white focus:outline-none cursor-pointer"
              >
                <option value="ALL" className="bg-[#1C1C1E]">全部标的</option>
                {SUPPORTED_PAIRS.map((p) => {
                  const s = pairSymbol(p);
                  return (
                    <option key={s} value={s} className="bg-[#1C1C1E]">
                      {s}
                    </option>
                  );
                })}
              </select>
            </div>

            <select
              aria-label="按方向筛选"
              value={dirFilter}
              onChange={(e) => setDirFilter(e.target.value as DirectionFilter)}
              className="h-8 rounded-lg bg-[#141416] border border-white/[0.08] px-2.5 text-[12px] text-white focus:outline-none cursor-pointer"
            >
              <option value="ALL" className="bg-[#1C1C1E]">全部方向</option>
              <option value="LONG" className="bg-[#1C1C1E]">仅做多</option>
              <option value="SHORT" className="bg-[#1C1C1E]">仅做空</option>
            </select>

            <select
              aria-label="按盈亏筛选"
              value={outcomeFilter}
              onChange={(e) => setOutcomeFilter(e.target.value as OutcomeFilter)}
              className="h-8 rounded-lg bg-[#141416] border border-white/[0.08] px-2.5 text-[12px] text-white focus:outline-none cursor-pointer"
            >
              <option value="ALL" className="bg-[#1C1C1E]">全部结果</option>
              <option value="WIN" className="bg-[#1C1C1E]">仅盈利</option>
              <option value="LOSS" className="bg-[#1C1C1E]">仅亏损</option>
            </select>

            <button
              type="button"
              onClick={() => toggleSort('pnl')}
              className={cn(
                'inline-flex items-center gap-1 h-8 rounded-lg border px-2.5 text-[12px] font-medium transition-colors',
                sortField === 'pnl'
                  ? 'bg-[#0A84FF]/15 border-[#0A84FF]/35 text-[#0A84FF]'
                  : 'bg-[#141416] border-white/[0.08] text-[rgba(235,235,245,0.72)] hover:text-white',
              )}
            >
              <ArrowDownUp className="h-3.5 w-3.5" strokeWidth={1.5} />
              <span>按盈亏排序</span>
            </button>

            <button
              type="button"
              onClick={() => toggleSort('time')}
              className={cn(
                'inline-flex items-center gap-1 h-8 rounded-lg border px-2.5 text-[12px] font-medium transition-colors',
                sortField === 'time'
                  ? 'bg-[#0A84FF]/15 border-[#0A84FF]/35 text-[#0A84FF]'
                  : 'bg-[#141416] border-white/[0.08] text-[rgba(235,235,245,0.72)] hover:text-white',
              )}
            >
              <ArrowDownUp className="h-3.5 w-3.5" strokeWidth={1.5} />
              <span>按时间排序</span>
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-white/[0.06] bg-[#141416] text-[11px] font-medium text-[rgba(235,235,245,0.48)]">
                <th className="py-3 px-4">单号</th>
                <th className="py-3 px-4">标的 / 方向</th>
                <th className="py-3 px-4">开仓 → 平仓价</th>
                <th className="py-3 px-4">入场信号</th>
                <th className="py-3 px-4">已实现盈亏</th>
                <th className="py-3 px-4">出场原因</th>
                <th className="py-3 px-4">平仓时间 (UTC)</th>
                <th className="py-3 px-4 text-right">复盘</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] text-[12.5px]">
              {filteredTrades.length === 0 ? (
                <tr>
                  <td
                    colSpan={8}
                    className="py-12 text-center text-[rgba(235,235,245,0.44)]"
                  >
                    当前筛选条件下暂无历史平仓订单
                  </td>
                </tr>
              ) : (
                filteredTrades.map((t) => {
                  const isPos = t.profit_abs >= 0;
                  return (
                    <tr
                      key={t.trade_id}
                      onClick={() => onJumpToPair(t.pair)}
                      className="hover:bg-white/[0.03] cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-4 font-mono text-[rgba(235,235,245,0.5)] tabular-nums">
                        #{t.trade_id}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className="font-mono font-semibold text-white">{t.symbol}</span>
                        <span
                          className={cn(
                            'ml-2 rounded px-1.5 py-0.5 text-[10.5px] font-medium',
                            t.is_short
                              ? 'bg-[#FF453A]/15 text-[#FF453A]'
                              : 'bg-[#30D158]/15 text-[#30D158]',
                          )}
                        >
                          {t.is_short ? '做空' : '做多'}
                        </span>
                      </td>
                      <td className="py-3 px-4 font-mono tabular-nums text-[rgba(235,235,245,0.85)] whitespace-nowrap">
                        {formatPrice(t.open_rate)} → {formatPrice(t.close_rate)}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className="rounded bg-[#141416] border border-white/[0.06] px-2 py-0.5 text-[11px] text-[rgba(235,235,245,0.72)]">
                          {formatEntryTag(t.enter_tag)}
                        </span>
                      </td>
                      <td
                        className={cn(
                          'py-3 px-4 font-mono font-semibold tabular-nums whitespace-nowrap',
                          isPos ? 'text-[#30D158]' : 'text-[#FF453A]',
                        )}
                      >
                        {formatUsdt(t.profit_abs, true)} U{' '}
                        <span className="font-normal opacity-80">({formatPct(t.profit_pct)})</span>
                      </td>
                      <td className="py-3 px-4 text-[rgba(235,235,245,0.76)] whitespace-nowrap">
                        {formatExitReason(t.exit_reason)}
                      </td>
                      <td className="py-3 px-4 font-mono text-[11.5px] text-[rgba(235,235,245,0.48)] tabular-nums whitespace-nowrap">
                        {t.close_date}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <span className="inline-flex items-center gap-1 text-[11.5px] text-[#0A84FF]">
                          <CandlestickChart className="h-3.5 w-3.5" strokeWidth={1.6} />
                          <span>看图</span>
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
