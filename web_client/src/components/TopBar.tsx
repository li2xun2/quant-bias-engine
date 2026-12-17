import { useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import {
  Check,
  Command,
  KeyRound,
  Menu,
  RefreshCw,
  Server,
  Wifi,
  WifiOff,
} from 'lucide-react';
import type { ConnectionSettings, ViewId } from '@/types';
import { NAV_ITEMS } from './Sidebar';
import { cn } from '@/utils/format';

interface TopBarProps {
  activeView: ViewId;
  online: boolean;
  authError: boolean;
  latencyMs: number | null;
  syncing: boolean;
  lastSyncedAt: string;
  settings: ConnectionSettings;
  onUpdateSettings: (next: ConnectionSettings) => void;
  onSync: () => void;
  onOpenPalette: () => void;
  onOpenMobileMenu: () => void;
}

export function TopBar({
  activeView,
  online,
  authError,
  latencyMs,
  syncing,
  lastSyncedAt,
  settings,
  onUpdateSettings,
  onSync,
  onOpenPalette,
  onOpenMobileMenu,
}: TopBarProps) {
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [draftBase, setDraftBase] = useState(settings.apiBase);
  const [draftToken, setDraftToken] = useState(settings.token);

  const activeMeta = NAV_ITEMS.find((i) => i.id === activeView) ?? NAV_ITEMS[0];

  const handleOpenChange = (open: boolean) => {
    if (open) {
      setDraftBase(settings.apiBase);
      setDraftToken(settings.token);
    }
    setPopoverOpen(open);
  };

  const handleSaveConnection = (e: React.FormEvent) => {
    e.preventDefault();
    onUpdateSettings({
      ...settings,
      apiBase: draftBase.trim(),
      token: draftToken.trim(),
    });
    setPopoverOpen(false);
  };

  return (
    <header className="sticky top-0 z-30 h-14 apple-glass border-b border-white/[0.08] px-4 lg:px-6 flex items-center justify-between gap-3">
      {/* Left: Mobile Menu + View Title + Live Status */}
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="打开菜单"
          className="lg:hidden flex h-8 w-8 items-center justify-center rounded-lg bg-[#1C1C1E] border border-white/[0.08] text-[rgba(235,235,245,0.78)]"
        >
          <Menu className="h-4 w-4" strokeWidth={1.5} />
        </button>

        <div className="flex items-baseline gap-2 min-w-0">
          <h1 className="text-[15px] font-semibold tracking-[-0.015em] text-white truncate">
            {activeMeta.label}
          </h1>
          <span className="hidden sm:inline text-[12px] text-[rgba(235,235,245,0.38)]">
            {activeMeta.sub}
          </span>
        </div>

        <span className="hidden md:inline-block h-3.5 w-[1px] bg-white/[0.08]" />

        {/* Live Telemetry Indicator */}
        <div
          className={cn(
            'hidden sm:inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11.5px] font-medium border',
            settings.demoMode
              ? 'bg-[#0A84FF]/10 border-[#0A84FF]/25 text-[#0A84FF]'
              : authError
                ? 'bg-[#FF9F0A]/10 border-[#FF9F0A]/25 text-[#FF9F0A]'
                : online
                  ? 'bg-[#30D158]/10 border-[#30D158]/25 text-[#30D158]'
                  : 'bg-[#FF453A]/10 border-[#FF453A]/25 text-[#FF453A]',
          )}
        >
          {online || settings.demoMode ? (
            <Wifi className="h-3 w-3 shrink-0" strokeWidth={1.75} />
          ) : (
            <WifiOff className="h-3 w-3 shrink-0" strokeWidth={1.75} />
          )}
          <span className="font-mono tabular-nums">
            {settings.demoMode
              ? '演示模式 · 12ms'
              : authError
                ? '口令无效 (401)'
                : online
                  ? `实盘在线 · ${latencyMs ?? '--'}ms`
                  : '节点离线'}
          </span>
        </div>
      </div>

      {/* Right: ⌘K · Demo Switch · Token Popover · Sync */}
      <div className="flex items-center gap-2 shrink-0">
        {/* Command Palette Trigger */}
        <button
          type="button"
          onClick={onOpenPalette}
          className="hidden md:inline-flex items-center gap-2 h-8 rounded-[9px] bg-[#141416] border border-white/[0.08] px-2.5 text-[12px] text-[rgba(235,235,245,0.56)] hover:border-white/[0.15] hover:text-white transition-colors"
        >
          <Command className="h-3.5 w-3.5" strokeWidth={1.5} />
          <span>搜索标的或命令</span>
          <kbd className="rounded bg-[#2C2C2E] px-1.5 py-0.5 font-mono text-[10px] text-[rgba(235,235,245,0.75)]">
            ⌘K
          </kbd>
        </button>

        {/* Demo / Live Mode Toggle */}
        <button
          type="button"
          onClick={() =>
            onUpdateSettings({
              ...settings,
              demoMode: !settings.demoMode,
            })
          }
          title={settings.demoMode ? '切换回实盘网关数据' : '切换到内置演示数据'}
          className={cn(
            'inline-flex items-center gap-1.5 h-8 rounded-[9px] border px-2.5 text-[12px] font-medium transition-colors',
            settings.demoMode
              ? 'bg-[#0A84FF]/15 border-[#0A84FF]/35 text-[#0A84FF]'
              : 'bg-[#1C1C1E] border-white/[0.08] text-[rgba(235,235,245,0.72)] hover:text-white hover:border-white/[0.15]',
          )}
        >
          <span>{settings.demoMode ? 'Demo' : 'Live'}</span>
        </button>

        {/* Connection & Token Popover */}
        <Popover.Root open={popoverOpen} onOpenChange={handleOpenChange}>
          <Popover.Trigger asChild>
            <button
              type="button"
              className={cn(
                'inline-flex items-center gap-1.5 h-8 rounded-[9px] bg-[#1C1C1E] border px-2.5 text-[12px] font-medium transition-colors',
                authError
                  ? 'border-[#FF9F0A]/50 text-[#FF9F0A]'
                  : 'border-white/[0.08] text-[rgba(235,235,245,0.78)] hover:border-white/[0.16] hover:text-white',
              )}
            >
              <KeyRound className="h-3.5 w-3.5" strokeWidth={1.5} />
              <span className="hidden sm:inline">网关口令</span>
            </button>
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content
              align="end"
              sideOffset={8}
              className="z-50 w-[310px] rounded-2xl bg-[#1C1C1E] border border-white/[0.12] p-4 shadow-2xl"
            >
              <form onSubmit={handleSaveConnection} className="space-y-3.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-[13px] font-semibold text-white">
                    <Server className="h-3.5 w-3.5 text-[#0A84FF]" strokeWidth={1.5} />
                    <span>网关连接与口令</span>
                  </div>
                  <span className="font-mono text-[10.5px] text-[rgba(235,235,245,0.42)]">
                    X-Token
                  </span>
                </div>

                <div className="space-y-1.5">
                  <label className="block text-[11.5px] text-[rgba(235,235,245,0.62)]">
                    后端地址（留空默认同源 / 代理）
                  </label>
                  <input
                    type="text"
                    value={draftBase}
                    onChange={(e) => setDraftBase(e.target.value)}
                    placeholder="http://127.0.0.1:18081"
                    className="w-full h-9 rounded-[9px] bg-[#141416] border border-white/[0.08] px-3 font-mono text-[12px] text-white placeholder:text-[rgba(235,235,245,0.28)] focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="block text-[11.5px] text-[rgba(235,235,245,0.62)]">
                    访问口令 (`BIAS_PANEL_TOKEN`)
                  </label>
                  <input
                    type="password"
                    value={draftToken}
                    onChange={(e) => setDraftToken(e.target.value)}
                    placeholder="ChangeMe123!"
                    className="w-full h-9 rounded-[9px] bg-[#141416] border border-white/[0.08] px-3 font-mono text-[12px] text-white placeholder:text-[rgba(235,235,245,0.28)] focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>

                <div className="flex items-center justify-between pt-1">
                  <span className="text-[11px] text-[rgba(235,235,245,0.38)]">
                    仅保存在浏览器本地
                  </span>
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1.5 h-8 rounded-[9px] bg-[#0A84FF] px-3 text-[12px] font-medium text-white hover:bg-[#0A84FF]/90 transition-colors"
                  >
                    <Check className="h-3.5 w-3.5" strokeWidth={1.75} />
                    <span>保存并重连</span>
                  </button>
                </div>
              </form>
            </Popover.Content>
          </Popover.Portal>
        </Popover.Root>

        {/* Sync Trigger */}
        <button
          type="button"
          onClick={onSync}
          disabled={syncing}
          title={lastSyncedAt ? `上次同步：${lastSyncedAt}` : '立即同步'}
          className="inline-flex items-center gap-1.5 h-8 rounded-[9px] bg-[#1C1C1E] border border-white/[0.08] px-2.5 text-[12px] font-medium text-[rgba(235,235,245,0.82)] hover:border-white/[0.16] hover:text-white transition-colors disabled:opacity-60"
        >
          <RefreshCw
            className={cn('h-3.5 w-3.5', syncing && 'animate-spin text-[#0A84FF]')}
            strokeWidth={1.5}
          />
          <span className="hidden sm:inline">同步</span>
        </button>
      </div>
    </header>
  );
}
