"use client";

import { ChangePct } from "@/components/common/ChangePct";
import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fmtPrice, fmtVolume } from "@/lib/format";
import { changeColorClass, cn } from "@/lib/utils";
import { useQuotes } from "@/stores/quotes";
import type { WsOrderBookLevel } from "@/types/api";

// CSS 변수 색상엔 Tailwind 알파 변환이 안 먹어서 rgba로 고정 (매도=파랑/매수=빨강 10~12%)
const ASK_BAR = "rgba(49, 130, 246, 0.12)";
const BID_BAR = "rgba(240, 68, 82, 0.12)";

function LevelRow({
  level,
  side,
  maxQty,
  currency,
}: {
  level: WsOrderBookLevel | undefined;
  side: "ask" | "bid";
  maxQty: number;
  currency: string;
}) {
  const pct = level != null && maxQty > 0 ? Math.min(100, (level.qty / maxQty) * 100) : 0;
  return (
    <div className="relative flex h-6 shrink-0 items-center justify-between overflow-hidden px-2">
      {/* 잔량 비례 배경 바 (절대배치 — 행 높이 고정으로 레이아웃 흔들림 없음) */}
      <div
        className="absolute inset-y-[3px] right-0 rounded-sm"
        style={{ width: `${pct}%`, backgroundColor: side === "ask" ? ASK_BAR : BID_BAR }}
      />
      <span className={cn("tnum relative text-xs", side === "ask" ? "text-down" : "text-up")}>
        {level != null ? fmtPrice(level.price, currency) : "—"}
      </span>
      <span className="tnum relative text-xs text-muted">
        {level != null ? fmtVolume(level.qty) : ""}
      </span>
    </div>
  );
}

/** 호가창: 매도 10단계(역순) / 현재가 / 매수 10단계 */
export function OrderBookPanel({
  code,
  currency,
  fallbackPrice,
  fallbackChange,
  fallbackChangePct,
}: {
  code: string;
  currency: string;
  fallbackPrice: number | null;
  fallbackChange: number | null;
  fallbackChangePct: number | null;
}) {
  const ob = useQuotes((s) => s.orderbooks[code]);
  const quote = useQuotes((s) => s.quotes[code]);

  const price = quote?.price ?? fallbackPrice;
  const change = quote?.change ?? fallbackChange;
  const changePct = quote?.change_pct ?? fallbackChangePct;

  const maxQty =
    ob != null
      ? Math.max(1, ...ob.asks.map((l) => l.qty), ...ob.bids.map((l) => l.qty))
      : 1;

  return (
    <Card>
      <CardHeader>
        <CardTitle>호가</CardTitle>
      </CardHeader>
      <CardContent className="px-2 pb-3">
        {ob == null ? (
          <EmptyState title="실시간 호가 없음" hint="KIS 키 설정 + 장중에 표시됩니다" />
        ) : (
          <div className="flex flex-col">
            {/* 매도: asks[9] → asks[0] (최우선 매도가가 중앙 근처) */}
            {Array.from({ length: 10 }, (_, i) => (
              <LevelRow
                key={`ask-${9 - i}`}
                level={ob.asks[9 - i]}
                side="ask"
                maxQty={maxQty}
                currency={currency}
              />
            ))}
            {/* 현재가 행 */}
            <div className="my-0.5 flex h-8 shrink-0 items-center justify-between rounded-md border-y border-border bg-card-hover px-2">
              <span className={cn("tnum text-sm font-bold", changeColorClass(change))}>
                {fmtPrice(price, currency)}
              </span>
              <ChangePct value={changePct} className="text-[11px]" />
            </div>
            {/* 매수: bids[0] → bids[9] */}
            {Array.from({ length: 10 }, (_, i) => (
              <LevelRow
                key={`bid-${i}`}
                level={ob.bids[i]}
                side="bid"
                maxQty={maxQty}
                currency={currency}
              />
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
