"use client";

import { Area, AreaChart, ResponsiveContainer, YAxis } from "recharts";

import { ChangePct } from "@/components/common/ChangePct";
import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi } from "@/lib/hooks";
import type { VolatilityCardT } from "@/types/api";

const TONE = "#f0a13f";

export function VolatilityCards() {
  const { data, loading } = useApi<VolatilityCardT[]>("/api/market/volatility", {
    refreshMs: 300000,
  });

  if (loading && data == null) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Skeleton className="h-44" />
        <Skeleton className="h-44" />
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
      {cards.map((card) => (
        <Card key={card.code}>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              {card.name}
              {card.proxy ? <Badge variant="outline">대체지표</Badge> : null}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex items-baseline gap-2">
              <span className="tnum text-2xl font-bold text-fg">
                {card.value == null ? "—" : card.value.toFixed(2)}
              </span>
              <ChangePct value={card.change_pct} className="text-sm" />
            </div>
            <div className="mt-2">
              <ResponsiveContainer width="100%" height={60}>
                <AreaChart data={card.history} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
                  <defs>
                    <linearGradient id={`vol-grad-${card.code}`} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={TONE} stopOpacity={0.25} />
                      <stop offset="100%" stopColor={TONE} stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <YAxis hide domain={["auto", "auto"]} />
                  <Area
                    type="monotone"
                    dataKey="close"
                    stroke={TONE}
                    strokeWidth={1.5}
                    fill={`url(#vol-grad-${card.code})`}
                    dot={false}
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            <p className="mt-2 text-xs text-muted">공포 구간 = 매수 후보 스크리닝 신호</p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
