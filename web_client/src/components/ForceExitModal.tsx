import { useEffect, useRef, useState } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { AlertTriangle, ChevronRight, Loader2, X } from 'lucide-react';
import type { OpenTrade } from '@/types';
import { cn, formatPct, formatPrice, formatUsdt, pairSymbol } from '@/utils/format';

interface ForceExitModalProps {
  trade: OpenTrade | null;
  onClose: () => void;
  onConfirm: (tradeId: number) => Promise<void>;
}

export function ForceExitModal({ trade, onClose, onConfirm }: ForceExitModalProps) {
  const [progress, setProgress] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const trackRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setProgress(0);
    setDragging(false);
    setSubmitting(false);
  }, [trade?.trade_id]);

  const triggerExit = async () => {
    if (!trade || submitting) return;
    setSubmitting(true);
    setProgress(100);
    try {
      await onConfirm(trade.trade_id);
      onClose();
    } finally {
      setSubmitting(false);
      setProgress(0);
    }
  };

  const updateFromClientX = (clientX: number) => {
    const track = trackRef.current;
    if (!track) return;
    const rect = track.getBoundingClientRect();
    const handleWidth = 44;
    const maxTravel = Math.max(1, rect.width - handleWidth - 8);
    const offset = Math.max(0, Math.min(maxTravel, clientX - rect.left - handleWidth / 2 - 4));
    const pct = (offset / maxTravel) * 100;
    setProgress(pct);
    if (pct >= 92) {
      setDragging(false);
      void triggerExit();
    }
  };

  useEffect(() => {
    if (!dragging) return;
    const onMove = (e: PointerEvent) => updateFromClientX(e.clientX);
    const onUp = () => {
      setDragging(false);
      setProgress((prev) => (prev >= 92 ? 100 : 0));
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [dragging, trade]);

  const symbol = trade ? pairSymbol(trade.pair) : '';

  return (
    <Dialog.Root open={Boolean(trade)} onOpenChange={(open) => !open && !submitting && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[92vw] max-w-[420px] -translate-x-1/2 -translate-y-1/2 rounded-2xl bg-[#1C1C1E] border border-white/[0.12] p-5 shadow-2xl focus:outline-none">
          {trade && (
            <div className="space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#FF453A]/15 border border-[#FF453A]/30 text-[#FF453A]">
                    <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.75} />
                  </div>
                  <div>
                    <Dialog.Title className="text-[15px] font-semibold text-white">
                      确认市价平仓
                    </Dialog.Title>
                    <Dialog.Description className="text-[12px] text-[rgba(235,235,245,0.56)]">
                      将向交易所发送立即成交的市价平仓指令
                    </Dialog.Description>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={onClose}
                  disabled={submitting}
                  className="flex h-7 w-7 items-center justify-center rounded-lg text-[rgba(235,235,245,0.5)] hover:bg-white/[0.06] hover:text-white"
                >
                  <X className="h-4 w-4" strokeWidth={1.5} />
                </button>
              </div>

              {/* Position Summary */}
              <div className="rounded-xl bg-[#141416] border border-white/[0.08] p-3.5 space-y-2.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[14px] font-semibold text-white">
                      {symbol}
                    </span>
                    <span
                      className={cn(
                        'rounded-md px-1.5 py-0.5 text-[11px] font-medium',
                        trade.is_short
                          ? 'bg-[#FF453A]/15 text-[#FF453A]'
                          : 'bg-[#30D158]/15 text-[#30D158]',
                      )}
                    >
                      {trade.is_short ? '做空 SHORT' : '做多 LONG'}
                    </span>
                    <span className="font-mono text-[11.5px] text-[rgba(235,235,245,0.45)]">
                      #{trade.trade_id}
                    </span>
                  </div>
                  <span
                    className={cn(
                      'font-mono text-[13.5px] font-semibold tabular-nums',
                      trade.profit_abs >= 0 ? 'text-[#30D158]' : 'text-[#FF453A]',
                    )}
                  >
                    {formatUsdt(trade.profit_abs, true)} U ({formatPct(trade.profit_pct)})
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-2 pt-2 border-t border-white/[0.06] font-mono text-[11.5px] tabular-nums">
                  <div>
                    <div className="text-[10.5px] font-sans text-[rgba(235,235,245,0.42)]">
                      入场均价
                    </div>
                    <div className="text-white mt-0.5">{formatPrice(trade.open_rate)}</div>
                  </div>
                  <div>
                    <div className="text-[10.5px] font-sans text-[rgba(235,235,245,0.42)]">
                      当前最新价
                    </div>
                    <div className="text-white mt-0.5">{formatPrice(trade.current_rate)}</div>
                  </div>
                  <div>
                    <div className="text-[10.5px] font-sans text-[rgba(235,235,245,0.42)]">
                      名义价值
                    </div>
                    <div className="text-white mt-0.5">
                      {(trade.stake_amount * trade.leverage).toFixed(1)} U
                    </div>
                  </div>
                </div>
              </div>

              {/* Slide to Confirm Track */}
              <div
                ref={trackRef}
                className="relative h-12 rounded-xl bg-[#141416] border border-[#FF453A]/30 p-1 select-none overflow-hidden touch-none"
              >
                <div
                  className="absolute inset-y-0 left-0 bg-[#FF453A]/20 transition-[width] duration-75"
                  style={{ width: `${Math.max(12, progress)}%` }}
                />
                <div className="relative z-10 flex h-full items-center justify-center text-[12.5px] font-medium text-[#FF453A]/90 pointer-events-none">
                  {submitting ? (
                    <span className="flex items-center gap-2">
                      <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
                      正在发送市价平仓指令...
                    </span>
                  ) : (
                    <span>向右滑动到底确认市价平仓</span>
                  )}
                </div>
                <button
                  type="button"
                  disabled={submitting}
                  onPointerDown={(e) => {
                    e.currentTarget.setPointerCapture(e.pointerId);
                    setDragging(true);
                  }}
                  aria-label="向右滑动确认市价平仓"
                  className="absolute top-1 bottom-1 left-1 z-20 flex w-11 items-center justify-center rounded-[9px] bg-[#FF453A] text-white cursor-grab active:cursor-grabbing shadow-md transition-transform"
                  style={{
                    transform: `translateX(${
                      trackRef.current
                        ? ((trackRef.current.clientWidth - 52) * progress) / 100
                        : 0
                    }px)`,
                  }}
                >
                  <ChevronRight className="h-5 w-5" strokeWidth={2} />
                </button>
              </div>

              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={onClose}
                  disabled={submitting}
                  className="h-8 rounded-lg px-3 text-[12px] font-medium text-[rgba(235,235,245,0.68)] hover:bg-white/[0.06] hover:text-white transition-colors"
                >
                  取消返回
                </button>
              </div>
            </div>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
