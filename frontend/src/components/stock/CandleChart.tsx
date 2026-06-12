"use client";

import {
  createChart,
  LineStyle,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type LineData,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi } from "@/lib/hooks";
import { cn, isKrCode } from "@/lib/utils";
import { DEFAULT_INDICATORS, useLayout } from "@/stores/layout";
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

// lightweight-charts v4는 숫자 time을 UTC로 표시한다. 분봉은 KIS(한국장) 전용이라
// 표시용으로 KST(+9h, DST 없음) 만큼 시프트해서 넣는다. 데이터 자체는 표시 전용.
const KST_OFFSET_SEC = 9 * 3600;

/** 거래소 기준 오늘 날짜 (YYYY-MM-DD) — KR은 KST, US는 뉴욕 */
function exchangeToday(code: string): string {
  return new Date().toLocaleDateString("en-CA", {
    timeZone: isKrCode(code) ? "Asia/Seoul" : "America/New_York",
  });
}

function isoWeekKey(dateStr: string): string {
  const d = new Date(`${dateStr}T00:00:00Z`);
  const day = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - day);
  const yearStart = Date.UTC(d.getUTCFullYear(), 0, 1);
  const week = Math.ceil(((d.getTime() - yearStart) / 86400000 + 1) / 7);
  return `${d.getUTCFullYear()}-W${week}`;
}

/** 마지막 봉(lastTime)과 오늘이 같은 D/W/M 버킷인지 */
function sameBucket(tf: Tf, lastTime: string, today: string): boolean {
  if (tf === "D") return lastTime === today;
  if (tf === "M") return lastTime.slice(0, 7) === today.slice(0, 7);
  return isoWeekKey(lastTime) === isoWeekKey(today);
}

/* ---- 기술지표 계산 ---- */

const MA_DEFS = [
  { key: "ma5", label: "MA5", period: 5, color: "#f0a13f" },
  { key: "ma20", label: "MA20", period: 20, color: "#f04452" },
  { key: "ma60", label: "MA60", period: 60, color: "#41c4a4" },
  { key: "ma120", label: "MA120", period: 120, color: "#7a82ff" },
] as const;

const BB_COLOR = "#8b8f97";

function smaSeries(candles: CandlestickData[], period: number): LineData[] {
  const out: LineData[] = [];
  let sum = 0;
  for (let i = 0; i < candles.length; i++) {
    sum += candles[i].close;
    if (i >= period) sum -= candles[i - period].close;
    if (i >= period - 1) out.push({ time: candles[i].time, value: sum / period });
  }
  return out;
}

function bollingerSeries(
  candles: CandlestickData[],
  period = 20,
  mult = 2,
): { upper: LineData[]; lower: LineData[] } {
  const upper: LineData[] = [];
  const lower: LineData[] = [];
  for (let i = period - 1; i < candles.length; i++) {
    const window = candles.slice(i - period + 1, i + 1).map((c) => c.close);
    const mean = window.reduce((a, b) => a + b, 0) / period;
    const variance = window.reduce((a, b) => a + (b - mean) ** 2, 0) / period;
    const sd = Math.sqrt(variance);
    upper.push({ time: candles[i].time, value: mean + mult * sd });
    lower.push({ time: candles[i].time, value: mean - mult * sd });
  }
  return { upper, lower };
}

