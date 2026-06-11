"use client";

import { ChangePct } from "@/components/common/ChangePct";
import { Sparkline } from "@/components/common/Sparkline";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtKRW } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { IndexCardT } from "@/types/api";

/** USDKRW만 소수 1자리, 나머지는 천단위 콤마 정수 */
function fmtIndexPrice(code: string, v: number | null): string {
  if (v == null || Number.isNaN(v)) return "—";
  if (code === "USDKRW") {
    return v.toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }
  return fmtKRW(v);
}

export function IndexCards() {
  const { data, loading } = useApi<IndexCardT[]>("/api/market/indices", { refreshMs: 30000 });

  if (loading && data == null) {
    return (
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-5">
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className="h-[92px]" />
        ))}
      </div>
    );
  }

  const cards = data ?? [];
  if (cards.length === 0) return null;

  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-5">
      {cards.map((card) => (
        <Card key={card.code}>
          <CardContent className="flex items-center justify-between gap-2 p-3">
            <div className="min-w-0">
              <p className="truncate text-xs text-muted">{card.name}</p>
              <p className="tnum text-lg font-semibold text-fg">
                {fmtIndexPrice(card.code, card.price)}
              </p>
              <ChangePct value={card.change_pct} className="text-xs" />
            </div>
            <Sparkline data={card.spark} width={80} height={32} />
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
