"use client";

import {
  createChart,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi } from "@/lib/hooks";
import { cn, isKrCode } from "@/lib/utils";
import { useQuotes } from "@/stores/quotes";
import type { OhlcvResponse } from "@/types/api";

type Tf = "m" | "D" | "W" | "M";

const TF_BUTTONS: { value: Tf; label: string }[] = [
  { value: "m", label: "분" },
  { value: "D", label: "일" },
  { value: "W", label: "주" },
  { value: "M", label: "월" },
];

const UP = "#f04452";
const DOWN = "#3182f6";
const UP_VOL = "#f0445233";
const DOWN_VOL = "#3182f633";
const CHART_HEIGHT = 440;

function reasonLabel(reason: string | null): string {
  if (reason === "KIS_KEYS_REQUIRED") return "KIS 키 필요";
  if (reason === "KR_ONLY") return "한국 종목만 지원";
  return "분봉 미지원";
}

/** 메인 캔들차트 — lightweight-charts v4, 거래량 서브차트 + 실시간 마지막 캔들 갱신 */
export function CandleChart({ code }: { code: string }) {
  const [tf, setTf] = useState<Tf>("D");
  // US 종목은 분봉 미지원이 확정이므로 처음부터 비활성화
  const [minuteReason, setMinuteReason] = useState<string | null>(
    isKrCode(code) ? null : "KR_ONLY",
  );
  const { data, loading } = useApi<OhlcvResponse>(
    `/api/stocks/${encodeURIComponent(code)}/ohlcv?tf=${tf}&limit=500`,
  );

  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const lastCandleRef = useRef<CandlestickData | null>(null);
  const loadedTfRef = useRef<Tf | null>(null);
  const [chartReady, setChartReady] = useState(false);

  const quote = useQuotes((s) => s.quotes[code]);

  // 차트 생성 1회 + ResizeObserver 폭 동기화 + cleanup
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = createChart(el, {
      width: el.clientWidth || 600,
      height: CHART_HEIGHT,
      layout: { background: { color: "transparent" }, textColor: "#8b8f97", fontSize: 11 },
      grid: { vertLines: { color: "#1d1f24" }, horzLines: { color: "#1d1f24" } },
      rightPriceScale: { borderColor: "#26282c" },
      timeScale: { borderColor: "#26282c" },
    });
    // 한국식 색상: 상승=빨강, 하락=파랑 (기본값 override 필수)
    const candle = chart.addCandlestickSeries({
      upColor: UP,
      borderUpColor: UP,
      wickUpColor: UP,
      downColor: DOWN,
      borderDownColor: DOWN,
      wickDownColor: DOWN,
    });
    const volume = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    chart.priceScale("").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });

    chartRef.current = chart;
    candleRef.current = candle;
    volumeRef.current = volume;
    setChartReady(true);

    const ro = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width && chartRef.current) {
        chartRef.current.applyOptions({ width: Math.floor(width) });
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      candleRef.current = null;
      volumeRef.current = null;
      lastCandleRef.current = null;
      loadedTfRef.current = null;
      setChartReady(false);
    };
  }, []);

  // 분봉 미지원 응답 → 버튼 비활성화 + 일봉으로 복귀
  useEffect(() => {
    if (data != null && data.tf === "m" && !data.available) {
      setMinuteReason(data.reason ?? "KIS_KEYS_REQUIRED");
      setTf((t) => (t === "m" ? "D" : t));
    }
  }, [data]);

  // OHLCV 데이터 반영 (시간축은 응답의 tf 기준으로 변환 — 로컬 tf와 어긋남 방지)
  useEffect(() => {
    const chart = chartRef.current;
    const candleSeries = candleRef.current;
    const volumeSeries = volumeRef.current;
    if (!chartReady || !chart || !candleSeries || !volumeSeries || data == null) return;

    const isMinute = data.tf === "m";
    chart.timeScale().applyOptions({ timeVisible: isMinute, secondsVisible: false });

    const candles: CandlestickData[] = [];
    const volumes: HistogramData[] = [];
    for (const c of data.candles) {
      if (c.close == null) continue;
      const time: Time = isMinute ? (Number(c.time) as UTCTimestamp) : String(c.time);
      const open = c.open ?? c.close;
      const high = c.high ?? Math.max(open, c.close);
      const low = c.low ?? Math.min(open, c.close);
      candles.push({ time, open, high, low, close: c.close });
      volumes.push({ time, value: c.volume ?? 0, color: c.close >= open ? UP_VOL : DOWN_VOL });
    }
    candleSeries.setData(candles);
    volumeSeries.setData(volumes);
    lastCandleRef.current = candles.length > 0 ? { ...candles[candles.length - 1] } : null;
    loadedTfRef.current = (data.tf as Tf) ?? null;
    chart.timeScale().fitContent();
  }, [data, chartReady]);

  // 실시간 시세 → 마지막 캔들 갱신, 분봉은 60초 버킷 신규 캔들 생성
  useEffect(() => {
    if (quote == null) return;
    const candleSeries = candleRef.current;
    const volumeSeries = volumeRef.current;
    const loadedTf = loadedTfRef.current;
    if (!candleSeries || loadedTf == null) return;

    const price = quote.price;
    const last = lastCandleRef.current;

    if (loadedTf === "m") {
      const bucket = (Math.floor(Date.now() / 60000) * 60) as UTCTimestamp;
      if (last != null && typeof last.time === "number" && last.time >= bucket) {
        const next: CandlestickData = {
          ...last,
          close: price,
          high: Math.max(last.high, price),
          low: Math.min(last.low, price),
        };
        lastCandleRef.current = next;
        candleSeries.update(next);
      } else {
        const next: CandlestickData = {
          time: bucket,
          open: price,
          high: price,
          low: price,
          close: price,
        };
        lastCandleRef.current = next;
        candleSeries.update(next);
        volumeSeries?.update({ time: bucket, value: 0, color: UP_VOL });
      }
      return;
    }

    if (last == null) return;
    const next: CandlestickData = {
      ...last,
      close: price,
      high: Math.max(last.high, price),
      low: Math.min(last.low, price),
    };
    lastCandleRef.current = next;
    candleSeries.update(next);
    if (loadedTf === "D" && quote.volume != null && volumeSeries) {
      volumeSeries.update({
        time: last.time,
        value: quote.volume,
        color: next.close >= next.open ? UP_VOL : DOWN_VOL,
      });
    }
  }, [quote]);

  const empty = !loading && data != null && data.available && data.candles.length === 0;

  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>차트</CardTitle>
        <div className="flex items-center gap-1 rounded-lg border border-border bg-bg p-1">
          {TF_BUTTONS.map((t) => {
            const disabled = t.value === "m" && minuteReason != null;
            return (
              <button
                key={t.value}
                type="button"
                disabled={disabled}
                title={disabled ? reasonLabel(minuteReason) : undefined}
                onClick={() => setTf(t.value)}
                className={cn(
                  "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                  tf === t.value ? "bg-card-hover text-fg" : "text-muted hover:text-fg",
                  disabled && "cursor-not-allowed opacity-40 hover:text-muted",
                )}
              >
                {t.label}
              </button>
            );
          })}
        </div>
      </CardHeader>
      <CardContent>
        <div className="relative">
          <div ref={containerRef} className="w-full" style={{ height: CHART_HEIGHT }} />
          {loading && data == null && (
            <div className="absolute inset-0 z-10">
              <Skeleton className="h-full w-full" />
            </div>
          )}
          {empty && (
            <div className="absolute inset-0 z-10 flex items-center justify-center bg-card">
              <EmptyState title="차트 데이터 없음" hint="일봉 수집 후 표시됩니다" />
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
