"use client";

import Link from "next/link";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import type { FlashItem } from "@/types/api";

function tsLabel(ts: string): string {
  // "2026-06-12T09:31:02" → "06.12 09:31"
  return `${ts.slice(5, 10).replace("-", ".")} ${ts.slice(11, 16)}`;
}

/** 텔레그램 속보 피드 — 출처 미검증 전제, 워치리스트 매핑·악재/호재 태깅 */
export function FlashFeed() {
  const { data, loading } = useApi<FlashItem[]>("/api/events/flashes?limit=25", {
    refreshMs: 30_000,
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>속보</CardTitle>
        <Badge variant="outline">텔레그램 · 미검증</Badge>
      </CardHeader>
      <CardContent>
        {loading && !data ? (
          <div className="space-y-2">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-8 w-full" />
            ))}
          </div>
        ) : !data || data.length === 0 ? (
          <EmptyState
            title="속보 없음"
            hint="TELEGRAM_CHANNELS 설정 + telegram_login.py 인증 후 수신됩니다"
          />
        ) : (
          <ul className="max-h-[360px] space-y-1.5 overflow-y-auto">
            {data.map((f) => (
              <li
                key={f.id}
                className={cn(
                  "border-l-2 py-1 pl-2",
                  f.sentiment === "악재" ? "border-l-up" : f.sentiment === "호재" ? "border-l-down" : "border-l-transparent",
                )}
              >
                <div className="flex items-start gap-2">
                  <span className="tnum mt-0.5 shrink-0 text-[10px] text-muted">{tsLabel(f.ts)}</span>
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-2 text-xs leading-relaxed text-fg/90" title={f.text}>
                      {f.summary ?? f.text}
                    </p>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1">
                      {f.sentiment && f.sentiment !== "중립" ? (
                        <Badge variant={f.sentiment === "악재" ? "red" : "blue"}>{f.sentiment}</Badge>
                      ) : null}
                      {f.codes.map((c) => (
                        <Link key={c} href={`/stock/${c}`}>
                          <Badge variant="outline">{c}</Badge>
                        </Link>
                      ))}
                      <span className="text-[10px] text-muted/70">{f.channel}</span>
                    </div>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
