"use client";

import { EmptyState } from "@/components/common/EmptyState";
import { AllocationCharts } from "@/components/portfolio/AllocationCharts";
import { HoldingsTable } from "@/components/portfolio/HoldingsTable";
import { SummaryCards } from "@/components/portfolio/SummaryCards";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi } from "@/lib/hooks";
import { useRealtimeContext } from "@/lib/ws";
import type { BalanceResponse } from "@/types/api";

export default function PortfolioPage() {
  const { data, error, loading } = useApi<BalanceResponse>("/api/portfolio/balance", {
    refreshMs: 5000,
  });

  const holdings = data?.holdings ?? [];
  const codes = holdings.map((h) => h.code);
  useRealtimeContext("portfolio", codes);

  if (loading && data == null) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-7 w-40" />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-[104px]" />
          ))}
        </div>
        <Skeleton className="h-72" />
        <div className="grid gap-3 md:grid-cols-2">
          <Skeleton className="h-[300px]" />
          <Skeleton className="h-[300px]" />
        </div>
      </div>
    );
  }

  if (data == null) {
    return (
      <div className="flex flex-col gap-2">
        <h1 className="text-lg font-semibold text-fg">포트폴리오</h1>
        <EmptyState title="잔고를 불러오지 못했어요" hint="백엔드 서버 상태를 확인하세요" />
        {error ? <p className="text-center text-xs text-up">{error}</p> : null}
      </div>
    );
  }

  if (data.source === "none") {
    return (
      <div className="flex flex-col gap-2">
        <h1 className="text-lg font-semibold text-fg">포트폴리오</h1>
        <EmptyState
          title="연동된 계좌가 없어요"
          hint=".env에 TOSS_CLIENT_ID/SECRET 또는 KIS_APP_KEY/SECRET을 설정하세요"
        />
        {data.error ? <p className="text-center text-xs text-up">{data.error}</p> : null}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-lg font-semibold text-fg">포트폴리오</h1>
        <Badge variant="outline">{data.source === "toss" ? "토스증권" : "KIS"}</Badge>
        {data.error ? (
          <span className="text-xs text-up" title={data.error}>
            토스 연동 실패 → KIS 잔고로 대체 중
          </span>
        ) : null}
      </div>

      <SummaryCards summary={data.summary} holdings={holdings} fx={data.fx_usdkrw} />

      {holdings.length === 0 ? (
        <EmptyState title="보유 종목이 없어요" />
      ) : (
        <>
          <HoldingsTable holdings={holdings} fx={data.fx_usdkrw} />
          <AllocationCharts holdings={holdings} />
        </>
      )}
    </div>
  );
}
