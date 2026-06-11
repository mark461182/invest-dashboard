"use client";

import { ChangePct } from "@/components/common/ChangePct";
import { PriceText } from "@/components/common/PriceText";
import { Badge } from "@/components/ui/badge";
import { fmtKrwCompact, fmtPrice } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { changeColorClass, cn } from "@/lib/utils";
import { useQuotes } from "@/stores/quotes";
import type { FxResponse, StockDetail } from "@/types/api";

/** 종목 상세 헤더: 종목명 + 실시간 현재가 + 52주 밴드 위치 */
export function StockHeader({ detail }: { detail: StockDetail }) {
  const quote = useQuotes((s) => s.quotes[detail.code]);
  const isUsd = detail.currency === "USD";
  const { data: fx } = useApi<FxResponse>(isUsd ? "/api/market/fx" : null);

  // live quote 우선, 없으면 일봉 종가
  const price = quote?.price ?? detail.close;
  const change = quote?.change ?? detail.change;
  const changePct = quote?.change_pct ?? detail.change_pct;

  const low = detail.low_52w;
  const high = detail.high_52w;
  const hasBand = price != null && low != null && high != null && high > low;
  const pos = hasBand ? Math.max(0, Math.min(100, ((price - low) / (high - low)) * 100)) : 0;

  return (
    <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-border bg-card px-5 py-4">
      <div>
        <div className="flex items-center gap-2">
          <h1 className="text-lg font-bold text-fg">{detail.name}</h1>
          <Badge variant="outline">{detail.market}</Badge>
          <span className="tnum text-xs text-muted">{detail.code}</span>
        </div>
        <div className="mt-1.5 flex flex-wrap items-baseline gap-2">
          <PriceText
            value={price}
            currency={detail.currency}
            colorBy={change}
            dir={quote?.dir}
            seq={quote?.seq}
            className="text-2xl font-bold"
          />
          <ChangePct value={changePct} className="text-base" />
          {change != null && (
            <span className={cn("tnum text-base", changeColorClass(change))}>
              {change > 0 ? "+" : change < 0 ? "-" : ""}
              {fmtPrice(Math.abs(change), detail.currency)}
            </span>
          )}
          {isUsd && fx != null && price != null && (
            <span className="tnum text-sm text-muted">≈ {fmtKrwCompact(price * fx.usdkrw)}원</span>
          )}
        </div>
      </div>

      <div className="flex flex-col items-end gap-1.5">
        <span className="text-xs text-muted">52주 밴드</span>
        {hasBand ? (
          <div className="flex items-center gap-2">
            <span className="tnum text-xs text-down">{fmtPrice(low, detail.currency)}</span>
            <div className="relative h-1.5 w-60 rounded bg-card-hover">
              <div
                className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-bg bg-fg"
                style={{ left: `${pos}%` }}
              />
            </div>
            <span className="tnum text-xs text-up">{fmtPrice(high, detail.currency)}</span>
          </div>
        ) : (
          <span className="text-xs text-muted">—</span>
        )}
        <span className="text-[11px] text-muted">기준일 {detail.updated_date ?? "—"}</span>
      </div>
    </div>
  );
}
