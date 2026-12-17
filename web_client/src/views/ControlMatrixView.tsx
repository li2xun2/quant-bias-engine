import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle,
  CandlestickChart,
  Check,
  ChevronDown,
  Layers,
  Minus,
  Plus,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import type {
  BiasConfigMap,
  BiasDirection,
  EngineMode,
  LivePortfolioResponse,
  PairBiasConfig,
  WavesMap,
} from '@/types';
import {
  cn,
  formatPrice,
  pairName,
  pairSymbol,
  SUPPORTED_PAIRS,
} from '@/utils/format';
import { SegmentedControl, type SegmentedOption } from '@/components/SegmentedControl';

const BIAS_OPTIONS: SegmentedOption<BiasDirection>[] = [
  { value: 'LONG', label: '做多', activeBg: 'bg-[#30D158]/20', activeText: 'text-[#30D158]' },
  { value: 'NEUTRAL', label: '观望', activeBg: 'bg-[#2C2C2E]', activeText: 'text-white' },
  { value: 'SHORT', label: '做空', activeBg: 'bg-[#FF453A]/20', activeText: 'text-[#FF453A]' },
  { value: 'AUTO', label: '自动', activeBg: 'bg-[#0A84FF]/20', activeText: 'text-[#0A84FF]' },
];

const MODE_OPTIONS: SegmentedOption<EngineMode>[] = [
  { value: 'SWING', label: '长线 SWING', activeBg: 'bg-[#2C2C2E]', activeText: 'text-white' },
  { value: 'SCALP', label: '短线 SCALP', activeBg: 'bg-[#5E5CE6]/25', activeText: 'text-[#B3B1FF]' },
  { value: 'AUTO', label: '自动 AUTO', activeBg: 'bg-[#0A84FF]/20', activeText: 'text-[#0A84FF]' },
];

interface ControlMatrixViewProps {
  bias: BiasConfigMap;
  waves: WavesMap;
  portfolio: LivePortfolioResponse | null;
  onSaveGlobalCap: (maxLayers: number) => Promise<void>;
  onSavePairBias: (pair: string, next: PairBiasConfig) => Promise<void>;
  onJumpToPair: (pair: string) => void;
}

interface PairCardProps {
  pair: string;
  config: PairBiasConfig;
  wave: WavesMap[string];
  onSave: (pair: string, next: PairBiasConfig) => Promise<void>;
  onJumpToPair: (pair: string) => void;
}

