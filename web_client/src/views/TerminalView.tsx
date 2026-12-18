import { useEffect, useRef, useState } from 'react';
import {
  ColorType,
  createChart,
  LineStyle,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts';
import {
  AlertTriangle,
  GitCommitHorizontal,
  Layers,
  Loader2,
  RefreshCw,
  SlidersHorizontal,
  TrendingDown,
  TrendingUp,
  Waves,
  XCircle,
} from 'lucide-react';
import type {
  BiasConfigMap,
  BiasDirection,
  CandlesResponse,
  ConnectionSettings,
  EngineMode,
  LiquidityZone,
  LivePortfolioResponse,
  OpenTrade,
  PairBiasConfig,
  Timeframe,
  WavesMap,
} from '@/types';
import { fetchCandles } from '@/services/api';
import {
  cn,
  formatEntryTag,
  formatPct,
  formatPrice,
  formatUsdt,
  pairName,
  pairSymbol,
  SUPPORTED_PAIRS,
} from '@/utils/format';
import { SegmentedControl, type SegmentedOption } from '@/components/SegmentedControl';
import { RiskBar } from '@/components/RiskBar';

const TIMEFRAME_OPTIONS: SegmentedOption<Timeframe>[] = [
  { value: '15m', label: '15m' },
  { value: '1h', label: '1H' },
  { value: '4h', label: '4H' },
  { value: '1d', label: '1D' },
  { value: '3d', label: '3D' },
  { value: '1w', label: '1W' },
];

const BIAS_OPTIONS: SegmentedOption<BiasDirection>[] = [
  { value: 'LONG', label: '做多', activeBg: 'bg-[#30D158]/20', activeText: 'text-[#30D158]' },
  { value: 'NEUTRAL', label: '观望', activeBg: 'bg-[#2C2C2E]', activeText: 'text-white' },
  { value: 'SHORT', label: '做空', activeBg: 'bg-[#FF453A]/20', activeText: 'text-[#FF453A]' },
  { value: 'AUTO', label: '自动', activeBg: 'bg-[#0A84FF]/20', activeText: 'text-[#0A84FF]' },
];

const MODE_OPTIONS: SegmentedOption<EngineMode>[] = [
  { value: 'SWING', label: 'SWING', activeBg: 'bg-[#2C2C2E]', activeText: 'text-white' },
  { value: 'SCALP', label: 'SCALP', activeBg: 'bg-[#5E5CE6]/25', activeText: 'text-[#B3B1FF]' },
  { value: 'AUTO', label: 'AUTO', activeBg: 'bg-[#0A84FF]/20', activeText: 'text-[#0A84FF]' },
];

interface TerminalViewProps {
  settings: ConnectionSettings;
  selectedPair: string;
  onSelectPair: (pair: string) => void;
  portfolio: LivePortfolioResponse | null;
  bias: BiasConfigMap;
  waves: WavesMap;
  onSavePairBias: (pair: string, next: PairBiasConfig) => Promise<void>;
  onRequestForceExit: (trade: OpenTrade) => void;
}

export function TerminalView({
  settings,
  selectedPair,
  onSelectPair,
  portfolio,
  bias,
  waves,
  onSavePairBias,
  onRequestForceExit,
}: TerminalViewProps) {
  const [timeframe, setTimeframe] = useState<Timeframe>('15m');
  const [chartData, setChartData] = useState<CandlesResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [savingBias, setSavingBias] = useState(false);
  const [showWaveOverlay, setShowWaveOverlay] = useState<boolean>(() => {
    try {
      return localStorage.getItem('qbc_show_wave_overlay') !== '0';
    } catch {
      return true;
    }
  });
  const [showLiquidityZones, setShowLiquidityZones] = useState<boolean>(() => {
    try {
      return localStorage.getItem('qbc_show_liquidity_zones') !== '0';
    } catch {
      return true;
    }
  });
  const [showChannel, setShowChannel] = useState<boolean>(() => {
    try {
      return localStorage.getItem('qbc_show_channel') !== '0';
    } catch {
      return true;
    }
  });
  const [hoveredZone, setHoveredZone] = useState<LiquidityZone | null>(null);
  const [hoverPos, setHoverPos] = useState<{ left: number; top: number } | null>(null);
  const activeZonesRef = useRef<LiquidityZone[]>([]);

  const toggleWaveOverlay = () => {
    setShowWaveOverlay((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('qbc_show_wave_overlay', next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  };

  const toggleLiquidityZones = () => {
    setShowLiquidityZones((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('qbc_show_liquidity_zones', next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  };

  const toggleChannel = () => {
    setShowChannel((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('qbc_show_channel', next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  };

  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const ema20SeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const ema52SeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const waveSeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const waveProjSeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const channelUpperRef = useRef<ISeriesApi<'Line'> | null>(null);
  const channelMidRef = useRef<ISeriesApi<'Line'> | null>(null);
  const channelLowerRef = useRef<ISeriesApi<'Line'> | null>(null);
  const zoneSeriesRef = useRef<ISeriesApi<'Baseline'>[]>([]);
  const priceLinesRef = useRef<IPriceLine[]>([]);

  const loadCandles = async () => {
    setLoading(true);
    try {
      const data = await fetchCandles(settings, selectedPair, timeframe, 360);
      setChartData(data);
    } catch {
      // keep previous chart data
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCandles();
    const timer = window.setInterval(() => {
      void loadCandles();
    }, 20000);
    return () => window.clearInterval(timer);
  }, [selectedPair, timeframe, settings.apiBase, settings.token, settings.demoMode]);

  // Initialize Lightweight Chart
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = createChart(el, {
      width: el.clientWidth,
      height: el.clientHeight || 560,
      layout: {
        background: { type: ColorType.Solid, color: '#09090B' },
        textColor: 'rgba(235, 235, 245, 0.56)',
        fontFamily: '"SF Mono", "JetBrains Mono", ui-monospace, monospace',
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: 'rgba(255, 255, 255, 0.04)' },
        horzLines: { color: 'rgba(255, 255, 255, 0.04)' },
      },
      crosshair: {
        vertLine: { color: 'rgba(255, 255, 255, 0.22)', labelBackgroundColor: '#2C2C2E' },
        horzLine: { color: 'rgba(255, 255, 255, 0.22)', labelBackgroundColor: '#2C2C2E' },
      },
      rightPriceScale: {
        borderColor: 'rgba(255, 255, 255, 0.08)',
        scaleMargins: { top: 0.1, bottom: 0.12 },
      },
      timeScale: {
        borderColor: 'rgba(255, 255, 255, 0.08)',
        timeVisible: true,
        secondsVisible: false,
      },
    });

    const candles = chart.addCandlestickSeries({
      upColor: '#30D158',
      downColor: '#FF453A',
      borderVisible: false,
      wickUpColor: '#30D158',
      wickDownColor: '#FF453A',
    });

    const ema20 = chart.addLineSeries({
      color: '#0A84FF',
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const ema52 = chart.addLineSeries({
      color: '#5E5CE6',
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const waveLine = chart.addLineSeries({
      color: '#FF9F0A',
      lineWidth: 2,
      lineStyle: LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: true,
    });

    const waveProjLine = chart.addLineSeries({
      color: '#64D2FF',
      lineWidth: 2,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: true,
    });

    const chUpper = chart.addLineSeries({
      color: 'rgba(191, 90, 242, 0.85)',
      lineWidth: 2,
      lineStyle: LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      autoscaleInfoProvider: () => null,
    });
    const chMid = chart.addLineSeries({
      color: 'rgba(191, 90, 242, 0.40)',
      lineWidth: 1,
      lineStyle: LineStyle.Dotted,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      autoscaleInfoProvider: () => null,
    });
    const chLower = chart.addLineSeries({
      color: 'rgba(191, 90, 242, 0.85)',
      lineWidth: 2,
      lineStyle: LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      autoscaleInfoProvider: () => null,
    });

    chartRef.current = chart;
    candleSeriesRef.current = candles;
    ema20SeriesRef.current = ema20;
    ema52SeriesRef.current = ema52;
    waveSeriesRef.current = waveLine;
    waveProjSeriesRef.current = waveProjLine;
    channelUpperRef.current = chUpper;
    channelMidRef.current = chMid;
    channelLowerRef.current = chLower;

    const ro = new ResizeObserver(() => {
      if (el && chartRef.current) {
        chartRef.current.applyOptions({
          width: el.clientWidth,
          height: el.clientHeight || 560,
        });
      }
    });
    ro.observe(el);

    const handleCrosshair = (param: { point?: { x: number; y: number } }) => {
      const zones = activeZonesRef.current;
      if (!param.point || zones.length === 0) {
        setHoveredZone(null);
        setHoverPos(null);
        return;
      }
      const price = candles.coordinateToPrice(param.point.y);
      if (price === null || !Number.isFinite(price)) {
        setHoveredZone(null);
        setHoverPos(null);
        return;
      }
      const hit = zones.find((z) => price >= z.low && price <= z.high) ?? null;
      if (!hit) {
        setHoveredZone(null);
        setHoverPos(null);
        return;
      }
      const cw = el.clientWidth || 720;
      const ch = el.clientHeight || 560;
      const cardW = 356;
      const cardH = 180;
      const pad = 16;
      const left =
        param.point.x + pad + cardW <= cw - 56
          ? param.point.x + pad
          : Math.max(10, param.point.x - cardW - pad);
      const top =
        param.point.y + pad + cardH <= ch - 28
          ? param.point.y + pad
          : Math.max(10, param.point.y - cardH - pad);
      setHoveredZone((prev) => (prev?.label === hit.label ? prev : hit));
      setHoverPos({ left: Math.round(left), top: Math.round(top) });
    };
    chart.subscribeCrosshairMove(handleCrosshair);

    return () => {
      chart.unsubscribeCrosshairMove(handleCrosshair);
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      ema20SeriesRef.current = null;
      ema52SeriesRef.current = null;
      waveSeriesRef.current = null;
      waveProjSeriesRef.current = null;
      channelUpperRef.current = null;
      channelMidRef.current = null;
      channelLowerRef.current = null;
      zoneSeriesRef.current = [];
      priceLinesRef.current = [];
    };
  }, []);

  // Push chart series updates
  useEffect(() => {
    const candleSeries = candleSeriesRef.current;
    const ema20Series = ema20SeriesRef.current;
    const ema52Series = ema52SeriesRef.current;
    const waveSeries = waveSeriesRef.current;
    const waveProjSeries = waveProjSeriesRef.current;
    const chUpper = channelUpperRef.current;
    const chMid = channelMidRef.current;
    const chLower = channelLowerRef.current;
    const chart = chartRef.current;
    if (!candleSeries || !ema20Series || !ema52Series || !waveSeries || !waveProjSeries || !chUpper || !chMid || !chLower || !chart || !chartData?.ok) return;

    candleSeries.setData(
      chartData.candles.map((c) => ({
        time: c.time as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    );
    ema20Series.setData(
      chartData.ema20.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })),
    );
    ema52Series.setData(
      chartData.ema52.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })),
    );

    const wavePivots = showWaveOverlay ? (chartData.wave_pivots ?? []) : [];
    waveSeries.setData(
      wavePivots.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })),
    );

    const projPath = showWaveOverlay && chartData.wave_projection ? chartData.wave_projection.path : [];
    waveProjSeries.setData(
      projPath.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })),
    );
    const projMarkers: SeriesMarker<Time>[] = projPath.slice(1).map((p, idx) => ({
      time: p.time as UTCTimestamp,
      position: idx === 0
        ? (chartData.wave_projection?.dir === 'DOWN' ? 'aboveBar' : 'belowBar')
        : (chartData.wave_projection?.dir === 'DOWN' ? 'belowBar' : 'aboveBar'),
      color: '#64D2FF',
      shape: 'circle',
      text: p.label,
    }));
    waveProjSeries.setMarkers(projMarkers);

    const ch = showChannel ? chartData.channel : null;
    chUpper.setData(ch ? ch.upper.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })) : []);
    chMid.setData(ch ? ch.mid.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })) : []);
    chLower.setData(ch ? ch.lower.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })) : []);

    const waveMarkers: SeriesMarker<Time>[] = wavePivots.map((p) => ({
      time: p.time as UTCTimestamp,
      position: p.kind === 'H' ? 'aboveBar' : 'belowBar',
      color: p.label.startsWith('浪') ? '#FF9F0A' : 'rgba(255, 159, 10, 0.78)',
      shape: p.kind === 'H' ? 'arrowDown' : 'arrowUp',
      text: p.label,
    }));

    const tradeMarkers: SeriesMarker<Time>[] = (chartData.markers ?? []).map((m) => ({
      time: m.time as UTCTimestamp,
      position: m.position,
      color: m.color,
      shape: m.shape,
      text: m.text,
    }));
    const mergedMarkers = [...tradeMarkers, ...waveMarkers].sort(
      (a, b) => Number(a.time) - Number(b.time),
    );
    candleSeries.setMarkers(mergedMarkers);

    // Clear old price lines & liquidity zone bands
    for (const pl of priceLinesRef.current) {
      candleSeries.removePriceLine(pl);
    }
    priceLinesRef.current = [];
    for (const zs of zoneSeriesRef.current) {
      try {
        chart.removeSeries(zs);
      } catch {
        // ignore already removed
      }
    }
    zoneSeriesRef.current = [];

    activeZonesRef.current = showLiquidityZones && chartData.zones ? chartData.zones : [];
    if (!showLiquidityZones) {
      setHoveredZone(null);
    }

    if (showLiquidityZones && chartData.zones && chartData.zones.length > 0 && chartData.candles.length >= 2) {
      const tStart = chartData.candles[0].time as UTCTimestamp;
      const tEnd = chartData.candles[chartData.candles.length - 1].time as UTCTimestamp;
      for (const z of chartData.zones) {
        const isRes = z.kind === 'resistance';
        const band = chart.addBaselineSeries({
          baseValue: { type: 'price', price: z.low },
          topLineColor: isRes ? 'rgba(255, 69, 58, 0.42)' : 'rgba(48, 209, 88, 0.42)',
          topFillColor1: isRes ? 'rgba(255, 69, 58, 0.14)' : 'rgba(48, 209, 88, 0.14)',
          topFillColor2: isRes ? 'rgba(255, 69, 58, 0.08)' : 'rgba(48, 209, 88, 0.08)',
          bottomLineColor: 'transparent',
          bottomFillColor1: 'transparent',
          bottomFillColor2: 'transparent',
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
          autoscaleInfoProvider: () => null,
        });
        band.setData([
          { time: tStart, value: z.high },
          { time: tEnd, value: z.high },
        ]);
        zoneSeriesRef.current.push(band);

        priceLinesRef.current.push(
          candleSeries.createPriceLine({
            price: z.low,
            color: isRes ? 'rgba(255, 69, 58, 0.30)' : 'rgba(48, 209, 88, 0.30)',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: z.label,
          }),
        );
      }
    }

    if (chartData.open_trade) {
      const tr = chartData.open_trade;
      const lastClose =
        chartData.candles.length > 0
          ? chartData.candles[chartData.candles.length - 1].close
          : tr.open_rate;
      const rDist = tr.stop_loss > 0 ? Math.abs(tr.open_rate - tr.stop_loss) : 0;
      const currentR =
        rDist > 0
          ? ((tr.is_short ? tr.open_rate - lastClose : lastClose - tr.open_rate) / rDist)
          : null;
      const rBadge =
        currentR !== null ? ` (${currentR >= 0 ? '+' : ''}${currentR.toFixed(2)}R)` : '';

      priceLinesRef.current.push(
        candleSeries.createPriceLine({
          price: tr.open_rate,
          color: '#30D158',
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: `入场价 #${tr.trade_id} ${tr.is_short ? '空' : '多'}${rBadge}`,
        }),
      );
      if (tr.stop_loss > 0) {
        priceLinesRef.current.push(
          candleSeries.createPriceLine({
            price: tr.stop_loss,
            color: '#FF453A',
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: '交易所硬止损 SL (-1R)',
          }),
        );
      }
      const be = tr.is_short ? tr.open_rate * 0.965 : tr.open_rate * 1.035;
      priceLinesRef.current.push(
        candleSeries.createPriceLine({
          price: be,
          color: '#0A84FF',
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: '保本线 BE',
        }),
      );
      if (rDist > 0) {
        const tp15 = tr.is_short ? tr.open_rate - 1.5 * rDist : tr.open_rate + 1.5 * rDist;
        const tp30 = tr.is_short ? tr.open_rate - 3.0 * rDist : tr.open_rate + 3.0 * rDist;
        if (tp15 > 0) {
          priceLinesRef.current.push(
            candleSeries.createPriceLine({
              price: tp15,
              color: 'rgba(48, 209, 88, 0.72)',
              lineWidth: 1,
              lineStyle: LineStyle.Dotted,
              axisLabelVisible: true,
              title: '1.5R 目标位',
            }),
          );
        }
        if (tp30 > 0) {
          priceLinesRef.current.push(
            candleSeries.createPriceLine({
              price: tp30,
              color: 'rgba(100, 210, 255, 0.78)',
              lineWidth: 1,
              lineStyle: LineStyle.Dotted,
              axisLabelVisible: true,
              title: '3.0R 目标位',
            }),
          );
        }
      }
    }

    if (showWaveOverlay && chartData.wave_targets) {
      const wt = chartData.wave_targets;
      if (wt.t1 > 0) {
        priceLinesRef.current.push(
          candleSeries.createPriceLine({
            price: wt.t1,
            color: 'rgba(255, 159, 10, 0.72)',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: `波浪T1 (${wt.dir === 'DOWN' ? '空' : '多'} 1.0x)`,
          }),
        );
      }
      if (wt.t1618 > 0) {
        priceLinesRef.current.push(
          candleSeries.createPriceLine({
            price: wt.t1618,
            color: 'rgba(255, 159, 10, 0.45)',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: '波浪T1.618',
          }),
        );
      }
    }

    if (showWaveOverlay && chartData.wave_projection) {
      const wp = chartData.wave_projection;
      if (wp.fib_618 > 0) {
        priceLinesRef.current.push(
          candleSeries.createPriceLine({
            price: wp.fib_618,
            color: 'rgba(100, 210, 255, 0.65)',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: 'Fib 0.618 (三角/锯齿分叉)',
          }),
        );
      }
      if (wp.fib_786 > 0) {
        priceLinesRef.current.push(
          candleSeries.createPriceLine({
            price: wp.fib_786,
            color: 'rgba(191, 90, 242, 0.55)',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: 'Fib 0.786 (平台深回撤)',
          }),
        );
      }
    }

    chart.priceScale('right').applyOptions({ autoScale: true });
    chart.timeScale().fitContent();
  }, [chartData, showWaveOverlay, showLiquidityZones, showChannel]);

  const activeTrade =
    portfolio?.open_trades.find((t) => t.pair === selectedPair) ?? null;

  const rawCfg = bias[selectedPair];
  const pairCfg: PairBiasConfig =
    rawCfg && 'bias' in rawCfg
      ? rawCfg
      : {
          bias: 'AUTO',
          mode: 'SWING',
          initial_layers: 1.0,
          add_layers: 0.5,
          max_layers: 2.0,
        };

  const wave = waves[selectedPair];
  const lastCandle = chartData?.candles[chartData.candles.length - 1];

  const handleQuickBias = async (patch: Partial<PairBiasConfig>) => {
    setSavingBias(true);
    try {
      await onSavePairBias(selectedPair, { ...pairCfg, ...patch });
    } finally {
      setSavingBias(false);
    }
  };

  return (
    <div className="flex flex-col xl:flex-row xl:items-start gap-4">
      {/* Main Fixed-Height Chart Workspace (never stretched by right drawer) */}
      <section className="flex-1 min-w-0 rounded-2xl bg-[#1C1C1E] border border-white/[0.08] flex flex-col overflow-hidden">
        {/* Chart Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-white/[0.06]">
          {/* Pair Selector */}
          <div className="flex items-center gap-1 flex-wrap">
            {SUPPORTED_PAIRS.map((pair) => {
              const sym = pairSymbol(pair);
              const active = pair === selectedPair;
              const hasPos = portfolio?.open_trades.some((t) => t.pair === pair);
              return (
                <button
                  key={pair}
                  type="button"
                  onClick={() => onSelectPair(pair)}
                  className={cn(
                    'relative inline-flex items-center gap-1.5 h-8 rounded-[9px] px-2.5 font-mono text-[12px] font-medium transition-colors border',
                    active
                      ? 'bg-[#2C2C2E] border-white/[0.14] text-white'
                      : 'bg-[#141416] border-white/[0.06] text-[rgba(235,235,245,0.58)] hover:text-white',
                  )}
                >
                  <span>{sym}</span>
                  {hasPos && <span className="h-1.5 w-1.5 rounded-full bg-[#30D158]" />}
                </button>
              );
            })}
          </div>

          {/* Timeframe, Wave Toggle & Refresh */}
          <div className="flex flex-wrap items-center gap-2">
            <SegmentedControl
              options={TIMEFRAME_OPTIONS}
              value={timeframe}
              onChange={setTimeframe}
              layoutId="terminal-tf"
              size="sm"
            />
            <button
              type="button"
              onClick={toggleWaveOverlay}
              title="切换波浪趋势折线与浪型拐点箭头"
              className={cn(
                'flex h-8 items-center gap-1.5 rounded-[9px] px-2.5 text-[12px] font-medium border transition-colors',
                showWaveOverlay
                  ? 'bg-[#FF9F0A]/18 border-[#FF9F0A]/45 text-[#FFB340]'
                  : 'bg-[#141416] border-white/[0.08] text-[rgba(235,235,245,0.58)] hover:text-white',
              )}
            >
              <Waves className="h-3.5 w-3.5" strokeWidth={1.7} />
              <span>波浪划线</span>
            </button>
            <button
              type="button"
              onClick={toggleLiquidityZones}
              title="切换支撑/阻力流动性色带区间"
              className={cn(
                'flex h-8 items-center gap-1.5 rounded-[9px] px-2.5 text-[12px] font-medium border transition-colors',
                showLiquidityZones
                  ? 'bg-[#30D158]/16 border-[#30D158]/40 text-[#5DE27B]'
                  : 'bg-[#141416] border-white/[0.08] text-[rgba(235,235,245,0.58)] hover:text-white',
              )}
            >
              <Layers className="h-3.5 w-3.5" strokeWidth={1.7} />
              <span>流动性区</span>
            </button>
            <button
              type="button"
              onClick={toggleChannel}
              title="切换窄通道 / 平行趋势通道画线"
              className={cn(
                'flex h-8 items-center gap-1.5 rounded-[9px] px-2.5 text-[12px] font-medium border transition-colors',
                showChannel
                  ? 'bg-[#BF5AF2]/18 border-[#BF5AF2]/45 text-[#DA8FFF]'
                  : 'bg-[#141416] border-white/[0.08] text-[rgba(235,235,245,0.58)] hover:text-white',
              )}
            >
              <GitCommitHorizontal className="h-3.5 w-3.5" strokeWidth={1.7} />
              <span>通道划线</span>
            </button>
            <button
              type="button"
              onClick={() => void loadCandles()}
              disabled={loading}
              aria-label="刷新 K 线"
              className="flex h-8 w-8 items-center justify-center rounded-[9px] bg-[#141416] border border-white/[0.08] text-[rgba(235,235,245,0.68)] hover:text-white"
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[#0A84FF]" strokeWidth={1.6} />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.6} />
              )}
            </button>
          </div>
        </div>

        {/* Sub-bar: Pair Title + Live Price + Overlay Legend */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 bg-[#141416] border-b border-white/[0.06] text-[11.5px]">
          <div className="flex items-center gap-2.5 font-mono tabular-nums">
            <span className="font-semibold text-white">{selectedPair}</span>
            <span className="text-[rgba(235,235,245,0.42)]">{timeframe.toUpperCase()}</span>
            {lastCandle && (
              <span className="font-semibold text-white">
                {formatPrice(lastCandle.close)}
              </span>
            )}
          </div>
          <div className="flex items-center gap-3.5 font-mono text-[11px] text-[rgba(235,235,245,0.62)]">
            <span className="flex items-center gap-1.5">
              <span className="h-[2px] w-3 bg-[#0A84FF]" /> Log-EMA20
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-[2px] w-3 bg-[#5E5CE6]" /> Log-EMA52
            </span>
            {showWaveOverlay && (
              <span className="flex items-center gap-1.5 text-[#FFB340]">
                <span className="h-[2px] w-3 bg-[#FF9F0A]" /> 波浪趋势
              </span>
            )}
            {showWaveOverlay && chartData?.wave_projection && (
              <span className="hidden sm:flex items-center gap-1.5 text-[#64D2FF]">
                <span className="h-[2px] w-3 border-t border-dashed border-[#64D2FF]" /> 未来a-b-c预演
              </span>
            )}
            {showWaveOverlay && chartData?.wave_projection?.triangle_detected && (
              <span className="rounded bg-[#FF9F0A]/18 border border-[#FF9F0A]/35 px-1.5 py-0.5 text-[10.5px] font-medium text-[#FFB340]">
                收敛三角 · 变盘预警
              </span>
            )}
            {showLiquidityZones && (
              <span className="hidden md:flex items-center gap-1.5 text-[rgba(235,235,245,0.72)]">
                <span className="h-2.5 w-3 rounded-[2px] bg-[#FF453A]/25 border border-[#FF453A]/50" /> 阻力区
                <span className="h-2.5 w-3 rounded-[2px] bg-[#30D158]/25 border border-[#30D158]/50 ml-1" /> 支撑区
              </span>
            )}
            {showChannel && chartData?.channel && (
              <span className="rounded bg-[#BF5AF2]/15 border border-[#BF5AF2]/35 px-1.5 py-0.5 text-[10.5px] font-medium text-[#DA8FFF]">
                {chartData.channel.label}
              </span>
            )}
            <span className="hidden sm:flex items-center gap-1.5">
              <span className="h-[2px] w-3 border-t border-dashed border-[#30D158]" /> Entry
            </span>
            <span className="hidden sm:flex items-center gap-1.5">
              <span className="h-[2px] w-3 border-t border-dashed border-[#FF453A]" /> SL
            </span>
          </div>
        </div>

        {/* Lightweight Charts Canvas + Zone Hover Rationale Inspector (fixed viewport height) */}
        <div className="relative h-[520px] xl:h-[calc(100vh-215px)] min-h-[480px] max-h-[680px] bg-[#09090B]">
          <div ref={containerRef} className="absolute inset-0 w-full h-full" />

          {showLiquidityZones && hoveredZone && (
            <div
              style={hoverPos ? { left: hoverPos.left, top: hoverPos.top } : undefined}
              className={cn(
                'pointer-events-none absolute z-20 w-[348px] max-w-[calc(100%-24px)] rounded-xl bg-[#1C1C1E]/95 backdrop-blur-md border border-white/[0.12] px-3.5 py-3 shadow-2xl space-y-2',
                !hoverPos && 'bottom-3 left-3',
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span
                    className={cn(
                      'h-2 w-2 rounded-full',
                      hoveredZone.kind === 'resistance' ? 'bg-[#FF453A]' : 'bg-[#30D158]',
                    )}
                  />
                  <span className="text-[12.5px] font-semibold text-white">
                    {hoveredZone.label}
                  </span>
                </div>
                {hoveredZone.strength && (
                  <span
                    className={cn(
                      'rounded-md px-1.5 py-0.5 text-[10.5px] font-semibold',
                      hoveredZone.kind === 'resistance'
                        ? 'bg-[#FF453A]/18 text-[#FF6961]'
                        : 'bg-[#30D158]/18 text-[#5DE27B]',
                    )}
                  >
                    强度 · {hoveredZone.strength}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] tabular-nums text-[rgba(235,235,245,0.78)]">
                <span>
                  区间 {formatPrice(hoveredZone.low)} ~ {formatPrice(hoveredZone.high)}
                </span>
                {typeof hoveredZone.dist_pct === 'number' && (
                  <span
                    className={
                      hoveredZone.dist_pct >= 0 ? 'text-[#FF6961]' : 'text-[#5DE27B]'
                    }
                  >
                    距现价 {hoveredZone.dist_pct >= 0 ? '+' : ''}
                    {hoveredZone.dist_pct.toFixed(2)}%
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5 text-[10.5px] font-mono text-[rgba(235,235,245,0.62)]">
                <span className="rounded bg-white/[0.06] px-1.5 py-0.5">
                  5K分形 ×{hoveredZone.fractal_hits ?? hoveredZone.touches}
                </span>
                {(hoveredZone.wave_hits ?? 0) > 0 && (
                  <span className="rounded bg-[#FF9F0A]/15 text-[#FFB340] px-1.5 py-0.5">
                    波浪主拐点 ×{hoveredZone.wave_hits}
                  </span>
                )}
                {hoveredZone.last_test && (
                  <span className="rounded bg-white/[0.06] px-1.5 py-0.5">
                    最近测试 {hoveredZone.last_test}
                  </span>
                )}
                <span className="rounded bg-white/[0.06] px-1.5 py-0.5">
                  厚度 ±0.35 ATR
                </span>
              </div>

              {hoveredZone.reason && (
                <p className="text-[11.5px] leading-relaxed text-[rgba(235,235,245,0.78)]">
                  {hoveredZone.reason}
                </p>
              )}
            </div>
          )}
        </div>

        {/* Interactive Zone Chips Bar (hover to inspect even when scrolled off-screen) */}
        {showLiquidityZones && chartData?.zones && chartData.zones.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 px-4 py-2 bg-[#141416] border-t border-white/[0.06]">
            <span className="text-[10.5px] text-[rgba(235,235,245,0.44)] mr-1">
              悬浮查看依据:
            </span>
            {chartData.zones.map((z) => (
              <span
                key={z.label}
                onMouseEnter={() => {
                  setHoverPos(null);
                  setHoveredZone(z);
                }}
                onMouseLeave={() => {
                  setHoveredZone(null);
                  setHoverPos(null);
                }}
                className={cn(
                  'cursor-default rounded-md px-2 py-0.5 text-[11px] font-mono tabular-nums border transition-colors',
                  z.kind === 'resistance'
                    ? 'bg-[#FF453A]/10 border-[#FF453A]/30 text-[#FF6961] hover:bg-[#FF453A]/20'
                    : 'bg-[#30D158]/10 border-[#30D158]/30 text-[#5DE27B] hover:bg-[#30D158]/20',
                )}
              >
                {z.label} · {formatPrice(z.low)}~{formatPrice(z.high)}
              </span>
            ))}
          </div>
        )}
      </section>

      {/* Right Inspector Drawer (320px on Desktop) */}
      <aside className="w-full xl:w-[320px] shrink-0 space-y-4">
        {/* 1. Active Pair Live Position */}
        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-[13px] font-semibold text-white">
              {pairSymbol(selectedPair)} 实盘持仓
            </div>
            <span className="text-[11px] text-[rgba(235,235,245,0.44)]">
              {pairName(selectedPair)}
            </span>
          </div>

          {activeTrade ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <span
                    className={cn(
                      'rounded-md px-2 py-0.5 text-[11px] font-semibold',
                      activeTrade.is_short
                        ? 'bg-[#FF453A]/15 text-[#FF453A]'
                        : 'bg-[#30D158]/15 text-[#30D158]',
                    )}
                  >
                    {activeTrade.is_short ? '做空' : '做多'} {activeTrade.leverage}x
                  </span>
                  <span className="rounded bg-[#141416] px-1.5 py-0.5 text-[10.5px] text-[rgba(235,235,245,0.72)]">
                    {formatEntryTag(activeTrade.enter_tag)}
                  </span>
                </div>
                <span
                  className={cn(
                    'font-mono text-[14px] font-semibold tabular-nums',
                    activeTrade.profit_abs >= 0 ? 'text-[#30D158]' : 'text-[#FF453A]',
                  )}
                >
                  {formatUsdt(activeTrade.profit_abs, true)} U
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2 rounded-xl bg-[#141416] border border-white/[0.06] p-2.5 font-mono text-[11.5px] tabular-nums">
                <div>
                  <div className="font-sans text-[10.5px] text-[rgba(235,235,245,0.44)]">
                    开仓价
                  </div>
                  <div className="text-white mt-0.5">{formatPrice(activeTrade.open_rate)}</div>
                </div>
                <div>
                  <div className="font-sans text-[10.5px] text-[rgba(235,235,245,0.44)]">
                    收益率
                  </div>
                  <div
                    className={cn(
                      'mt-0.5 font-semibold',
                      activeTrade.profit_pct >= 0 ? 'text-[#30D158]' : 'text-[#FF453A]',
                    )}
                  >
                    {formatPct(activeTrade.profit_pct)}
                  </div>
                </div>
                <div>
                  <div className="font-sans text-[10.5px] text-[rgba(235,235,245,0.44)]">
                    名义规模
                  </div>
                  <div className="text-white mt-0.5">
                    {(activeTrade.stake_amount * activeTrade.leverage).toFixed(1)} U
                  </div>
                </div>
                <div>
                  <div className="font-sans text-[10.5px] text-[rgba(235,235,245,0.44)]">
                    交易所硬止损
                  </div>
                  <div className="text-[#FF453A] mt-0.5">
                    {formatPrice(activeTrade.stop_loss_abs)}
                  </div>
                </div>
              </div>

              <RiskBar
                isShort={activeTrade.is_short}
                openRate={activeTrade.open_rate}
                currentRate={activeTrade.current_rate}
                stopLoss={activeTrade.stop_loss_abs}
              />

              <button
                type="button"
                onClick={() => onRequestForceExit(activeTrade)}
                className="w-full inline-flex items-center justify-center gap-1.5 h-8 rounded-[9px] bg-[#FF453A]/12 border border-[#FF453A]/30 text-[12px] font-medium text-[#FF453A] hover:bg-[#FF453A]/20 transition-colors"
              >
                <XCircle className="h-3.5 w-3.5" strokeWidth={1.6} />
                <span>市价平仓 #{activeTrade.trade_id}</span>
              </button>
            </div>
          ) : (
            <div className="rounded-xl bg-[#141416] border border-white/[0.06] py-5 px-3 text-center text-[12px] text-[rgba(235,235,245,0.48)]">
              {pairSymbol(selectedPair)} 当前空仓待机
            </div>
          )}
        </div>

        {/* 1.5 Macro 12H Zero-Axis & Vegas Tunnel Risk Anchors */}
        {chartData?.macro_anchors && (
          <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-semibold text-white">
                12H 归零轴 & 维加斯坐标
              </span>
              {chartData.macro_anchors['12h_zero_axis_status'] && (
                <span
                  className={cn(
                    'rounded-md px-1.5 py-0.5 text-[10.5px] font-medium',
                    chartData.macro_anchors['12h_zero_axis_status'].includes('多头')
                      ? 'bg-[#30D158]/15 text-[#5DE27B]'
                      : chartData.macro_anchors['12h_zero_axis_status'].includes('警戒')
                        ? 'bg-[#FF9F0A]/18 text-[#FFB340]'
                        : 'bg-[#FF453A]/15 text-[#FF6961]',
                  )}
                >
                  {chartData.macro_anchors['12h_zero_axis_status']}
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2 font-mono text-[11.5px] tabular-nums">
              <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-2.5 py-2">
                <div className="text-[10px] text-[rgba(235,235,245,0.44)]">12H EMA52 (大周期损)</div>
                <div className="text-[#FFB340] font-semibold mt-0.5">
                  {chartData.macro_anchors['12h_ema52']
                    ? formatPrice(chartData.macro_anchors['12h_ema52'])
                    : '--'}
                </div>
              </div>
              <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-2.5 py-2">
                <div className="text-[10px] text-[rgba(235,235,245,0.44)]">12H 3K 归零轴参考</div>
                <div className="text-[#FF6961] font-semibold mt-0.5">
                  {chartData.macro_anchors['12h_zero_axis_3bar']
                    ? formatPrice(chartData.macro_anchors['12h_zero_axis_3bar'])
                    : '--'}
                </div>
              </div>
              <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-2.5 py-2 col-span-2 flex items-center justify-between">
                <span className="text-[10.5px] text-[rgba(235,235,245,0.48)]">4H 维加斯隧道 (144~169)</span>
                <span className="text-white">
                  {chartData.macro_anchors['4h_vegas_144'] && chartData.macro_anchors['4h_vegas_169']
                    ? `${formatPrice(chartData.macro_anchors['4h_vegas_144'])} ~ ${formatPrice(chartData.macro_anchors['4h_vegas_169'])}`
                    : '--'}
                </span>
              </div>
              <div className="rounded-xl bg-[#141416] border border-white/[0.06] px-2.5 py-2 col-span-2 flex items-center justify-between">
                <span className="text-[10.5px] text-[rgba(235,235,245,0.48)]">12H MACD (DIF / DEA)</span>
                <span className="text-[rgba(235,235,245,0.82)]">
                  {typeof chartData.macro_anchors['12h_dif'] === 'number'
                    ? `${chartData.macro_anchors['12h_dif'] >= 0 ? '+' : ''}${chartData.macro_anchors['12h_dif'].toFixed(2)} / ${chartData.macro_anchors['12h_dea']?.toFixed(2) ?? '--'}`
                    : '--'}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* 2. Quick Bias & Engine Override */}
        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[13px] font-semibold text-white">
              <SlidersHorizontal className="h-3.5 w-3.5 text-[#0A84FF]" strokeWidth={1.6} />
              <span>快捷方向与引擎</span>
            </span>
            {savingBias && (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[#0A84FF]" strokeWidth={1.75} />
            )}
          </div>

          <div className="space-y-2.5">
            <div>
              <div className="mb-1.5 text-[11px] text-[rgba(235,235,245,0.46)]">交易方向</div>
              <SegmentedControl
                options={BIAS_OPTIONS}
                value={pairCfg.bias}
                onChange={(val) => void handleQuickBias({ bias: val })}
                layoutId={`inspector-bias-${selectedPair}`}
                size="sm"
                className="w-full"
                disabled={savingBias}
              />
            </div>

            <div>
              <div className="mb-1.5 text-[11px] text-[rgba(235,235,245,0.46)]">执行内核 (V40a)</div>
              <SegmentedControl
                options={MODE_OPTIONS}
                value={pairCfg.mode}
                onChange={(val) => void handleQuickBias({ mode: val })}
                layoutId={`inspector-mode-${selectedPair}`}
                size="sm"
                className="w-full"
                disabled={savingBias}
              />
            </div>

            <div className="flex items-center justify-between pt-1 text-[11px] font-mono text-[rgba(235,235,245,0.5)] tabular-nums">
              <span>首仓 {pairCfg.initial_layers} 层</span>
              <span>加仓 {pairCfg.add_layers} 层</span>
              <span>上限 {pairCfg.max_layers} 层</span>
            </div>
          </div>
        </div>

        {/* 3. 1D Log-Scale Wave Structure */}
        <div className="rounded-2xl bg-[#1C1C1E] border border-white/[0.08] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[13px] font-semibold text-white">
              <Waves className="h-3.5 w-3.5 text-[#0A84FF]" strokeWidth={1.6} />
              <span>1D 对数波浪结构</span>
            </span>
            {wave?.ok && wave.dir && (
              <span
                className={cn(
                  'inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold',
                  wave.dir === 'UP'
                    ? 'bg-[#30D158]/15 text-[#30D158]'
                    : 'bg-[#FF453A]/15 text-[#FF453A]',
                )}
              >
                {wave.dir === 'UP' ? (
                  <TrendingUp className="h-3 w-3" strokeWidth={1.8} />
                ) : (
                  <TrendingDown className="h-3 w-3" strokeWidth={1.8} />
                )}
                {wave.dir === 'UP' ? '上升浪' : '下跌浪'}
              </span>
            )}
          </div>

          {wave?.ok && wave.A && wave.B && wave.C ? (
            <div className="space-y-3">
              {wave.invalidated && (
                <div className="flex items-center gap-2 rounded-xl bg-[#FF453A]/15 border border-[#FF453A]/35 px-3 py-2 text-[11.5px] font-medium text-[#FF453A]">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
                  <span>现价已击穿失效位 C ({formatPrice(wave.invalid)})</span>
                </div>
              )}

              {/* A -> B -> C Pivot Strip */}
              <div className="grid grid-cols-3 gap-1.5 font-mono tabular-nums">
                {[
                  { label: 'A 拐点', pt: wave.A },
                  { label: 'B 拐点', pt: wave.B },
                  { label: 'C 失效位', pt: wave.C },
                ].map((item) => (
                  <div
                    key={item.label}
                    className="rounded-lg bg-[#141416] border border-white/[0.06] px-2 py-1.5"
                  >
                    <div className="font-sans text-[10px] text-[rgba(235,235,245,0.42)]">
                      {item.label}
                    </div>
                    <div className="text-[11.5px] font-semibold text-white mt-0.5">
                      {formatPrice(item.pt.price)}
                    </div>
                    <div className="text-[10px] text-[rgba(235,235,245,0.34)]">{item.pt.date}</div>
                  </div>
                ))}
              </div>

              {/* Target Ladder T1 / T2 / T3 */}
              <div className="space-y-1.5 font-mono text-[11.5px] tabular-nums">
                {[
                  { label: 'T1 · 1.000x', value: wave.t1, accent: 'text-[#0A84FF]' },
                  { label: 'T2 · 1.272x', value: wave.t2, accent: 'text-[#5E5CE6]' },
                  { label: 'T3 · 1.618x', value: wave.t3, accent: 'text-[#30D158]' },
                ].map((row) => {
                  const pct =
                    wave.last && row.value
                      ? ((row.value - wave.last) / wave.last) * 100
                      : null;
                  return (
                    <div
                      key={row.label}
                      className="flex items-center justify-between rounded-lg bg-[#141416] border border-white/[0.06] px-2.5 py-1.5"
                    >
                      <span className={cn('font-medium', row.accent)}>{row.label}</span>
                      <span className="flex items-center gap-2">
                        <span className="text-white font-semibold">{formatPrice(row.value)}</span>
                        {pct !== null && (
                          <span className="text-[10.5px] text-[rgba(235,235,245,0.46)] w-14 text-right">
                            {formatPct(pct)}
                          </span>
                        )}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="rounded-xl bg-[#141416] border border-white/[0.06] py-4 px-3 text-center text-[12px] text-[rgba(235,235,245,0.46)]">
              {wave?.error ?? '暂未形成标准 1D 三浪结构'}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
