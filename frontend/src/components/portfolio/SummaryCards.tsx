"use client";

import { useMemo } from "react";

import { ChangePct } from "@/components/common/ChangePct";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { fmtKRW, fmtKrwCompact, fmtUSD } from "@/lib/format";
import { changeColorClass, cn } from "@/lib/utils";
import { useQuotes } from "@/stores/quotes";
import type { BalanceSummary, Holding } from "@/types/api";

/** 요약 4카드: 총 평가액(실시간 보정) · 총 평가손익 · 보유 종목 수 · 환율 */
export function SummaryCards({
  summary,
  holdings,
  fx,
}: {
  summary: BalanceSummary;
  holdings: Holding[];
  fx: number | null;
}) {
  const { quotes } = useQuotes();

  // live 가격이 있는 종목만 재계산(qty × livePrice × 환율), 없는 종목은 서버 value_krw 그대로.
  const liveTotal = useMemo(() => {
    let total = 0;
    let hasLive = false;
    for (const h of holdings) {
      const live = quotes[h.code];
      if (live != null && (h.currency !== "USD" || fx != null)) {
        total += h.qty * live.price * (h.currency === "USD" ? (fx as number) : 1);
        hasLive = true;
      } else {
        total += h.value_krw ?? 0;
      }
    }
    return hasLive ? total : null;
  }, [holdings, quotes, fx]);

  const serverTotal = summary.total_value_krw;
  const isLiveAdjusted =
    liveTotal != null && serverTotal != null && Math.round(liveTotal) !== Math.round(serverTotal);
  const displayTotal = liveTotal ?? serverTotal;

  const krCount = holdings.filter((h) => h.market === "KR").length;
  const usCount = holdings.length - krCount;

  const pnl = summary.total_pnl_krw;

  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Card>
        <CardContent className="flex flex-col gap-1 p-4">
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-muted">총 평가액</span>
            {isLiveAdjusted ? <Badge variant="blue">실시간</Badge> : null}
          </div>
          <p className="tnum text-xl font-semibold text-fg">{fmtKRW(displayTotal)} 원</p>
          <p className="tnum text-xs text-muted">{fmtKrwCompact(displayTotal)}</p>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-1 p-4">
          <span className="text-xs text-muted">총 평가손익</span>
          <p className={cn("tnum text-xl font-semibold", changeColorClass(pnl))}>
            {pnl != null && pnl > 0 ? "+" : ""}
            {fmtKRW(pnl)} 원
          </p>
          <ChangePct value={summary.total_pnl_pct} className="text-xs" />
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-1 p-4">
          <span className="text-xs text-muted">보유 종목</span>
          <p className="tnum text-xl font-semibold text-fg">{holdings.length}개</p>
          <p className="tnum text-xs text-muted">
            KR {krCount} · US {usCount}
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-1 p-4">
          <span className="text-xs text-muted">환율</span>
          <p className="tnum text-xl font-semibold text-fg">{fmtUSD(fx)} 원/$</p>
          <p className="text-xs text-muted">USD/KRW</p>
        </CardContent>
      </Card>
    </div>
  );
}
