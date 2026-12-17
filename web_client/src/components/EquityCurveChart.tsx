import { useEffect, useRef } from 'react';
import { createChart, ColorType, type IChartApi, type ISeriesApi, type UTCTimestamp } from 'lightweight-charts';
import type { LinePoint } from '@/types';

interface EquityCurveChartProps {
  data: LinePoint[];
  height?: number;
  compact?: boolean;
}

export function EquityCurveChart({ data, height = 220, compact = false }: EquityCurveChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<'Area'> | null>(null);
  const hasData = data.length > 0;

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !hasData) return;

    const chart = createChart(el, {
      width: el.clientWidth || 320,
      height,
      layout: {
        background: { type: ColorType.Solid, color: compact ? 'transparent' : '#141416' },
        textColor: 'rgba(235, 235, 245, 0.56)',
        fontFamily: '"SF Mono", "JetBrains Mono", ui-monospace, monospace',
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { visible: !compact, color: 'rgba(255, 255, 255, 0.04)' },
        horzLines: { visible: !compact, color: 'rgba(255, 255, 255, 0.04)' },
      },
      rightPriceScale: {
        visible: !compact,
        borderColor: 'rgba(255, 255, 255, 0.08)',
        scaleMargins: compact ? { top: 0.14, bottom: 0.1 } : { top: 0.12, bottom: 0.12 },
      },
      timeScale: {
        visible: !compact,
        borderColor: 'rgba(255, 255, 255, 0.08)',
        timeVisible: true,
        secondsVisible: false,
        fixLeftEdge: true,
        fixRightEdge: true,
      },
      handleScroll: !compact,
      handleScale: !compact,
      crosshair: {
        vertLine: { visible: !compact, color: 'rgba(255,255,255,0.2)', labelBackgroundColor: '#2C2C2E' },
        horzLine: { visible: !compact, color: 'rgba(255,255,255,0.2)', labelBackgroundColor: '#2C2C2E' },
      },
    });

    const isPositive =
      data.length >= 2 ? data[data.length - 1].value >= data[0].value : true;
    const strokeColor = isPositive ? '#30D158' : '#FF453A';

    const series = chart.addAreaSeries({
      lineColor: strokeColor,
      topColor: isPositive ? 'rgba(48, 209, 88, 0.24)' : 'rgba(255, 69, 58, 0.22)',
      bottomColor: 'rgba(0, 0, 0, 0.0)',
      lineWidth: 2,
      priceLineVisible: !compact,
      lastValueVisible: !compact,
    });

    chartRef.current = chart;
    seriesRef.current = series;

    const ro = new ResizeObserver(() => {
      if (el && chartRef.current) {
        chartRef.current.applyOptions({ width: el.clientWidth });
        chartRef.current.timeScale().fitContent();
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, [height, compact, hasData]);

  useEffect(() => {
    const series = seriesRef.current;
    const chart = chartRef.current;
    if (!series || !chart || !hasData) return;

    const isPositive =
      data.length >= 2 ? data[data.length - 1].value >= data[0].value : true;
    series.applyOptions({
      lineColor: isPositive ? '#30D158' : '#FF453A',
      topColor: isPositive ? 'rgba(48, 209, 88, 0.24)' : 'rgba(255, 69, 58, 0.22)',
    });

    const formatted = data.map((p) => ({
      time: p.time as UTCTimestamp,
      value: p.value,
    }));
    series.setData(formatted);
    chart.timeScale().fitContent();
  }, [data, hasData]);

  if (!hasData) {
    return (
      <div
        style={{ height }}
        className="flex items-center justify-center rounded-xl bg-[#141416] border border-white/[0.06] text-[12px] text-[rgba(235,235,245,0.42)]"
      >
        暂无已平仓净值数据
      </div>
    );
  }

  return <div ref={containerRef} style={{ height }} className="w-full" />;
}
