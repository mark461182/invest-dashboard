"use client";

import { Area, AreaChart, ResponsiveContainer, YAxis } from "recharts";

import { ChangePct } from "@/components/common/ChangePct";
import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi } from "@/lib/hooks";
import type { VolatilityCardT } from "@/types/api";

const GREEN = "#41c4a4";
const ORANGE = "#f0a13f";
const RED = "#f04452";

interface GaugeSpec {
  warn: number; // 주의 시작
  fear: number; // 공포 시작
  max: number; // 게이지 우측 끝
}

/** VIX와 실현변동성(스케일이 더 큼)에 다른 구간 적용 */
function gaugeSpec(card: VolatilityCardT): GaugeSpec {
  return card.proxy ? { warn: 30, fear: 50, max: 90 } : { warn: 15, fear: 25, max: 50 };
}

function zoneOf(value: number, spec: GaugeSpec): { label: string; color: string; desc: string } {
  if (value < spec.warn) return { label: "안정", color: GREEN, desc: "시장이 차분한 상태" };
  if (value < spec.fear) return { label: "주의", color: ORANGE, desc: "불안이 커지는 중" };
  return { label: "공포", color: RED, desc: "공포 구간 — 역발상 매수 후보 스크리닝 신호" };
}

/** 자동차 계기판식 수평 게이지: 초록→주황→빨강 존 + 현재 위치 마커 */
function VolGauge({ value, spec }: { value: number; spec: GaugeSpec }) {
  const pct = (v: number) => `${Math.min(100, Math.max(0, (v / spec.max) * 100))}%`;
  const markerLeft = pct(value);
  return (
    <div className="mt-3">
      <div className="relative h-2.5 w-full overflow-hidden rounded-full">
        <div className="absolute inset-y-0 left-0 bg-[#41c4a4]/70" style={{ width: pct(spec.warn) }} />
        <div
          className="absolute inset-y-0 bg-[#f0a13f]/70"
          style={{ left: pct(spec.warn), width: `calc(${pct(spec.fear)} - ${pct(spec.warn)})` }}
        />
        <div className="absolute inset-y-0 bg-[#f04452]/70" style={{ left: pct(spec.fear), right: 0 }} />
        {/* 현재 위치 마커 */}
        <div
          className="absolute top-1/2 h-4 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white shadow-[0_0_4px_rgba(0,0,0,0.8)]"
          style={{ left: markerLeft }}
        />
      </div>
      <div className="tnum mt-1 flex justify-between text-[10px] text-muted/80">
        <span>0</span>
        <span style={{ marginLeft: `calc(${pct(spec.warn)} - 12%)` }}>{spec.warn} 주의</span>
        <span>{spec.fear} 공포</span>
        <span>{spec.max}+</span>
      </div>
    </div>
  );
}

export function VolatilityCards() {
  const { data, loading } = useApi<VolatilityCardT[]>("/api/market/volatility", {
    refreshMs: 300000,
  });

  if (loading && data == null) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Skeleton className="h-52" />
        <Skeleton className="h-52" />
      </div>
    );
  }

  const cards = data ?? [];
  if (cards.length === 0) {
    return (
      <Card>
        <CardContent className="pt-4">
          <EmptyState title="변동성 데이터 없음" hint="잠시 후 다시 시도해주세요" />
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      {cards.map((card) => {
        const spec = gaugeSpec(card);
        const zone = card.value != null ? zoneOf(card.value, spec) : null;
        return (
          <Card key={card.code}>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {card.name}
                {card.proxy ? <Badge variant="outline">대체지표</Badge> : null}
              </CardTitle>
              {zone ? (
                <span
                  className="rounded-md px-2 py-0.5 text-xs font-bold"
                  style={{ color: zone.color, backgroundColor: `${zone.color}22` }}
                >
                  {zone.label}
                </span>
              ) : null}
            </CardHeader>
            <CardContent>
              <div className="flex items-baseline gap-2">
                <span className="tnum text-2xl font-bold" style={{ color: zone?.color ?? "var(--fg)" }}>
                  {card.value == null ? "—" : card.value.toFixed(2)}
                </span>
                <ChangePct value={card.change_pct} className="text-sm" />
              </div>

              {card.value != null ? <VolGauge value={card.value} spec={spec} /> : null}

              <div className="mt-2">
                <ResponsiveContainer width="100%" height={48}>
                  <AreaChart data={card.history} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
                    <defs>
                      <linearGradient id={`vol-grad-${card.code}`} x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={zone?.color ?? ORANGE} stopOpacity={0.25} />
                        <stop offset="100%" stopColor={zone?.color ?? ORANGE} stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <YAxis hide domain={["auto", "auto"]} />
                    <Area
                      type="monotone"
                      dataKey="close"
                      stroke={zone?.color ?? ORANGE}
                      strokeWidth={1.5}
                      fill={`url(#vol-grad-${card.code})`}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-muted">
                {zone ? zone.desc : ""}
                {card.proxy
                  ? " · 실현변동성은 VIX보다 수치가 크게 나오는 경향이 있어 구간을 넓게 잡았어요"
                  : ""}
              </p>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
