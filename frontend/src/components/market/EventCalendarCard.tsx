"use client";

import { GraduationCap, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { findIndicatorGuide } from "@/lib/indicators";
import { useChatUI } from "@/stores/chat";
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

/** 경제지표 설명 모달 — 가이드 사전에 있으면 표시, 없으면 멘토에게 위임 */
function IndicatorModal({ ev, onClose }: { ev: EconomicEvent; onClose: () => void }) {
  const askMentor = useChatUI((s) => s.askMentor);
  const guide = findIndicatorGuide(ev.event);

  const askAndClose = () => {
    askMentor(`'${ev.event}' 지표가 뭔지, 이번 발표 결과를 어떻게 해석해야 하는지 알려줘`);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div
        className="w-full max-w-md rounded-xl border border-border bg-card p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-fg">{guide?.name ?? ev.event}</h3>
            <p className="tnum mt-0.5 text-xs text-muted">
              {fmtDate(ev.date)} {ev.time ? `${ev.time} (한국시간)` : ""} {ev.country ? `· ${ev.country}` : ""}
            </p>
          </div>
          <button type="button" onClick={onClose} className="text-muted hover:text-fg">
            <X size={16} />
          </button>
        </div>

        {(ev.actual != null || ev.estimate != null || ev.prev != null) && (
          <div className="tnum mt-3 grid grid-cols-3 gap-2 text-center text-xs">
            <div className="rounded-lg bg-card-hover p-2">
              <p className="text-muted">발표</p>
              <p className="mt-0.5 font-bold text-fg">{ev.actual ?? "—"}</p>
            </div>
            <div className="rounded-lg bg-card-hover p-2">
              <p className="text-muted">예상</p>
              <p className="mt-0.5 font-bold text-fg">{ev.estimate ?? "—"}</p>
            </div>
            <div className="rounded-lg bg-card-hover p-2">
              <p className="text-muted">이전</p>
              <p className="mt-0.5 font-bold text-fg">{ev.prev ?? "—"}</p>
            </div>
          </div>
        )}

        {guide ? (
          <div className="mt-4 space-y-2.5 text-xs leading-relaxed">
            <p>
              <span className="font-semibold text-fg">무엇? </span>
              <span className="text-muted">{guide.what}</span>
            </p>
            <p>
              <span className="font-semibold text-fg">왜 중요? </span>
              <span className="text-muted">{guide.why}</span>
            </p>
            <p>
              <span className="font-semibold text-fg">읽는 법: </span>
              <span className="text-muted">{guide.reading}</span>
            </p>
          </div>
        ) : (
          <p className="mt-4 text-xs text-muted">이 지표는 가이드에 없어요 — 멘토에게 물어보세요.</p>
        )}

        <button
          type="button"
          onClick={askAndClose}
          className="mt-4 flex w-full items-center justify-center gap-1.5 rounded-lg bg-accent/15 py-2 text-xs font-medium text-accent hover:bg-accent/25"
        >
          <GraduationCap size={14} />
          멘토에게 이번 발표 해석 물어보기
        </button>
      </div>
    </div>
  );
}

export function EventCalendarCard() {
  const router = useRouter();
  const { data, loading } = useApi<CalendarResponse>("/api/events/calendar", {
    refreshMs: 300000,
  });
  const [selected, setSelected] = useState<EconomicEvent | null>(null);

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
      body = <EmptyState title="다가오는 일정 없음" />;
    } else {
      body = (
        <div className="max-h-[420px] space-y-3 overflow-y-auto pr-1">
          {groupByDate(items).map((group) => (
            <div key={group.date}>
              <p className="mb-1 text-xs font-medium text-muted">
                {fmtDate(group.date)} ({weekdayKo(group.date)})
              </p>
              <ul className="space-y-1">
                {group.items.map((it, i) =>
                  it.kind === "earnings" ? (
                    <li key={`${group.date}-e-${i}`}>
                      <button
                        type="button"
                        onClick={() => router.push(`/stock/${it.ev.symbol}`)}
                        className="flex w-full items-center gap-2 rounded-md px-1 py-0.5 text-left text-sm hover:bg-card-hover"
                        title={it.ev.kst_label || undefined}
                      >
                        <Badge>실적</Badge>
                        <span className="font-medium text-fg">{it.ev.symbol}</span>
                        {it.ev.kst_label ? (
                          <span className="min-w-0 flex-1 truncate text-[10px] text-muted">{it.ev.kst_label}</span>
                        ) : null}
                        {it.ev.eps_estimate != null ? (
                          <span className="tnum shrink-0 text-xs text-muted">
                            EPS 예상 {it.ev.eps_estimate.toFixed(2)}
                          </span>
                        ) : null}
                      </button>
                    </li>
                  ) : (
                    <li key={`${group.date}-m-${i}`}>
                      <button
                        type="button"
                        onClick={() => setSelected(it.ev)}
                        className="flex w-full items-center gap-2 rounded-md px-1 py-0.5 text-left text-sm hover:bg-card-hover"
                      >
                        {it.ev.impact === "high" ? <Badge variant="red">중요</Badge> : null}
                        {it.ev.time ? <span className="tnum shrink-0 text-[10px] text-muted">{it.ev.time}</span> : null}
                        <span className="min-w-0 flex-1 truncate text-fg">{it.ev.event}</span>
                        {it.ev.country ? (
                          <span className="shrink-0 text-xs text-muted">{it.ev.country}</span>
                        ) : null}
                      </button>
                    </li>
                  ),
                )}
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
        <CardTitle>다가오는 일정</CardTitle>
        <span className="text-[10px] text-muted">2주 · 한국시간 · 클릭=상세</span>
      </CardHeader>
      <CardContent>{body}</CardContent>
      {selected ? <IndicatorModal ev={selected} onClose={() => setSelected(null)} /> : null}
    </Card>
  );
}