function PairControlCard({ pair, config, wave, onSave, onJumpToPair }: PairCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [initL, setInitL] = useState(String(config.initial_layers));
  const [addL, setAddL] = useState(String(config.add_layers));
  const [maxL, setMaxL] = useState(String(config.max_layers));
  const [manualSl, setManualSl] = useState(config.manual_sl ? String(config.manual_sl) : '');
  const [note, setNote] = useState(config.note ?? '');

  const syncDrafts = () => {
    setInitL(String(config.initial_layers));
    setAddL(String(config.add_layers));
    setMaxL(String(config.max_layers));
    setManualSl(config.manual_sl ? String(config.manual_sl) : '');
    setNote(config.note ?? '');
  };

  const quickUpdate = async (patch: Partial<PairBiasConfig>) => {
    setSaving(true);
    try {
      await onSave(pair, { ...config, ...patch });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveDetails = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const nextInit = Math.max(0.5, Math.min(10, Number(initL) || 1));
      const nextAdd = Math.max(0.5, Math.min(5, Number(addL) || 0.5));
      const nextMax = Math.max(nextInit, Math.min(10, Number(maxL) || 2));
      const slNum = manualSl.trim() === '' ? null : Number(manualSl);
      await onSave(pair, {
        ...config,
        initial_layers: nextInit,
        add_layers: nextAdd,
        max_layers: nextMax,
        manual_sl: slNum && slNum > 0 ? slNum : null,
        note: note.trim(),
      });
      setExpanded(false);
    } finally {
      setSaving(false);
    }
  };

  const sym = pairSymbol(pair);

  return (
    <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4 flex flex-col gap-3.5">
      {/* Header */}
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#141416] border border-white/[0.08] font-mono text-[12px] font-semibold text-white">
            {sym}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-[14px] font-semibold text-white">{sym}</span>
              <span className="text-[11.5px] text-[rgba(235,235,245,0.46)] truncate">
                {pairName(pair)}
              </span>
            </div>
            <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[11px] text-[rgba(235,235,245,0.46)] tabular-nums whitespace-nowrap overflow-hidden">
              <span className="truncate">
                仓位 {config.initial_layers}/{config.add_layers}/{config.max_layers} 层
              </span>
              {config.manual_sl ? (
                <span className="text-[#FF9F0A] shrink-0">· SL {formatPrice(config.manual_sl)}</span>
              ) : null}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {wave?.ok && wave.dir && (
            <span
              className={cn(
                'inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium border',
                wave.invalidated
                  ? 'bg-[#FF453A]/15 border-[#FF453A]/35 text-[#FF453A]'
                  : wave.dir === 'UP'
                    ? 'bg-[#30D158]/10 border-[#30D158]/25 text-[#30D158]'
                    : 'bg-[#FF453A]/10 border-[#FF453A]/25 text-[#FF453A]',
              )}
              title={
                wave.invalidated
                  ? `1D 波浪已击穿失效位 ${formatPrice(wave.invalid)}`
                  : `1D 波浪 T1: ${formatPrice(wave.t1)}`
              }
            >
              {wave.invalidated ? (
                <AlertTriangle className="h-3 w-3" strokeWidth={1.75} />
              ) : wave.dir === 'UP' ? (
                <TrendingUp className="h-3 w-3" strokeWidth={1.75} />
              ) : (
                <TrendingDown className="h-3 w-3" strokeWidth={1.75} />
              )}
              <span>{wave.invalidated ? '浪型失效' : wave.dir === 'UP' ? '1D 多浪' : '1D 空浪'}</span>
            </span>
          )}
          <button
            type="button"
            onClick={() => onJumpToPair(pair)}
            title={`查看 ${sym} K 线`}
            className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#141416] border border-white/[0.08] text-[rgba(235,235,245,0.6)] hover:text-white transition-colors"
          >
            <CandlestickChart className="h-3.5 w-3.5" strokeWidth={1.5} />
          </button>
        </div>
      </div>

      {/* Direction Segmented Control */}
      <SegmentedControl
        options={BIAS_OPTIONS}
        value={config.bias}
        onChange={(val) => void quickUpdate({ bias: val })}
        layoutId={`matrix-bias-${pair}`}
        className="w-full"
        disabled={saving}
      />

      {/* Engine Mode Segmented Control */}
      <SegmentedControl
        options={MODE_OPTIONS}
        value={config.mode}
        onChange={(val) => void quickUpdate({ mode: val })}
        layoutId={`matrix-mode-${pair}`}
        size="sm"
        className="w-full"
        disabled={saving}
      />

      {/* Footer / Expandable Risk Settings Trigger */}
      <div className="flex items-center justify-between pt-1 border-t border-white/[0.06]">
        <span className="truncate text-[11.5px] text-[rgba(235,235,245,0.48)] max-w-[70%]">
          {config.note || (wave?.ok ? `1D T1 ${formatPrice(wave.t1)}` : '未设置备注')}
        </span>
        <button
          type="button"
          onClick={() => {
            if (!expanded) syncDrafts();
            setExpanded((v) => !v);
          }}
          className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[#0A84FF] hover:text-[#0A84FF]/80 transition-colors"
        >
          <span>风控参数</span>
          <ChevronDown
            className={cn('h-3.5 w-3.5 transition-transform duration-200', expanded && 'rotate-180')}
            strokeWidth={1.75}
          />
        </button>
      </div>

      {/* Expandable Risk Drawer */}
      <AnimatePresence initial={false}>
        {expanded && (
          <motion.form
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2 }}
            onSubmit={handleSaveDetails}
            className="overflow-hidden"
          >
            <div className="pt-3 border-t border-white/[0.06] space-y-3">
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    首仓层数
                  </label>
                  <input
                    type="number"
                    step="0.5"
                    min="0.5"
                    max="10"
                    value={initL}
                    onChange={(e) => setInitL(e.target.value)}
                    className="w-full h-8 rounded-lg bg-[#141416] border border-white/[0.08] px-2 font-mono text-[12px] text-white focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    加仓步长
                  </label>
                  <input
                    type="number"
                    step="0.5"
                    min="0.5"
                    max="5"
                    value={addL}
                    onChange={(e) => setAddL(e.target.value)}
                    className="w-full h-8 rounded-lg bg-[#141416] border border-white/[0.08] px-2 font-mono text-[12px] text-white focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    单币上限
                  </label>
                  <input
                    type="number"
                    step="0.5"
                    min="0.5"
                    max="10"
                    value={maxL}
                    onChange={(e) => setMaxL(e.target.value)}
                    className="w-full h-8 rounded-lg bg-[#141416] border border-white/[0.08] px-2 font-mono text-[12px] text-white focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    手动宽止损锚点 (manual_sl，选填)
                  </label>
                  <input
                    type="number"
                    step="any"
                    value={manualSl}
                    onChange={(e) => setManualSl(e.target.value)}
                    placeholder="留空自动结构止损"
                    className="w-full h-8 rounded-lg bg-[#141416] border border-white/[0.08] px-2.5 font-mono text-[12px] text-white placeholder:text-[rgba(235,235,245,0.28)] focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[10.5px] text-[rgba(235,235,245,0.5)] mb-1">
                    策略备注 (note)
                  </label>
                  <input
                    type="text"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="记录大周期观察要点"
                    className="w-full h-8 rounded-lg bg-[#141416] border border-white/[0.08] px-2.5 text-[12px] text-white placeholder:text-[rgba(235,235,245,0.28)] focus:border-[#0A84FF] focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setExpanded(false)}
                  className="h-7 rounded-lg px-2.5 text-[11.5px] text-[rgba(235,235,245,0.6)] hover:text-white"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-1 h-7 rounded-lg bg-[#0A84FF] px-3 text-[11.5px] font-medium text-white hover:bg-[#0A84FF]/90 disabled:opacity-50"
                >
                  <Check className="h-3.5 w-3.5" strokeWidth={1.8} />
                  <span>保存参数</span>
                </button>
              </div>
            </div>
          </motion.form>
        )}
      </AnimatePresence>
    </div>
  );
}

