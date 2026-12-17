import { motion } from 'framer-motion';
import {
  Activity,
  BarChart3,
  CandlestickChart,
  Command,
  LayoutDashboard,
  SlidersHorizontal,
  Sparkles,
  X,
} from 'lucide-react';
import type { ViewId } from '@/types';
import { cn } from '@/utils/format';

interface NavItem {
  id: ViewId;
  label: string;
  sub: string;
  icon: typeof LayoutDashboard;
  shortcut: string;
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: '总览', sub: 'Overview', icon: LayoutDashboard, shortcut: '1' },
  { id: 'terminal', label: '看盘', sub: 'Terminal', icon: CandlestickChart, shortcut: '2' },
  { id: 'control', label: '控盘', sub: 'Matrix', icon: SlidersHorizontal, shortcut: '3' },
  { id: 'analytics', label: '复盘', sub: 'Analytics', icon: BarChart3, shortcut: '4' },
  { id: 'copilot', label: '研报与警报', sub: 'AI & Alerts', icon: Sparkles, shortcut: '5' },
];

interface SidebarProps {
  activeView: ViewId;
  onSelect: (view: ViewId) => void;
  openTradeCount: number;
  online: boolean;
  demoMode: boolean;
  runmode: string;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onOpenPalette: () => void;
}

function SidebarContent({
  activeView,
  onSelect,
  openTradeCount,
  online,
  demoMode,
  runmode,
  onCloseMobile,
  onOpenPalette,
  layoutPrefix,
}: Omit<SidebarProps, 'mobileOpen'> & { layoutPrefix: string }) {
  return (
    <div className="flex h-full flex-col justify-between bg-[#111113] border-r border-white/[0.08] select-none">
      <div>
        {/* Brand Header */}
        <div className="flex h-14 items-center justify-between px-4 border-b border-white/[0.06]">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#1C1C1E] border border-white/[0.1] text-white">
              <Activity className="h-3.5 w-3.5 text-[#0A84FF]" strokeWidth={1.75} />
            </div>
            <div className="leading-tight">
              <div className="text-[13.5px] font-semibold tracking-[-0.01em] text-white">
                Quant Bias
              </div>
              <div className="text-[10.5px] font-mono text-[rgba(235,235,245,0.42)]">
                Desktop Cockpit
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="关闭侧边栏"
            className="lg:hidden flex h-7 w-7 items-center justify-center rounded-md text-[rgba(235,235,245,0.62)] hover:bg-white/[0.06] hover:text-white"
          >
            <X className="h-4 w-4" strokeWidth={1.5} />
          </button>
        </div>

        {/* Navigation List */}
        <nav className="p-2.5 space-y-0.5" aria-label="主导航">
          <div className="px-2.5 pt-2 pb-1.5 text-[10.5px] font-medium uppercase tracking-[0.06em] text-[rgba(235,235,245,0.34)]">
            工作区
          </div>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onSelect(item.id);
                  onCloseMobile();
                }}
                className={cn(
                  'relative flex w-full items-center justify-between rounded-[9px] px-2.5 py-2 text-left transition-colors duration-150',
                  isActive
                    ? 'text-white'
                    : 'text-[rgba(235,235,245,0.62)] hover:text-white hover:bg-white/[0.04]',
                )}
              >
                {isActive && (
                  <motion.span
                    layoutId={`${layoutPrefix}-nav-active`}
                    transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                    className="absolute inset-0 rounded-[9px] bg-[#1C1C1E] border border-white/[0.08]"
                  />
                )}
                {isActive && (
                  <motion.span
                    layoutId={`${layoutPrefix}-nav-pill`}
                    transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                    className="absolute left-0 top-2 bottom-2 w-[2.5px] rounded-r-full bg-[#0A84FF]"
                  />
                )}
                <span className="relative z-10 flex items-center gap-2.5 min-w-0">
                  <Icon
                    className={cn(
                      'h-4 w-4 shrink-0',
                      isActive ? 'text-[#0A84FF]' : 'text-[rgba(235,235,245,0.46)]',
                    )}
                    strokeWidth={1.5}
                  />
                  <span className="truncate text-[13px] font-medium">{item.label}</span>
                  <span className="hidden xl:inline text-[11px] text-[rgba(235,235,245,0.34)]">
                    {item.sub}
                  </span>
                </span>
                <span className="relative z-10 flex items-center gap-1.5">
                  {item.id === 'overview' && openTradeCount > 0 && (
                    <span className="rounded-full bg-[#0A84FF]/15 px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-[#0A84FF] tabular-nums">
                      {openTradeCount}
                    </span>
                  )}
                  <span className="hidden lg:inline font-mono text-[10px] text-[rgba(235,235,245,0.28)]">
                    {item.shortcut}
                  </span>
                </span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Bottom Engine Status Footer */}
      <div className="p-3 border-t border-white/[0.06] space-y-2.5">
        <button
          type="button"
          onClick={() => {
            onOpenPalette();
            onCloseMobile();
          }}
          className="flex w-full items-center justify-between rounded-[9px] bg-[#141416] border border-white/[0.08] px-2.5 py-2 text-[12px] text-[rgba(235,235,245,0.62)] hover:border-white/[0.14] hover:text-white transition-colors"
        >
          <span className="flex items-center gap-2">
            <Command className="h-3.5 w-3.5 text-[rgba(235,235,245,0.44)]" strokeWidth={1.5} />
            <span>命令面板</span>
          </span>
          <kbd className="rounded bg-[#2C2C2E] px-1.5 py-0.5 font-mono text-[10px] text-[rgba(235,235,245,0.75)]">
            ⌘K
          </kbd>
        </button>

        <div className="flex items-center justify-between rounded-[9px] bg-[#141416] px-2.5 py-2 border border-white/[0.06]">
          <div className="flex items-center gap-2 min-w-0">
            <span
              className={cn(
                'h-2 w-2 shrink-0 rounded-full',
                demoMode
                  ? 'bg-[#0A84FF]'
                  : online
                    ? 'bg-[#30D158]'
                    : 'bg-[#FF453A]',
              )}
            />
            <span className="truncate font-mono text-[11px] font-medium text-[rgba(235,235,245,0.78)]">
              V40a · {demoMode ? 'DEMO' : online ? runmode.toUpperCase() : 'OFFLINE'}
            </span>
          </div>
          <span className="font-mono text-[10px] text-[rgba(235,235,245,0.34)]">Gate</span>
        </div>
      </div>
    </div>
  );
}

