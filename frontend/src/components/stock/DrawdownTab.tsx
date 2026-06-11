"use client";

import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import type { DrawdownResponse } from "@/types/api";

const AXIS_TICK = { fill: "#8b8f97", fontSize: 11 };
const AXIS_LINE = { stroke: "#26282c" };
const TOOLTIP_STYLE = {
  backgroundColor: "#17181c",
  border: "1px solid #26282c",
  borderRadius: 8,
  fontSize: 12,
};

/** Drawdown 탭 — 전고점 대비 낙폭 차트 + 이벤트별 회복 소요일 테이블 */
export function DrawdownTab({ code }: { code: string }) {
  const { data, error, loading } = useApi<DrawdownResponse>(
    `/api/stocks/${encodeURIComponent(code)}/drawdown`,
  );

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-[280px] w-full" />
        <Skeleton className="h-[200px] w-full" />
      </div>
    );
  }
  if (!data) {
    return <EmptyState title="Drawdown 로드 실패" hint={error ?? undefined} />;
  }

  const dd = data.current_dd_pct;
  const nearHigh = dd != null && dd >= -0.5;
  const deep = dd != null && dd <= -10;
  const minDd =
    data.series.length > 0 ? Math.min(...data.series.map((p) => p.dd_pct)) : -10;
  // peak_date 최신순
  const events = [...data.events].sort((a, b) => b.peak_date.localeCompare(a.peak_date));

  return (
    <div className="space-y-4">
      <div className="inline-flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-1.5">
        <span className="text-xs text-muted">현재 낙폭</span>
        <span
          className={cn(
            "tnum text-sm font-bold",
            dd == null || nearHigh ? "text-muted" : deep ? "text-up" : "text-fg",
          )}
        >
          {dd == null ? "—" : `${dd.toFixed(1)}%`}
        </span>
        {nearHigh && <span className="text-xs text-muted">신고점 부근</span>}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>전고점 대비 낙폭 (5년)</CardTitle>
        </CardHeader>
        <CardContent>
          {data.series.length === 0 ? (
            <EmptyState title="시계열 데이터 없음" hint="일봉 수집 후 표시됩니다" />
          ) : (
            <ResponsiveContainer width="100%" height={240}>
              <AreaChart data={data.series} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <defs>
                  <linearGradient id="ddGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#f04452" stopOpacity={0.25} />
                    <stop offset="100%" stopColor="#f04452" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#1d1f24" vertical={false} />
                <XAxis
                  dataKey="time"
                  tick={AXIS_TICK}
                  axisLine={AXIS_LINE}
                  tickLine={false}
                  minTickGap={70}
                  tickFormatter={(d: string) => d.slice(0, 7)}
                />
                <YAxis
                  domain={[Math.floor(minDd * 1.1), 0]}
                  tick={AXIS_TICK}
                  axisLine={AXIS_LINE}
                  tickLine={false}
                  width={44}
                  tickFormatter={(v: number) => `${v}%`}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={{ color: "#8b8f97" }}
                  formatter={(v: unknown) => [
                    typeof v === "number" ? `${v.toFixed(1)}%` : "—",
                    "낙폭",
                  ]}
                />
                <ReferenceLine
                  y={-10}
                  stroke="#8b8f97"
                  strokeDasharray="4 4"
                  label={{ value: "-10%", position: "insideRight", fill: "#8b8f97", fontSize: 10 }}
                />
                <Area
                  type="monotone"
                  dataKey="dd_pct"
                  stroke="#f04452"
                  strokeWidth={1.5}
                  fill="url(#ddGradient)"
                  baseValue={0}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>낙폭 이벤트 (-10% 이상)</CardTitle>
        </CardHeader>
        <CardContent>
          {events.length === 0 ? (
            <EmptyState title="최근 5년 내 -10% 이상 조정 없음" />
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>고점일</TH>
                  <TH>저점일</TH>
                  <TH className="text-right">최대낙폭</TH>
                  <TH className="text-right">저점까지</TH>
                  <TH>회복일</TH>
                  <TH className="text-right">회복 소요</TH>
                </TR>
              </THead>
              <TBody>
                {events.map((e) => (
                  <TR key={`${e.peak_date}-${e.trough_date}`}>
                    <TD className="tnum text-muted">{e.peak_date}</TD>
                    <TD className="tnum text-muted">{e.trough_date}</TD>
                    <TD className="tnum text-right text-up">{e.depth_pct.toFixed(1)}%</TD>
                    <TD className="tnum text-right">{e.days_to_trough}일</TD>
                    <TD className="tnum">
                      {e.recovery_date ?? <Badge variant="red">진행중</Badge>}
                    </TD>
                    <TD className="tnum text-right">
                      {e.recovery_days != null ? `${e.recovery_days}일` : "—"}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
