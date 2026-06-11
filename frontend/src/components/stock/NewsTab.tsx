"use client";

import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtDateTime } from "@/lib/format";
import { isKrCode } from "@/lib/utils";
import { useApi } from "@/lib/hooks";
import type { NewsItemT } from "@/types/api";

/** 종목 상세 — 뉴스 탭 (Finnhub company news, 미국 종목 전용) */
export function NewsTab({ code }: { code: string }) {
  const kr = isKrCode(code);
  // 한국 종목은 fetch 자체를 생략 (path=null → 대기)
  const { data, loading } = useApi<NewsItemT[]>(
    kr ? null : `/api/stocks/${encodeURIComponent(code)}/news?limit=20`,
  );

  if (kr) {
    return (
      <Card>
        <CardContent>
          <EmptyState title="한국 종목 뉴스는 미지원" hint="공시 탭을 활용하세요" />
        </CardContent>
      </Card>
    );
  }

  if (loading && !data) {
    return (
      <Card>
        <CardContent className="space-y-2 pt-4">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </CardContent>
      </Card>
    );
  }

  const items = data ?? [];
  if (items.length === 0) {
    return (
      <Card>
        <CardContent>
          <EmptyState title="뉴스 없음" hint="FINNHUB_API_KEY 설정 시 표시됩니다" />
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardContent className="pt-4">
        <ul className="max-h-[420px] space-y-3 overflow-y-auto">
          {items.map((n) => (
            <li key={n.id} className="min-w-0">
              <a
                href={n.url}
                target="_blank"
                rel="noreferrer"
                className="line-clamp-2 text-sm text-fg hover:underline"
              >
                {n.headline}
              </a>
              <p className="mt-0.5 text-xs text-muted">
                {[n.source, fmtDateTime(n.datetime)].filter(Boolean).join(" · ")}
              </p>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
