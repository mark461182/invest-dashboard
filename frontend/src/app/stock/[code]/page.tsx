"use client";

import { useState } from "react";

import { EmptyState } from "@/components/common/EmptyState";
import { CandleChart } from "@/components/stock/CandleChart";
import { DisclosuresTab } from "@/components/stock/DisclosuresTab";
import { DrawdownTab } from "@/components/stock/DrawdownTab";
import { FundamentalsTab } from "@/components/stock/FundamentalsTab";
import { InvestorsTab } from "@/components/stock/InvestorsTab";
import { NewsTab } from "@/components/stock/NewsTab";
import { OrderBookPanel } from "@/components/stock/OrderBookPanel";
import { StockHeader } from "@/components/stock/StockHeader";
import { TradeTicker } from "@/components/stock/TradeTicker";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useApi } from "@/lib/hooks";
import { useRealtimeContext } from "@/lib/ws";
import type { StockDetail } from "@/types/api";

const TAB_DEFS = [
  { value: "fundamentals", label: "펀더멘탈" },
  { value: "investors", label: "수급" },
  { value: "drawdown", label: "Drawdown" },
  { value: "disclosures", label: "공시" },
  { value: "news", label: "뉴스" },
] as const;

type TabValue = (typeof TAB_DEFS)[number]["value"];

export default function StockDetailPage({ params }: { params: { code: string } }) {
  const code = decodeURIComponent(params.code);
  const { data: detail, error, loading } = useApi<StockDetail>(
    `/api/stocks/${encodeURIComponent(code)}`,
  );
  // 종목 상세 컨텍스트: 호가까지 구독
  useRealtimeContext("detail", [code], true);

  const [tab, setTab] = useState<TabValue>("fundamentals");
  // 열린 적 있는 탭 기록 → 처음 열릴 때만 마운트(fetch), 이후엔 hidden으로 유지
  const [opened, setOpened] = useState<TabValue[]>(["fundamentals"]);

  const handleTab = (v: string) => {
    const next = v as TabValue;
    setTab(next);
    setOpened((prev) => (prev.includes(next) ? prev : [...prev, next]));
  };

  if (loading && !detail) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-24 w-full" />
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
          <Skeleton className="h-[500px] w-full" />
          <div className="flex flex-col gap-4">
            <Skeleton className="h-[320px] w-full" />
            <Skeleton className="h-[180px] w-full" />
          </div>
        </div>
        <Skeleton className="h-[300px] w-full" />
      </div>
    );
  }

  if (!detail) {
    return (
      <EmptyState
        title="종목을 찾을 수 없어요"
        hint={error ? `종목 코드를 확인해 주세요 (${code})` : code}
      />
    );
  }

  return (
    // key={code}: 종목 간 이동 시 전체 리마운트 — 차트 lastCandle/탭 상태/분봉
    // 비활성 사유 등이 이전 종목 것으로 남는 교차 오염 방지
    <div key={code} className="space-y-4">
      <StockHeader detail={detail} />

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <CandleChart code={code} />
        <div className="flex min-w-0 flex-col gap-4">
          <OrderBookPanel
            code={code}
            currency={detail.currency}
            fallbackPrice={detail.close}
            fallbackChange={detail.change}
            fallbackChangePct={detail.change_pct}
          />
          <TradeTicker code={code} currency={detail.currency} />
        </div>
      </div>

      <div>
        <Tabs value={tab} onValueChange={handleTab}>
          <TabsList>
            {TAB_DEFS.map((t) => (
              <TabsTrigger key={t.value} value={t.value}>
                {t.label}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <div className="mt-3">
          {opened.includes("fundamentals") && (
            <div className={tab === "fundamentals" ? undefined : "hidden"}>
              <FundamentalsTab code={code} />
            </div>
          )}
          {opened.includes("investors") && (
            <div className={tab === "investors" ? undefined : "hidden"}>
              <InvestorsTab code={code} />
            </div>
          )}
          {opened.includes("drawdown") && (
            <div className={tab === "drawdown" ? undefined : "hidden"}>
              <DrawdownTab code={code} />
            </div>
          )}
          {opened.includes("disclosures") && (
            <div className={tab === "disclosures" ? undefined : "hidden"}>
              <DisclosuresTab code={code} />
            </div>
          )}
          {opened.includes("news") && (
            <div className={tab === "news" ? undefined : "hidden"}>
              <NewsTab code={code} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
