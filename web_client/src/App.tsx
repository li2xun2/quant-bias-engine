import { useCallback, useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import type {
  AiBriefResponse,
  BiasConfigMap,
  ConnectionSettings,
  HistoryResponse,
  LivePortfolioResponse,
  OpenTrade,
  PairBiasConfig,
  PriceAlertRule,
  ToastItem,
  ViewId,
  WavesMap,
} from '@/types';
import {
  fetchAiBrief,
  fetchAlerts,
  fetchBias,
  fetchHistory,
  fetchPortfolio,
  fetchWaves,
  forceExitTrade,
  loadConnectionSettings,
  saveAlerts,
  saveConnectionSettings,
  saveGlobalCap,
  savePairBias,
  sendTestAlertEmail,
} from '@/services/api';
import { pairSymbol } from '@/utils/format';
import { Sidebar } from '@/components/Sidebar';
import { TopBar } from '@/components/TopBar';
import { CommandPalette } from '@/components/CommandPalette';
import { ForceExitModal } from '@/components/ForceExitModal';
import { ToastHost } from '@/components/ToastHost';
import { OverviewView } from '@/views/OverviewView';
import { TerminalView } from '@/views/TerminalView';
import { ControlMatrixView } from '@/views/ControlMatrixView';
import { AnalyticsView } from '@/views/AnalyticsView';
import { CopilotAlertsView } from '@/views/CopilotAlertsView';

export function App() {
  const [activeView, setActiveView] = useState<ViewId>('overview');
  const [selectedPair, setSelectedPair] = useState<string>('BTC/USDT:USDT');
  const [settings, setSettings] = useState<ConnectionSettings>(() => loadConnectionSettings());

  const [portfolio, setPortfolio] = useState<LivePortfolioResponse | null>(null);
  const [bias, setBias] = useState<BiasConfigMap>({});
  const [waves, setWaves] = useState<WavesMap>({});
  const [history, setHistory] = useState<HistoryResponse | null>(null);
  const [aiBrief, setAiBrief] = useState<AiBriefResponse | null>(null);
  const [alerts, setAlerts] = useState<PriceAlertRule[]>([]);

  const [online, setOnline] = useState(false);
  const [authError, setAuthError] = useState(false);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState('');

  const [paletteOpen, setPaletteOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [exitModalTrade, setExitModalTrade] = useState<OpenTrade | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const toastIdRef = useRef(1);

  const pushToast = useCallback(
    (message: string, tone: ToastItem['tone'] = 'neutral') => {
      const id = toastIdRef.current++;
      setToasts((prev) => [...prev.slice(-3), { id, message, tone }]);
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, 2800);
    },
    [],
  );

  const handleUpdateSettings = useCallback(
    (next: ConnectionSettings) => {
      saveConnectionSettings(next);
      setSettings(next);
      pushToast(next.demoMode ? '已切换至内置演示模式' : '已保存网关连接设置', 'neutral');
    },
    [pushToast],
  );

  const syncAll = useCallback(
    async (forceWaves = false, showToast = false) => {
      setSyncing(true);
      try {
        const [pfRes, biasRes, histRes, alertsRes] = await Promise.allSettled([
          fetchPortfolio(settings),
          fetchBias(settings),
          fetchHistory(settings),
          fetchAlerts(settings),
        ]);

        let gotAuthErr = false;

        if (pfRes.status === 'fulfilled') {
          setPortfolio(pfRes.value.data);
          setLatencyMs(pfRes.value.latencyMs);
          setOnline(Boolean(pfRes.value.data.ok && pfRes.value.data.state === 'running'));
        } else {
          if (pfRes.reason instanceof Error && pfRes.reason.message === 'AUTH_401') {
            gotAuthErr = true;
          }
          setOnline(false);
        }

        if (biasRes.status === 'fulfilled') {
          setBias(biasRes.value);
        } else if (biasRes.reason instanceof Error && biasRes.reason.message === 'AUTH_401') {
          gotAuthErr = true;
        }

        if (histRes.status === 'fulfilled') {
          setHistory(histRes.value);
        }

        if (alertsRes.status === 'fulfilled') {
          setAlerts(alertsRes.value);
        }

        setAuthError(gotAuthErr);
        setLastSyncedAt(new Date().toTimeString().slice(0, 8));

        // Fetch 1D waves asynchronously so portfolio paints immediately
        fetchWaves(settings, forceWaves)
          .then((w) => setWaves(w))
          .catch(() => {});

        if (showToast) {
          pushToast(gotAuthErr ? '口令校验失败 (401)，请检查网关口令' : '全部实盘数据已同步', gotAuthErr ? 'danger' : 'success');
        }
      } finally {
        setSyncing(false);
      }
    },
    [settings, pushToast],
  );

  const handleRefreshAi = useCallback(
    async (force = false) => {
      setAiLoading(true);
      try {
        const res = await fetchAiBrief(settings, force);
        setAiBrief(res);
        if (res.ok) {
          pushToast('DeepSeek 多周期研报已更新', 'success');
        } else {
          pushToast(res.error || '研报获取失败', 'danger');
        }
      } catch (e) {
        const msg = e instanceof Error ? e.message : '请求失败';
        setAiBrief({ ok: false, error: msg });
        pushToast(`研报获取失败：${msg}`, 'danger');
      } finally {
        setAiLoading(false);
      }
    },
    [settings, pushToast],
  );

  // Initial sync & 15s polling
  useEffect(() => {
    void syncAll(false, false);
    const timer = window.setInterval(() => {
      void syncAll(false, false);
    }, 15000);
    return () => window.clearInterval(timer);
  }, [syncAll]);

  // Auto-load AI brief once when entering Copilot view (cached 10m on server)
  useEffect(() => {
    if (activeView === 'copilot' && !aiBrief && !aiLoading) {
      void handleRefreshAi(false);
    }
  }, [activeView, aiBrief, aiLoading, handleRefreshAi]);

  // Reset AI brief cache when switching demo/live mode
  useEffect(() => {
    setAiBrief(null);
  }, [settings.demoMode, settings.apiBase]);

  // Global keyboard shortcuts: Cmd/Ctrl+K & 1-5 view switching
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
        return;
      }
      const target = e.target as HTMLElement | null;
      const inInput =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable);
      if (inInput || e.metaKey || e.ctrlKey || e.altKey) return;

      const viewMap: Record<string, ViewId> = {
        '1': 'overview',
        '2': 'terminal',
        '3': 'control',
        '4': 'analytics',
        '5': 'copilot',
      };
      if (viewMap[e.key]) {
        setActiveView(viewMap[e.key]);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleJumpToPair = useCallback((pair: string) => {
    setSelectedPair(pair);
    setActiveView('terminal');
  }, []);

  const handleSaveGlobalCap = useCallback(
    async (maxLayers: number) => {
      try {
        const updated = await saveGlobalCap(settings, maxLayers);
        setBias(updated);
        pushToast(`全局总层数上限已设为 ${maxLayers.toFixed(1)} 层`, 'success');
      } catch (e) {
        pushToast(`修改失败：${e instanceof Error ? e.message : '未知错误'}`, 'danger');
      }
    },
    [settings, pushToast],
  );

  const handleSavePairBias = useCallback(
    async (pair: string, next: PairBiasConfig) => {
      try {
        const updated = await savePairBias(settings, pair, next);
        setBias(updated);
        pushToast(`${pairSymbol(pair)} 策略参数已保存生效`, 'success');
      } catch (e) {
        pushToast(`保存失败：${e instanceof Error ? e.message : '未知错误'}`, 'danger');
      }
    },
    [settings, pushToast],
  );

  const handleConfirmForceExit = useCallback(
    async (tradeId: number) => {
      try {
        const res = await forceExitTrade(settings, tradeId);
        if (res.ok) {
          pushToast(`单号 #${tradeId} 市价平仓指令已提交`, 'success');
          await syncAll(false, false);
        } else {
          pushToast(res.error || '市价平仓失败', 'danger');
        }
      } catch (e) {
        pushToast(`平仓失败：${e instanceof Error ? e.message : '未知错误'}`, 'danger');
      }
    },
    [settings, pushToast, syncAll],
  );

  const handleSaveAlerts = useCallback(
    async (rules: PriceAlertRule[]) => {
      try {
        const saved = await saveAlerts(settings, rules);
        setAlerts(saved);
        pushToast('价格警报规则已更新', 'success');
      } catch (e) {
        pushToast(`警报更新失败：${e instanceof Error ? e.message : '未知错误'}`, 'danger');
      }
    },
    [settings, pushToast],
  );

  const handleSendTestEmail = useCallback(async () => {
    try {
      const res = await sendTestAlertEmail(settings);
      if (res.ok) {
        pushToast(
          settings.demoMode ? '演示模式：已模拟发送测试邮件' : '测试邮件已发送至您的 QQ 邮箱',
          'success',
        );
      } else {
        pushToast(res.error || '邮件发送失败，请检查后端 SMTP 配置', 'danger');
      }
    } catch (e) {
      pushToast(`邮件发送失败：${e instanceof Error ? e.message : '未知错误'}`, 'danger');
    }
  }, [settings, pushToast]);

  return (
    <div className="min-h-screen bg-[#09090B] text-white flex">
      <Sidebar
        activeView={activeView}
        onSelect={setActiveView}
        openTradeCount={portfolio?.open_trades.length ?? 0}
        online={online}
        demoMode={settings.demoMode}
        runmode={portfolio?.runmode ?? 'live'}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        onOpenPalette={() => setPaletteOpen(true)}
      />

      <div className="flex-1 min-w-0 flex flex-col">
        <TopBar
          activeView={activeView}
          online={online}
          authError={authError}
          latencyMs={latencyMs}
          syncing={syncing}
          lastSyncedAt={lastSyncedAt}
          settings={settings}
          onUpdateSettings={handleUpdateSettings}
          onSync={() => void syncAll(true, true)}
          onOpenPalette={() => setPaletteOpen(true)}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main className="flex-1 px-4 lg:px-6 py-5 pb-24 lg:pb-8 max-w-[1600px] w-full mx-auto">
          <motion.div
            key={activeView}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.14, ease: 'easeOut' }}
          >
            {activeView === 'overview' && (
              <OverviewView
                settings={settings}
                portfolio={portfolio}
                history={history}
                bias={bias}
                onJumpToPair={handleJumpToPair}
                onSelectView={setActiveView}
                onRequestForceExit={setExitModalTrade}
              />
            )}

            {activeView === 'terminal' && (
              <TerminalView
                settings={settings}
                selectedPair={selectedPair}
                onSelectPair={setSelectedPair}
                portfolio={portfolio}
                bias={bias}
                waves={waves}
                onSavePairBias={handleSavePairBias}
                onRequestForceExit={setExitModalTrade}
              />
            )}

            {activeView === 'control' && (
              <ControlMatrixView
                bias={bias}
                waves={waves}
                portfolio={portfolio}
                onSaveGlobalCap={handleSaveGlobalCap}
                onSavePairBias={handleSavePairBias}
                onJumpToPair={handleJumpToPair}
              />
            )}

            {activeView === 'analytics' && (
              <AnalyticsView history={history} onJumpToPair={handleJumpToPair} />
            )}

            {activeView === 'copilot' && (
              <CopilotAlertsView
                aiBrief={aiBrief}
                aiLoading={aiLoading}
                alerts={alerts}
                onRefreshAi={handleRefreshAi}
                onSaveAlerts={handleSaveAlerts}
                onSendTestEmail={handleSendTestEmail}
              />
            )}
          </motion.div>
        </main>
      </div>

      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        demoMode={settings.demoMode}
        onSelectView={setActiveView}
        onJumpToPair={handleJumpToPair}
        onRefreshAi={() => void handleRefreshAi(true)}
        onToggleDemo={() =>
          handleUpdateSettings({ ...settings, demoMode: !settings.demoMode })
        }
        onSyncAll={() => void syncAll(true, true)}
      />

      <ForceExitModal
        trade={exitModalTrade}
        onClose={() => setExitModalTrade(null)}
        onConfirm={handleConfirmForceExit}
      />

      <ToastHost toasts={toasts} />
    </div>
  );
}
export default App;
