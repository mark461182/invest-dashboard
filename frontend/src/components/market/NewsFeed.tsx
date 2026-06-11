"use client";

import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { NewsItemT } from "@/types/api";

export function NewsFeed() {
  const { data, loading } = useApi<NewsItemT[]>("/api/events/news?limit=20", {
    refreshMs: 300000,
  });

  const items = data ?? [];

  return (
    <Card>
      <CardHeader>
        <CardTitle>뉴스</CardTitle>
      </CardHeader>
      <CardContent>
        {loading && data == null ? (
          <div className="space-y-2">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-10" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            title="뉴스 없음"
            hint="FINNHUB_API_KEY 설정 + 워치리스트에 미국 종목 필요"
          />
        ) : (
          <ul className="max-h-96 space-y-2.5 overflow-y-auto pr-1">
            {items.map((n, i) => (
              <li key={`${n.id}-${i}`}>
                <a
                  href={n.url}
                  target="_blank"
                  rel="noreferrer"
                  className="line-clamp-2 text-sm text-fg hover:underline"
                  title={n.headline}
                >
                  {n.headline}
                </a>
                <p className="mt-0.5 text-xs text-muted">
                  {[n.symbol, n.source, fmtDateTime(n.datetime)].filter(Boolean).join(" · ")}
                </p>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
