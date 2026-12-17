import { formatPrice } from '@/utils/format';

interface RiskBarProps {
  isShort: boolean;
  openRate: number;
  currentRate: number;
  stopLoss: number;
}

/**
 * Visualizes position price relative to [SL <- Entry -> Now -> BE]
 * Left end = SL (danger), middle-left = Entry, right end = BE target (+3.5% favorable)
 */
export function RiskBar({ isShort, openRate, currentRate, stopLoss }: RiskBarProps) {
  const sl = stopLoss > 0 ? stopLoss : isShort ? openRate * 1.03 : openRate * 0.97;
  const be = isShort ? openRate * 0.965 : openRate * 1.035;

  // Map price into a 0..100 normalized favorable progress scale:
  // 0 = SL, 100 = BE
  const totalSpan = isShort ? sl - be : be - sl;
  const toPct = (price: number) => {
    if (Math.abs(totalSpan) < 1e-9) return 50;
    const raw = isShort ? ((sl - price) / totalSpan) * 100 : ((price - sl) / totalSpan) * 100;
    return Math.max(2, Math.min(98, raw));
  };

  const entryPct = toPct(openRate);
  const nowPct = toPct(currentRate);
  const inProfit = nowPct >= entryPct;

  return (
    <div className="space-y-1.5">
      <div className="relative h-1.5 rounded-full bg-[#2C2C2E] overflow-visible">
        {/* Danger zone [SL -> Entry] */}
        <div
          className="absolute left-0 top-0 bottom-0 rounded-l-full bg-[#FF453A]/35"
          style={{ width: `${entryPct}%` }}
        />
        {/* Favorable zone [Entry -> BE] */}
        <div
          className="absolute right-0 top-0 bottom-0 rounded-r-full bg-[#30D158]/30"
          style={{ left: `${entryPct}%` }}
        />
        {/* Entry Tick */}
        <div
          className="absolute top-[-2px] h-2.5 w-[1.5px] bg-white/70"
          style={{ left: `${entryPct}%` }}
          title={`入场价 ${formatPrice(openRate)}`}
        />
        {/* Current Price Marker */}
        <div
          className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 h-2.5 w-2.5 rounded-full border-2 border-[#09090B]"
          style={{
            left: `${nowPct}%`,
            backgroundColor: inProfit ? '#30D158' : '#FF453A',
          }}
          title={`现价 ${formatPrice(currentRate)}`}
        />
      </div>

      <div className="flex items-center justify-between font-mono text-[10.5px] tabular-nums text-[rgba(235,235,245,0.46)]">
        <span className="text-[#FF453A]/90">SL {formatPrice(sl)}</span>
        <span>入场 {formatPrice(openRate)}</span>
        <span className="text-[#0A84FF]/90">BE {formatPrice(be)}</span>
      </div>
    </div>
  );
}
