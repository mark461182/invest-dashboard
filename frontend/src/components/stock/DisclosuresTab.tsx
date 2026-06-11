"use client";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtDate } from "@/lib/format";
import { isKrCode } from "@/lib/utils";
import { useApi } from "@/lib/hooks";
import type { DisclosureItem } from "@/types/api";

/** 종목 상세 — 공시 탭 (OpenDART, 악재 키워드 빨간 태그) */
export function DisclosuresTab({ code }: { code: string }) {
  const { data, loading } = useApi<DisclosureItem[]>(
    `/api/stocks/${encodeURIComponent(code)}/disclosures?limit=30`,
  );

  if (loading && !data) {
    return (
      <Card>
        <CardContent className="space-y-2 pt-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-8 w-full" />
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
          <EmptyState
            title="공시 없음"
            hint={
              isKrCode(code)
                ? "DART_API_KEY 설정 시 수집됩니다"
                : "미국 종목은 공시 대신 뉴스 탭을 보세요"
            }
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardContent className="pt-4">
        <ul className="max-h-[420px] space-y-1 overflow-y-auto">
          {items.map((d) => (
            <li
              key={d.rcept_no}
              className={`flex items-start gap-2 border-l-2 py-1.5 pl-2 ${
                d.is_bad ? "border-l-up" : "border-l-transparent"
              }`}
            >
              <span className="tnum mt-0.5 shrink-0 text-xs text-muted">{fmtDate(d.rcept_dt)}</span>
              <div className="min-w-0 flex-1">
                <a
                  href={d.url}
                  target="_blank"
                  rel="noreferrer"
                  className="block truncate text-sm text-fg hover:underline"
                  title={d.title}
                >
                  {d.title}
                </a>
                {d.tags.length > 0 ? (
                  <span className="mt-0.5 flex flex-wrap gap-1">
                    {d.tags.map((t) => (
                      <Badge key={t} variant="red">
                        {t}
                      </Badge>
                    ))}
                  </span>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