/** 메인 캔들차트 — lightweight-charts v4, 거래량 서브차트 + 실시간 마지막 캔들 갱신 */
export function CandleChart({ code }: { code: string }) {
  const [tf, setTf] = useState<Tf>("D");
  // US 종목은 분봉 미지원이 확정이므로 처음부터 비활성화
  const [minuteReason, setMinuteReason] = useState<string | null>(
    isKrCode(code) ? null : "KR_ONLY",
  );
  // App Router에서 동적 param만 바뀌면 리마운트되지 않으므로 code 변경 시 재평가
  useEffect(() => {
    setMinuteReason(isKrCode(code) ? null : "KR_ONLY");
    setTf("D");
  }, [code]);
  const { data, loading } = useApi<OhlcvResponse>(
    `/api/stocks/${encodeURIComponent(code)}/ohlcv?tf=${tf}&limit=500`,
  );

  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const lastCandleRef = useRef<CandlestickData | null>(null);
  const candlesRef = useRef<CandlestickData[]>([]);
  const indicatorSeriesRef = useRef<Record<string, ISeriesApi<"Line">>>({});
  const loadedTfRef = useRef<Tf | null>(null);
  const [chartReady, setChartReady] = useState(false);

  // 기술지표 온오프 (localStorage 영속)
  const storedIndicators = useLayout((s) => s.chartIndicators);
  const toggleIndicator = useLayout((s) => s.toggleIndicator);
  const indicators = { ...DEFAULT_INDICATORS, ...storedIndicators };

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
      candlesRef.current = [];
      indicatorSeriesRef.current = {};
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
      const time: Time = isMinute
        ? ((Number(c.time) + KST_OFFSET_SEC) as UTCTimestamp) // KST 표시 시프트
        : String(c.time);
      const open = c.open ?? c.close;
      const high = c.high ?? Math.max(open, c.close);
      const low = c.low ?? Math.min(open, c.close);
      candles.push({ time, open, high, low, close: c.close });
      volumes.push({ time, value: c.volume ?? 0, color: c.close >= open ? UP_VOL : DOWN_VOL });
    }
    candleSeries.setData(candles);
    volumeSeries.setData(volumes);
    lastCandleRef.current = candles.length > 0 ? { ...candles[candles.length - 1] } : null;
    candlesRef.current = candles;
    loadedTfRef.current = (data.tf as Tf) ?? null;
    chart.timeScale().fitContent();
  }, [data, chartReady]);

  // 기술지표 시리즈 관리 — 토글/데이터 변경 시 추가·제거·재계산
  useEffect(() => {
    const chart = chartRef.current;
    if (!chartReady || !chart) return;
    const candles = candlesRef.current;
    const seriesMap = indicatorSeriesRef.current;

    const ensureLine = (key: string, color: string, dashed = false): ISeriesApi<"Line"> => {
      if (!seriesMap[key]) {
        seriesMap[key] = chart.addLineSeries({
          color,
          lineWidth: 1,
          lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        });
      }
      return seriesMap[key];
    };
    const removeLine = (key: string) => {
      if (seriesMap[key]) {
        chart.removeSeries(seriesMap[key]);
        delete seriesMap[key];
      }
    };

    for (const def of MA_DEFS) {
      if (indicators[def.key] && candles.length >= def.period) {
        ensureLine(def.key, def.color).setData(smaSeries(candles, def.period));
      } else {
        removeLine(def.key);
      }
    }

    if (indicators.bb && candles.length >= 20) {
      const { upper, lower } = bollingerSeries(candles);
      ensureLine("bb_upper", BB_COLOR, true).setData(upper);
      ensureLine("bb_lower", BB_COLOR, true).setData(lower);
    } else {
      removeLine("bb_upper");
      removeLine("bb_lower");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, chartReady, JSON.stringify(indicators)]);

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
      // setData와 동일한 KST 시프트 적용 (표시용)
      const bucket = ((Math.floor(Date.now() / 60000) * 60 + KST_OFFSET_SEC)) as UTCTimestamp;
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

    if (last == null || typeof last.time !== "string") return;

    // 핵심: 마지막 히스토리 봉은 장중엔 '어제' 봉이다 (일봉 수집은 마감 후).
    // 같은 버킷일 때만 제자리 갱신하고, 날짜가 넘어갔으면 오늘 봉을 새로 만든다 —
    // 안 그러면 어제 OHLC가 실시간 가격으로 덮여 차트 히스토리가 오염된다.
    const today = exchangeToday(code);
    let next: CandlestickData;
    if (sameBucket(loadedTf, last.time, today)) {
      next = {
        ...last,
        close: price,
        high: Math.max(last.high, price),
        low: Math.min(last.low, price),
      };
    } else {
      const open = last.close; // 시가는 전봉 종가로 근사 — 다음 배치 수집 시 보정됨
      next = {
        time: today,
        open,
        high: Math.max(open, price),
        low: Math.min(open, price),
        close: price,
      };
    }
    lastCandleRef.current = next;
    candleSeries.update(next);
    if (loadedTf === "D" && quote.volume != null && volumeSeries) {
      volumeSeries.update({
        time: next.time,
        value: quote.volume,
        color: next.close >= next.open ? UP_VOL : DOWN_VOL,
      });
    }
  }, [quote, code]);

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
        {/* 기술지표 토글 */}
        <div className="mb-2 flex flex-wrap items-center gap-1">
          {MA_DEFS.map((def) => (
            <button
              key={def.key}
              type="button"
              onClick={() => toggleIndicator(def.key)}
              className={cn(
                "rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors",
                indicators[def.key] ? "bg-card-hover" : "text-muted/60 hover:text-muted",
              )}
              style={indicators[def.key] ? { color: def.color } : undefined}
            >
              {def.label}
            </button>
          ))}
          <button
            type="button"
            onClick={() => toggleIndicator("bb")}
            className={cn(
              "rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors",
              indicators.bb ? "bg-card-hover text-fg" : "text-muted/60 hover:text-muted",
            )}
            title="볼린저밴드 (20일, ±2σ)"
          >
            볼린저
          </button>
        </div>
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
