"use client";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CalendarResponse, EarningsEvent, EconomicEvent } from "@/types/api";

type CalItem =
  | { date: string; kind: "earnings"; ev: EarningsEvent }
  | { date: string; kind: "economic"; ev: EconomicEvent };

const WEEKDAYS_KO = ["일", "월", "화", "수", "목", "금", "토"];

function weekdayKo(dateStr: string): string {
  const d = new Date(`${dateStr}T00:00:00`);
  if (Number.isNaN(d.getTime())) return "";
  return WEEKDAYS_KO[d.getDay()];
}

function groupByDate(items: CalItem[]): { date: string; items: CalItem[] }[] {
  const groups: { date: string; items: CalItem[] }[] = [];
  for (const it of items) {
    const last = groups[groups.length - 1];
    if (last && last.date === it.date) {
      last.items.push(it);
    } else {
      groups.push({ date: it.date, items: [it] });
    }
  }
  return groups;
}

export function EventCalendarCard() {
  const { data, loading } = useApi<CalendarResponse>("/api/events/calendar", {
    refreshMs: 300000,
  });

  let body: React.ReactNode;

  if (loading && data == null) {
    body = (
      <div className="space-y-2">
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className="h-8" />
        ))}
      </div>
    );
  } else if (data == null || (!data.available.earnings && !data.available.economic)) {
    body = <EmptyState title="일정 데이터 없음" hint="FINNHUB_API_KEY 설정 시 표시됩니다" />;
  } else {
    const items: CalItem[] = [
      ...data.earnings.map<CalItem>((ev) => ({ date: ev.date, kind: "earnings", ev })),
      ...data.economic.map<CalItem>((ev) => ({ date: ev.date, kind: "economic", ev })),
    ].sort((a, b) => a.date.localeCompare(b.date));

    if (items.length === 0) {
      body = <EmptyState title="이번 주 일정 없음" />;
    } else {
      body = (
        <div className="max-h-[420px] space-y-3 overflow-y-auto pr-1">
          {groupByDate(items).map((group) => (
            <div key={group.date}>
              <p className="mb-1 text-xs font-medium text-muted">
                {fmtDate(group.date)} ({weekdayKo(group.date)})
              </p>
              <ul className="space-y-1">
                {group.items.map((it, i) => (
                  <li key={`${group.date}-${it.kind}-${i}`} className="flex items-center gap-2 text-sm">
                    {it.kind === "earnings" ? (
                      <>
                        <Badge>실적</Badge>
                        <span className="font-medium text-fg">{it.ev.symbol}</span>
                        {it.ev.eps_estimate != null ? (
                          <span className="tnum text-xs text-muted">
                            EPS 예상 {it.ev.eps_estimate.toFixed(2)}
                          </span>
                        ) : null}
                      </>
                    ) : (
                      <>
                        {it.ev.impact === "high" ? <Badge variant="red">중요</Badge> : null}
                        <span className="min-w-0 flex-1 truncate text-fg">{it.ev.event}</span>
                        {it.ev.country ? (
                          <span className="shrink-0 text-xs text-muted">{it.ev.country}</span>
                        ) : null}
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      );
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>이번 주 일정</CardTitle>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}