export function Sidebar(props: SidebarProps) {
  return (
    <>
      {/* Desktop Rail */}
      <aside className="hidden lg:block w-[228px] shrink-0 h-screen sticky top-0">
        <SidebarContent {...props} layoutPrefix="desktop" />
      </aside>

      {/* Mobile Drawer Overlay */}
      {props.mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm"
            onClick={props.onCloseMobile}
          />
          <aside className="relative z-10 w-[248px] max-w-[82vw] h-full">
            <SidebarContent {...props} layoutPrefix="mobile" />
          </aside>
        </div>
      )}

      {/* Mobile Bottom Tab Bar */}
      <nav
        aria-label="移动端导航"
        className="lg:hidden fixed bottom-0 left-0 right-0 z-30 apple-glass border-t border-white/[0.08] px-1.5 pb-[env(safe-area-inset-bottom)]"
      >
        <div className="grid grid-cols-5 h-14">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = props.activeView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => props.onSelect(item.id)}
                className={cn(
                  'flex flex-col items-center justify-center gap-0.5 text-[10.5px] font-medium transition-colors',
                  isActive ? 'text-[#0A84FF]' : 'text-[rgba(235,235,245,0.5)]',
                )}
              >
                <Icon className="h-4 w-4" strokeWidth={1.6} />
                <span className="truncate max-w-full px-0.5">
                  {item.id === 'copilot' ? '研报' : item.label}
                </span>
              </button>
            );
          })}
        </div>
      </nav>
    </>
  );
}
