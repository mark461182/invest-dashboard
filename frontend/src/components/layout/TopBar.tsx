"use client";

import Link from "next/link";
import { useMemo } from "react";

import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { useChatUI } from "@/stores/chat";
import type { CalendarResponse, MarketStatus } from "@/types/api";

import { SearchBox } from "./SearchBox";

function ddayOf(dateStr: string): number {
  const now = new Date();
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const target = new Date(`${dateStr}T00:00:00Z`).getTime();
  if (Number.isNaN(target)) return 999;
  return Math.round((target - today) / 86400000);
}

interface DdayChip {
  key: string;
  label: string;
  dday: number;
  symbol: string | null; // 실적이면 종목, 지표면 null
  event: string | null;
}

function shortEvent(name: string): string {
  // 긴 지표명을 칩에 맞게 축약
  const lower = name.toLowerCase();
  if (lower.includes("cpi")) return "CPI";
  if (lower.includes("ppi")) return "PPI";
  if (lower.includes("pce")) return "PCE";
  if (lower.includes("fomc") || lower.includes("fed interest") || lower.includes("rate decision")) return "FOMC";
  if (lower.includes("nonfarm") || lower.includes("payrolls")) return "고용보고서";
  if (lower.includes("jobless")) return "실업수당";
  if (lower.includes("gdp")) return "GDP";
  if (lower.includes("retail sales")) return "소매판매";
  return name.length > 12 ? `${name.slice(0, 12)}…` : name;
}

/** 다가오는 일정 D-day 칩 (7일 내, 최대 3개) — 항상 보이는 상단바에 표시 */
function DdayChips() {
  const askMentor = useChatUI((s) => s.askMentor);
  const { data } = useApi<CalendarResponse>("/api/events/calendar", { refreshMs: 300_000 });

  const chips = useMemo<DdayChip[]>(() => {
    if (!data) return [];
    const all: DdayChip[] = [
      ...data.earnings.map((ev) => ({
        key: `e-${ev.symbol}-${ev.date}`,
        label: `${ev.symbol} 실적`,
        dday: ddayOf(ev.date),
        symbol: ev.symbol,
        event: null,
      })),
      ...data.economic
        .filter((ev) => ev.impact === "high" || /cpi|fomc|payroll|gdp|pce/i.test(ev.event))
        .map((ev) => ({
          key: `m-${ev.event}-${ev.date}`,
          label: shortEvent(ev.event),
          dday: ddayOf(ev.date),
          symbol: null,
          event: ev.event,
        })),
    ];
    return all
      .filter((c) => c.dday >= 0 && c.dday <= 7)
      .sort((a, b) => a.dday - b.dday)
      .slice(0, 3);
  }, [data]);

  if (chips.length === 0) return null;

  return (
    <div className="hidden items-center gap-1.5 md:flex">
      {chips.map((c) => {
        const urgent = c.dday <= 1;
        const cls = cn(
          "tnum flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors",
          urgent ? "bg-up/15 text-up" : "bg-card-hover text-muted hover:text-fg",
        );
        const ddayLabel = c.dday === 0 ? "D-Day" : `D-${c.dday}`;
        return c.symbol ? (
          <Link key={c.key} href={`/stock/${c.symbol}`} className={cls} title="종목 페이지로 이동">
            {c.label} <span className="font-bold">{ddayLabel}</span>
          </Link>
        ) : (
          <button
            key={c.key}
            type="button"
            onClick={() => askMentor(`'${c.event}' 지표가 곧 발표되는데, 뭘 보는 지표고 어떻게 대비해야 해?`)}
            className={cls}
            title="멘토에게 물어보기"
          >
            {c.label} <span className="font-bold">{ddayLabel}</span>
          </button>
        );
      })}
    </div>
  );
}

export function TopBar() {
  const { data: status } = useApi<MarketStatus>("/api/market/status", { refreshMs: 60_000 });

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-border px-3 md:gap-3 md:px-5">
      <SearchBox className="min-w-0 flex-1 md:flex-none" />
      <div className="flex min-w-0 items-center gap-3">
        <DdayChips />
        <div className="flex shrink-0 items-center gap-2 text-[11px] text-muted md:gap-3 md:text-xs">
          <span>
            KRX{" "}
            <span className={status?.krx_open ? "text-up" : "text-muted"}>
              {status?.krx_open ? "장중" : "장마감"}
            </span>
          </span>
          <span className="text-border">|</span>
          <span>
            US{" "}
            <span className={status?.us_open ? "text-up" : "text-muted"}>
              {status?.us_open ? "장중" : "장마감"}
            </span>
          </span>
        </div>
      </div>
    </header>
  );
}
