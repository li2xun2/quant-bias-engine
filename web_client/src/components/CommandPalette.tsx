import { useEffect, useMemo, useState } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import {
  ArrowRight,
  BarChart3,
  CandlestickChart,
  LayoutDashboard,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  ToggleLeft,
} from 'lucide-react';
import type { ViewId } from '@/types';
import { cn, pairName, pairSymbol, SUPPORTED_PAIRS } from '@/utils/format';

interface PaletteAction {
  id: string;
  group: string;
  label: string;
  hint?: string;
  keywords: string;
  icon: typeof Search;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  demoMode: boolean;
  onSelectView: (view: ViewId) => void;
  onJumpToPair: (pair: string) => void;
  onRefreshAi: () => void;
  onToggleDemo: () => void;
  onSyncAll: () => void;
}

export function CommandPalette({
  open,
  onOpenChange,
  demoMode,
  onSelectView,
  onJumpToPair,
  onRefreshAi,
  onToggleDemo,
  onSyncAll,
}: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);

  const actions = useMemo<PaletteAction[]>(() => {
    const viewActions: PaletteAction[] = [
      {
        id: 'view-overview',
        group: '视图导航',
        label: '前往 总览 Overview',
        hint: '键 1',
        keywords: 'overview 总览 净值 持仓',
        icon: LayoutDashboard,
        run: () => onSelectView('overview'),
      },
      {
        id: 'view-terminal',
        group: '视图导航',
        label: '前往 看盘 Terminal',
        hint: '键 2',
        keywords: 'terminal 看盘 k线 chart tradingview',
        icon: CandlestickChart,
        run: () => onSelectView('terminal'),
      },
      {
        id: 'view-control',
        group: '视图导航',
        label: '前往 控盘 Control Matrix',
        hint: '键 3',
        keywords: 'control 控盘 bias 层数 方向 策略',
        icon: SlidersHorizontal,
        run: () => onSelectView('control'),
      },
      {
        id: 'view-analytics',
        group: '视图导航',
        label: '前往 复盘 Analytics & Ledger',
        hint: '键 4',
        keywords: 'analytics 复盘 账本 历史 净值曲线',
        icon: BarChart3,
        run: () => onSelectView('analytics'),
      },
      {
        id: 'view-copilot',
        group: '视图导航',
        label: '前往 研报与警报 AI & Alerts',
        hint: '键 5',
        keywords: 'copilot ai deepseek 研报 警报 邮件 alerts',
        icon: Sparkles,
        run: () => onSelectView('copilot'),
      },
    ];

    const pairActions: PaletteAction[] = SUPPORTED_PAIRS.map((pair) => {
      const sym = pairSymbol(pair);
      return {
        id: `pair-${sym}`,
        group: '快速看盘',
        label: `打开 ${sym} K 线看盘`,
        hint: pairName(pair),
        keywords: `${sym} ${pair} ${pairName(pair)} kline chart`,
        icon: CandlestickChart,
        run: () => onJumpToPair(pair),
      };
    });

    const quickActions: PaletteAction[] = [
      {
        id: 'act-ai',
        group: '快捷操作',
        label: '强制刷新 DeepSeek 多周期研报',
        hint: '?force=1',
        keywords: 'deepseek ai brief 刷新 研报',
        icon: Sparkles,
        run: () => {
          onSelectView('copilot');
          onRefreshAi();
        },
      },
      {
        id: 'act-sync',
        group: '快捷操作',
        label: '立即同步全部实盘数据与波浪',
        hint: 'Refresh',
        keywords: 'sync refresh 刷新 同步',
        icon: RefreshCw,
        run: onSyncAll,
      },
      {
        id: 'act-demo',
        group: '快捷操作',
        label: demoMode ? '切换回 Live 实盘网关模式' : '切换到 Demo 内置演示模式',
        hint: demoMode ? '当前 Demo' : '当前 Live',
        keywords: 'demo live 演示 实盘 模式',
        icon: ToggleLeft,
        run: onToggleDemo,
      },
    ];

    return [...pairActions, ...viewActions, ...quickActions];
  }, [demoMode, onJumpToPair, onRefreshAi, onSelectView, onSyncAll, onToggleDemo]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter(
      (a) =>
        a.label.toLowerCase().includes(q) ||
        a.keywords.toLowerCase().includes(q) ||
        a.group.toLowerCase().includes(q),
    );
  }, [actions, query]);

  useEffect(() => {
    setSelectedIndex(0);
  }, [query, open]);

  useEffect(() => {
    if (!open) setQuery('');
  }, [open]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIndex((i) => (filtered.length ? (i + 1) % filtered.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIndex((i) =>
        filtered.length ? (i - 1 + filtered.length) % filtered.length : 0,
      );
    } else if (e.key === 'Enter' && filtered[selectedIndex]) {
      e.preventDefault();
      filtered[selectedIndex].run();
      onOpenChange(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm" />
        <Dialog.Content
          onKeyDown={handleKeyDown}
          className="fixed left-1/2 top-[16vh] z-50 w-[92vw] max-w-[540px] -translate-x-1/2 rounded-2xl bg-[#1C1C1E] border border-white/[0.12] shadow-2xl overflow-hidden focus:outline-none"
        >
          <Dialog.Title className="sr-only">命令面板</Dialog.Title>
          <Dialog.Description className="sr-only">
            搜索交易标的、切换视图或执行快捷操作
          </Dialog.Description>

          {/* Search Input */}
          <div className="flex items-center gap-2.5 px-4 h-12 border-b border-white/[0.08]">
            <Search className="h-4 w-4 text-[rgba(235,235,245,0.46)] shrink-0" strokeWidth={1.6} />
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="输入标的（如 BTC、XAU）、视图或快捷指令..."
              className="flex-1 bg-transparent text-[13.5px] text-white placeholder:text-[rgba(235,235,245,0.34)] focus:outline-none"
            />
            <kbd className="rounded bg-[#2C2C2E] px-1.5 py-0.5 font-mono text-[10.5px] text-[rgba(235,235,245,0.62)]">
              ESC
            </kbd>
          </div>

          {/* Results */}
          <div className="max-h-[340px] overflow-y-auto p-2 space-y-1">
            {filtered.length === 0 ? (
              <div className="py-10 text-center text-[13px] text-[rgba(235,235,245,0.42)]">
                未找到匹配的标的或命令
              </div>
            ) : (
              filtered.map((item, idx) => {
                const Icon = item.icon;
                const active = idx === selectedIndex;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onMouseEnter={() => setSelectedIndex(idx)}
                    onClick={() => {
                      item.run();
                      onOpenChange(false);
                    }}
                    className={cn(
                      'flex w-full items-center justify-between rounded-[10px] px-3 py-2 text-left transition-colors',
                      active
                        ? 'bg-[#2C2C2E] text-white'
                        : 'text-[rgba(235,235,245,0.72)] hover:bg-white/[0.04]',
                    )}
                  >
                    <span className="flex items-center gap-2.5 min-w-0">
                      <Icon
                        className={cn(
                          'h-4 w-4 shrink-0',
                          active ? 'text-[#0A84FF]' : 'text-[rgba(235,235,245,0.42)]',
                        )}
                        strokeWidth={1.5}
                      />
                      <span className="truncate text-[13px] font-medium">{item.label}</span>
                      <span className="text-[11px] text-[rgba(235,235,245,0.34)]">
                        {item.group}
                      </span>
                    </span>
                    <span className="flex items-center gap-2 shrink-0">
                      {item.hint && (
                        <span className="font-mono text-[11px] text-[rgba(235,235,245,0.42)]">
                          {item.hint}
                        </span>
                      )}
                      {active && (
                        <ArrowRight className="h-3.5 w-3.5 text-[#0A84FF]" strokeWidth={1.75} />
                      )}
                    </span>
                  </button>
                );
              })
            )}
          </div>

          <div className="flex items-center justify-between border-t border-white/[0.06] bg-[#141416] px-4 py-2 text-[11px] text-[rgba(235,235,245,0.42)]">
            <span>使用 ↑ ↓ 选择，Enter 确认执行</span>
            <span className="font-mono">Quant Bias Command</span>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