export function ControlMatrixView({
  bias,
  waves,
  portfolio,
  onSaveGlobalCap,
  onSavePairBias,
  onJumpToPair,
}: ControlMatrixViewProps) {
  const [savingGlobal, setSavingGlobal] = useState(false);
  const globalMax = bias._global?.max_total_layers ?? 10.0;
  const usedLayers = portfolio?.used_layers ?? 0;
  const ratio = Math.min(100, (usedLayers / Math.max(globalMax, 0.1)) * 100);

  const stepGlobal = async (delta: number) => {
    const next = Math.max(1.0, Math.min(10.0, Math.round((globalMax + delta) * 2) / 2));
    if (next === globalMax) return;
    setSavingGlobal(true);
    try {
      await onSaveGlobalCap(next);
    } finally {
      setSavingGlobal(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Global Layer Cap Bar */}
      <section className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-[15px] font-semibold text-white">
              <Layers className="h-4 w-4 text-[#0A84FF]" strokeWidth={1.6} />
              <span>全局组合总层数上限（6 标的合计）</span>
            </div>
            <p className="text-[12px] text-[rgba(235,235,245,0.52)]">
              1 层 = 1 倍账户净值名义仓位；自动叠加 V33b 弱信号防御缩仓、V39b 龙头 BTC 止损联动与 V40a 无冲突双核调度。
            </p>
          </div>

          <div className="flex items-center gap-2 rounded-xl bg-[#141416] border border-white/[0.08] p-1">
            <button
              type="button"
              disabled={savingGlobal || globalMax <= 1.0}
              onClick={() => void stepGlobal(-0.5)}
              aria-label="减少全局层数上限"
              className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#2C2C2E] text-white hover:bg-[#3A3A3C] disabled:opacity-40 transition-colors"
            >
              <Minus className="h-4 w-4" strokeWidth={1.75} />
            </button>
            <div className="min-w-[78px] text-center font-mono text-[16px] font-semibold text-[#0A84FF] tabular-nums">
              {globalMax.toFixed(1)} 层
            </div>
            <button
              type="button"
              disabled={savingGlobal || globalMax >= 10.0}
              onClick={() => void stepGlobal(0.5)}
              aria-label="增加全局层数上限"
              className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#2C2C2E] text-white hover:bg-[#3A3A3C] disabled:opacity-40 transition-colors"
            >
              <Plus className="h-4 w-4" strokeWidth={1.75} />
            </button>
          </div>
        </div>

        {/* Real-time Exposure Preview */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between font-mono text-[11.5px] tabular-nums text-[rgba(235,235,245,0.54)]">
            <span>当前已占用名义暴露：{usedLayers.toFixed(2)} 层</span>
            <span>可用余量：{Math.max(0, globalMax - usedLayers).toFixed(2)} 层</span>
          </div>
          <div className="h-1.5 rounded-full bg-[#141416] overflow-hidden">
            <div
              className={cn(
                'h-full rounded-full transition-all duration-300',
                ratio >= 85 ? 'bg-[#FF453A]' : ratio >= 65 ? 'bg-[#FF9F0A]' : 'bg-[#0A84FF]',
              )}
              style={{ width: `${Math.max(ratio, usedLayers > 0 ? 3 : 0)}%` }}
            />
          </div>
        </div>
      </section>

      {/* 6-Pair Control Matrix Grid */}
      <section className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {SUPPORTED_PAIRS.map((pair) => {
          const raw = bias[pair];
          const cfg: PairBiasConfig =
            raw && 'bias' in raw
              ? raw
              : {
                  bias: 'AUTO',
                  mode: 'SWING',
                  initial_layers: 1.0,
                  add_layers: 0.5,
                  max_layers: 2.0,
                };
          return (
            <PairControlCard
              key={pair}
              pair={pair}
              config={cfg}
              wave={waves[pair]}
              onSave={onSavePairBias}
              onJumpToPair={onJumpToPair}
            />
          );
        })}
      </section>
    </div>
  );
}
