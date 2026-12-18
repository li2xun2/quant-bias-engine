import { useEffect, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import {
  Bell,
  CheckCircle2,
  Clock,
  Loader2,
  Mail,
  Plus,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
} from 'lucide-react';
import type { AiBriefResponse, PriceAlertRule } from '@/types';
import { cn, formatPrice, PAIR_META, stripEmoji, SUPPORTED_PAIRS } from '@/utils/format';

interface CopilotAlertsViewProps {
  aiBrief: AiBriefResponse | null;
  aiLoading: boolean;
  alerts: PriceAlertRule[];
  onRefreshAi: (force: boolean) => Promise<void>;
  onSaveAlerts: (rules: PriceAlertRule[]) => Promise<void>;
  onSendTestEmail: () => Promise<void>;
}

export function CopilotAlertsView({
  aiBrief,
  aiLoading,
  alerts,
  onRefreshAi,
  onSaveAlerts,
  onSendTestEmail,
}: CopilotAlertsViewProps) {
  const [showForm, setShowForm] = useState(false);
  const [contract, setContract] = useState('BTC_USDT');
  const [op, setOp] = useState<'<=' | '>='>('<=');
  const [price, setPrice] = useState('');
  const [title, setTitle] = useState('');
  const [savingAlerts, setSavingAlerts] = useState(false);
  const [testingMail, setTestingMail] = useState(false);

  const handleAddAlert = async (e: React.FormEvent) => {
    e.preventDefault();
    const numPrice = Number(price);
    if (!contract.trim() || !numPrice || numPrice <= 0) return;
    setSavingAlerts(true);
    try {
      const cleanTitle =
        stripEmoji(title.trim()) || `${contract} ${op} ${formatPrice(numPrice)}`;
      const next: PriceAlertRule[] = [
        ...alerts,
        {
          id: `al_${Date.now()}`,
          contract: contract.trim().toUpperCase(),
          op,
          price: numPrice,
          title: cleanTitle,
          note: cleanTitle,
          triggered: false,
        },
      ];
      await onSaveAlerts(next);
      setPrice('');
      setTitle('');
      setShowForm(false);
    } finally {
      setSavingAlerts(false);
    }
  };

  const handleResetAlert = async (idx: number) => {
    setSavingAlerts(true);
    try {
      const next = alerts.map((a, i) =>
        i === idx ? { ...a, triggered: false, triggered_at: undefined } : a,
      );
      await onSaveAlerts(next);
    } finally {
      setSavingAlerts(false);
    }
  };

  const handleDeleteAlert = async (idx: number) => {
    setSavingAlerts(true);
    try {
      const next = alerts.filter((_, i) => i !== idx);
      await onSaveAlerts(next);
    } finally {
      setSavingAlerts(false);
    }
  };

  const handleTestMail = async () => {
    setTestingMail(true);
    try {
      await onSendTestEmail();
    } finally {
      setTestingMail(false);
    }
  };

  const cleanedMarkdown = aiBrief?.brief ? stripEmoji(aiBrief.brief) : '';
  const [elapsedMs, setElapsedMs] = useState(0);

  useEffect(() => {
    if (!aiLoading) {
      setElapsedMs(0);
      return;
    }
    const t0 = Date.now();
    const iv = window.setInterval(() => {
      setElapsedMs(Date.now() - t0);
    }, 100);
    return () => window.clearInterval(iv);
  }, [aiLoading]);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
      {/* Left Pane: DeepSeek Multi-Timeframe Cross-Validation Copilot */}
      <section className="xl:col-span-7 rounded-2xl bg-[#1C1C1E] border border-white/[0.08] overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 border-b border-white/[0.06]">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#0A84FF]/15 border border-[#0A84FF]/30 text-[#0A84FF]">
              <Sparkles className="h-4 w-4" strokeWidth={1.6} />
            </div>
            <div>
              <h2 className="text-[14.5px] font-semibold text-white">
                DeepSeek 多周期交叉验证研报
              </h2>
              <div className="mt-0.5 flex items-center gap-2 font-mono text-[11px] text-[rgba(235,235,245,0.46)]">
                <span>{aiBrief?.model || '只读辅助决策副驾驶'}</span>
                {aiBrief?.updated_at && (
                  <>
                    <span>·</span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3" strokeWidth={1.5} />
                      {aiBrief.updated_at}
                      {typeof aiBrief.elapsed_sec === 'number' && ` (${aiBrief.elapsed_sec}s)`}
                    </span>
                  </>
                )}
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={aiLoading}
            onClick={() => void onRefreshAi(true)}
            className="inline-flex items-center gap-1.5 h-8 rounded-[9px] bg-[#0A84FF] px-3 text-[12px] font-medium text-white hover:bg-[#0A84FF]/90 disabled:opacity-50 transition-colors"
          >
            {aiLoading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
            )}
            <span>{aiLoading ? '生成研判中...' : '强制刷新研报'}</span>
          </button>
        </div>

        <div className="p-5 min-h-[380px]">
          {aiLoading && !cleanedMarkdown ? (
            <div className="flex flex-col items-center justify-center py-20 gap-3 text-[rgba(235,235,245,0.58)]">
              <Loader2 className="h-6 w-6 animate-spin text-[#0A84FF]" strokeWidth={1.6} />
              <span className="text-[13px]">
                {elapsedMs < 2500
                  ? '正在汇总 BTC/ETH/SOL/MSTR 多周期对数坐标遥测...'
                  : '遥测已发送至本地 DeepSeek 网关，等待模型推理输出...'}
              </span>
              <span className="font-mono text-[11.5px] tabular-nums text-[#0A84FF]">
                已耗时 {(elapsedMs / 1000).toFixed(1)}s
              </span>
            </div>
          ) : cleanedMarkdown ? (
            <article className="copilot-markdown">
              <ReactMarkdown>{cleanedMarkdown}</ReactMarkdown>
            </article>
          ) : (
            <div className="flex flex-col items-center justify-center py-16 text-center space-y-3">
              <div className="text-[13.5px] font-medium text-[rgba(235,235,245,0.78)]">
                {aiBrief?.error || '尚未加载 DeepSeek 多周期研报'}
              </div>
              <p className="max-w-md text-[12px] text-[rgba(235,235,245,0.46)]">
                点击右上角「强制刷新研报」立即拉取 6 标的多周期对数均线、1D 波浪拐点与当前组合配置的交叉验证报告。
              </p>
            </div>
          )}
        </div>
      </section>

      {/* Right Pane: QQ Mail 24h Price Alerts Manager */}
      <section className="xl:col-span-5 rounded-2xl bg-[#1C1C1E] border border-white/[0.08] overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-4 border-b border-white/[0.06]">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#FF9F0A]/15 border border-[#FF9F0A]/30 text-[#FF9F0A]">
              <Bell className="h-4 w-4" strokeWidth={1.6} />
            </div>
            <div>
              <h2 className="text-[14.5px] font-semibold text-white">QQ 邮箱 24h 价格警报</h2>
              <div className="text-[11px] text-[rgba(235,235,245,0.46)] font-mono">
                alerts.json · {alerts.filter((a) => !a.triggered).length} 条监控中
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={testingMail}
              onClick={() => void handleTestMail()}
              className="inline-flex items-center gap-1.5 h-8 rounded-[9px] bg-[#141416] border border-white/[0.08] px-2.5 text-[12px] font-medium text-[rgba(235,235,245,0.78)] hover:border-white/[0.16] hover:text-white disabled:opacity-50 transition-colors"
            >
              {testingMail ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[#0A84FF]" strokeWidth={1.6} />
              ) : (
                <Mail className="h-3.5 w-3.5" strokeWidth={1.6} />
              )}
              <span>发送测试邮件</span>
            </button>
            <button
              type="button"
              onClick={() => setShowForm((v) => !v)}
              className="inline-flex items-center gap-1 h-8 rounded-[9px] bg-[#2C2C2E] border border-white/[0.1] px-2.5 text-[12px] font-medium text-white hover:bg-[#3A3A3C] transition-colors"
            >
              <Plus className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>新增</span>
            </button>
          </div>
        </div>

        <div className="p-4 space-y-3">
          {/* Create Alert Form */}
          {showForm && (
            <form
              onSubmit={handleAddAlert}
              className="rounded-xl bg-[#141416] border border-white/[0.1] p-3.5 space-y-3"
            >
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    永续合约
                  </label>
                  <select
                    value={contract}
                    onChange={(e) => setContract(e.target.value)}
                    className="w-full h-8 rounded-lg bg-[#1C1C1E] border border-white/[0.08] px-2 font-mono text-[12px] text-white focus:border-[#0A84FF] focus:outline-none"
                  >
                    {SUPPORTED_PAIRS.map((p) => {
                      const c = PAIR_META[p].contract;
                      return (
                        <option key={c} value={c} className="bg-[#1C1C1E]">
                          {c}
                        </option>
                      );
                    })}
                  </select>
                </div>
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    触发条件
                  </label>
                  <select
                    value={op}
                    onChange={(e) => setOp(e.target.value as '<=' | '>=')}
                    className="w-full h-8 rounded-lg bg-[#1C1C1E] border border-white/[0.08] px-2 font-mono text-[12px] text-white focus:border-[#0A84FF] focus:outline-none"
                  >
                    <option value="<=" className="bg-[#1C1C1E]">跌破 (&lt;=)</option>
                    <option value=">=" className="bg-[#1C1C1E]">突破 (&gt;=)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    目标价格
                  </label>
                  <input
                    type="number"
                    step="any"
                    required
                    value={price}
                    onChange={(e) => setPrice(e.target.value)}
                    placeholder="85400"
                    className="w-full h-8 rounded-lg bg-[#1C1C1E] border border-white/[0.08] px-2 font-mono text-[12px] text-white placeholder:text-[rgba(235,235,245,0.28)] focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                  警报标题说明（选填）
                </label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="例如：BTC 跌破 85,400 关键支撑"
                  className="w-full h-8 rounded-lg bg-[#1C1C1E] border border-white/[0.08] px-2.5 text-[12px] text-white placeholder:text-[rgba(235,235,245,0.28)] focus:border-[#0A84FF] focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowForm(false)}
                  className="h-7 rounded-lg px-2.5 text-[11.5px] text-[rgba(235,235,245,0.6)] hover:text-white"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={savingAlerts}
                  className="h-7 rounded-lg bg-[#0A84FF] px-3 text-[11.5px] font-medium text-white hover:bg-[#0A84FF]/90 disabled:opacity-50"
                >
                  保存规则
                </button>
              </div>
            </form>
          )}

          {/* Alert List */}
          {alerts.length === 0 ? (
            <div className="rounded-xl bg-[#141416] border border-white/[0.06] py-12 text-center text-[12.5px] text-[rgba(235,235,245,0.44)]">
              暂无价格警报规则，点击右上角「新增」创建
            </div>
          ) : (
            <div className="space-y-2">
              {alerts.map((a, idx) => (
                <div
                  key={a.id || `${a.contract}-${idx}`}
                  className="flex items-center justify-between gap-3 rounded-xl bg-[#141416] border border-white/[0.06] px-3.5 py-3"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-[13px] font-medium text-white">
                        {stripEmoji(a.title || a.contract)}
                      </span>
                      <span
                        className={cn(
                          'inline-flex items-center gap-1 shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-medium',
                          a.triggered
                            ? 'bg-[#FF9F0A]/15 text-[#FF9F0A]'
                            : 'bg-[#30D158]/12 text-[#30D158]',
                        )}
                      >
                        {a.triggered ? (
                          <CheckCircle2 className="h-3 w-3" strokeWidth={1.75} />
                        ) : null}
                        {a.triggered ? '已触发' : '监控中'}
                      </span>
                    </div>
                    <div className="font-mono text-[11.5px] text-[rgba(235,235,245,0.5)] tabular-nums">
                      {a.contract} {a.op} {formatPrice(a.price)}
                      {a.triggered_at ? ` · ${a.triggered_at}` : ''}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    {a.triggered && (
                      <button
                        type="button"
                        disabled={savingAlerts}
                        onClick={() => void handleResetAlert(idx)}
                        title="重新激活警报"
                        className="inline-flex items-center gap-1 h-7 rounded-lg bg-[#2C2C2E] px-2 text-[11px] font-medium text-white hover:bg-[#3A3A3C] transition-colors"
                      >
                        <RotateCcw className="h-3 w-3" strokeWidth={1.6} />
                        <span>重激活</span>
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={savingAlerts}
                      onClick={() => void handleDeleteAlert(idx)}
                      aria-label="删除警报"
                      className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#FF453A]/12 text-[#FF453A] hover:bg-[#FF453A]/20 transition-colors"
                    >
                      <Trash2 className="h-3.5 w-3.5" strokeWidth={1.6} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
