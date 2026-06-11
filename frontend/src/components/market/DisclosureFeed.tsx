"use client";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import type { DisclosureItem } from "@/types/api";

export function DisclosureFeed() {
  const { data, loading } = useApi<DisclosureItem[]>("/api/events/disclosures?limit=30", {
    refreshMs: 60000,
  });

  const items = data ?? [];

  return (
    <Card>
      <CardHeader>
        <CardTitle>공시</CardTitle>
      </CardHeader>
      <CardContent>
        {loading && data == null ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-7" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState title="공시 데이터 없음" hint="DART_API_KEY 설정 시 수집됩니다" />
        ) : (
          <ul className="max-h-96 space-y-1 overflow-y-auto pr-1">
            {items.map((d) => (
              <li
                key={d.rcept_no}
                className={cn(
                  "flex items-center gap-2 border-l-2 py-1.5 pl-2",
                  d.is_bad ? "border-l-up" : "border-l-transparent",
                )}
              >
                <span className="tnum shrink-0 text-xs text-muted">{fmtDate(d.rcept_dt)}</span>
                <span className="shrink-0 text-sm font-medium text-fg">{d.corp_name}</span>
                <a
                  href={d.url}
                  target="_blank"
                  rel="noreferrer"
                  className="min-w-0 flex-1 truncate text-sm text-fg hover:underline"
                  title={d.title}
                >
                  {d.title}
                </a>
                {d.tags.map((tag) => (
                  <Badge key={tag} variant="red" className="shrink-0">
                    {tag}
                  </Badge>
                ))}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
