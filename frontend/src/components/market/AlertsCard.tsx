"use client";

import { Bell, X } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { apiDelete } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import type { AlertItem } from "@/types/api";

/** 등록된 알림 카드 — 생성은 AI 멘토 채팅으로 ("삼성전자 30만원 되면 알려줘") */
export function AlertsCard() {
  const { data, loading, refetch } = useApi<AlertItem[]>("/api/alerts", { refreshMs: 30_000 });

  const remove = async (id: number) => {
    try {
      await apiDelete(`/api/alerts/${id}`);
      refetch();
    } catch {
      /* 목록 폴링이 동기화 */
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>알림</CardTitle>
        <span className="text-[10px] text-muted">발동 시 토스트 + 텔레그램</span>
      </CardHeader>
      <CardContent>
        {loading && !data ? (
          <div className="space-y-2">
            {Array.from({ length: 3 }).map((_, i) => (
              <Skeleton key={i} className="h-9 w-full" />
            ))}
          </div>
        ) : !data || data.length === 0 ? (
          <EmptyState
            title="등록된 알림 없음"
            hint='AI 멘토에게 "삼성전자 30만원 되면 알려줘"라고 말해보세요'
          />
        ) : (
          <ul className="max-h-[300px] space-y-1.5 overflow-y-auto">
            {data.map((a) => (
              <li
                key={a.id}
                className={cn(
                  "flex items-center gap-2 rounded-lg border border-border px-2.5 py-1.5",
                  !a.active && "opacity-50",
                )}
              >
                <Bell size={13} className={a.active ? "shrink-0 text-accent" : "shrink-0 text-muted"} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs text-fg">
                    {a.code ? (
                      <Link href={`/stock/${a.code}`} className="font-medium hover:underline">
                        {a.name || a.code}
                      </Link>
                    ) : (
                      <span className="font-medium">워치리스트</span>
                    )}{" "}
                    — {a.rule_text}
                  </p>
                  <p className="truncate text-[10px] text-muted">
                    {a.active
                      ? a.memo || (a.repeating ? "반복" : "1회")
                      : `발동됨 ${a.triggered_at ? fmtDateTime(a.triggered_at) : ""}`}
                  </p>
                </div>
                {a.repeating && a.active ? <Badge variant="outline">반복</Badge> : null}
                <button
                  type="button"
                  onClick={() => void remove(a.id)}
                  className="shrink-0 text-muted hover:text-up"
                  title="삭제"
                >
                  <X size={13} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
