"use client";

import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fmtPrice, fmtVolume } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useQuotes } from "@/stores/quotes";

/** "HHMMSS" → "HH:MM:SS" */
function fmtHms(ts: string): string {
  if (!ts || ts.length < 6) return ts || "—";
  return `${ts.slice(0, 2)}:${ts.slice(2, 4)}:${ts.slice(4, 6)}`;
}

/** 실시간 체결 리스트 (최근 25건) */
export function TradeTicker({ code, currency }: { code: string; currency: string }) {
  const trades = useQuotes((s) => s.trades[code]);
  const recent = (trades ?? []).slice(0, 25);

  return (
    <Card>
      <CardHeader>
        <CardTitle>체결</CardTitle>
      </CardHeader>
      <CardContent className="px-2 pb-3">
        {recent.length === 0 ? (
          <EmptyState title="체결 데이터 없음" hint="장중 + KIS 키 필요" />
        ) : (
          <div className="max-h-[320px] overflow-y-auto">
            <div className="flex h-5 items-center justify-between px-2 text-[11px] text-muted">
              <span>시간</span>
              <span>가격</span>
              <span>수량</span>
            </div>
            {recent.map((t, i) => (
              <div
                key={`${t.ts}-${i}`}
                className="flex h-6 shrink-0 items-center justify-between px-2 text-xs"
              >
                <span className="tnum text-muted">{fmtHms(t.ts)}</span>
                <span
                  className={cn(
                    "tnum",
                    t.side === "buy" ? "text-up" : t.side === "sell" ? "text-down" : "text-muted",
                  )}
                >
                  {fmtPrice(t.price, currency)}
                </span>
                <span className="tnum text-muted">{fmtVolume(t.qty)}</span>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
