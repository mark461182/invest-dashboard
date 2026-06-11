"use client";

import { ChevronDown, ChevronUp } from "lucide-react";
import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtKRW } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { changeColorClass, cn } from "@/lib/utils";
import type { InvestorFlows } from "@/types/api";

const FRGN = "#f0a13f"; // 외국인
const INST = "#7a82ff"; // 기관

const AXIS_TICK = { fill: "#8b8f97", fontSize: 10 };
const GRID = "#1d1f24";
const TOOLTIP_STYLE = {
  backgroundColor: "#17181c",
  border: "1px solid #26282c",
  borderRadius: 8,
  fontSize: 12,
};

/** 수급 탭 — 외국인/기관 일별 순매수 + 기관 세부 분해(KRX 계정 시) */
export function InvestorsTab({ code }: { code: string }) {
  const { data, loading } = useApi<InvestorFlows>(
    `/api/stocks/${encodeURIComponent(code)}/investors`,
  );
  const [showBreakdown, setShowBreakdown] = useState(false);

  const { chartData, sumFrgn, sumInst, hasRatio } = useMemo(() => {
    const daily = data?.daily ?? [];
    const recent = daily.slice(-40);
    const last20 = daily.slice(-20);
    return {
      chartData: recent.map((d) => ({
        date: d.date.slice(5).replace("-", "."),
        외국인: d.frgn_value,
        기관: d.inst_value,
        보유율: d.frgn_ratio,
      })),
      sumFrgn: last20.reduce((s, d) => s + d.frgn_value, 0),
      sumInst: last20.reduce((s, d) => s + d.inst_value, 0),
      hasRatio: recent.some((d) => d.frgn_ratio != null),
    };
  }, [data]);

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-[300px] w-full" />
        <Skeleton className="h-[120px] w-full" />
      </div>
    );
  }

  if (!data || !data.available) {
    return (
      <Card>
        <CardContent>
          <EmptyState
            title={data?.reason === "KR_ONLY" ? "수급 데이터는 한국 종목 전용" : "수급 데이터 없음"}
            hint={
              data?.reason === "KR_ONLY"
                ? "외국인/기관 수급은 KRX 시장 데이터입니다"
                : "잠시 후 다시 시도해주세요"
            }
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      {/* 최근 20일 합계 요약 */}
      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardContent className="pt-4">
            <p className="text-xs text-muted">외국인 순매수 (최근 20일)</p>
            <p className={cn("tnum mt-1 text-xl font-bold", changeColorClass(sumFrgn))}>
              {sumFrgn >= 0 ? "+" : ""}
              {fmtKRW(sumFrgn)}억
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <p className="text-xs text-muted">기관 순매수 (최근 20일)</p>
            <p className={cn("tnum mt-1 text-xl font-bold", changeColorClass(sumInst))}>
              {sumInst >= 0 ? "+" : ""}
              {fmtKRW(sumInst)}억
            </p>
          </CardContent>
        </Card>
      </div>

      {/* 일별 순매수 바차트 */}
      <Card>
        <CardHeader>
          <CardTitle>일별 순매수 ({data.unit})</CardTitle>
          <span className="text-[10px] text-muted">
            {data.source === "naver" ? "출처: 네이버 금융 · 순매매량×종가 추정" : "출처: KRX (정확한 금액)"}
          </span>
        </CardHeader>
        <CardContent>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={chartData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="date" tick={AXIS_TICK} tickLine={false} interval={Math.floor(chartData.length / 8)} />
              <YAxis tick={AXIS_TICK} tickLine={false} width={52} />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                cursor={{ fill: "rgba(139,143,151,0.08)" }}
                formatter={(v: unknown) => (typeof v === "number" ? `${v.toLocaleString("ko-KR")}억` : "—")}
              />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <ReferenceLine y={0} stroke="#3a3d44" />
              <Bar dataKey="외국인" fill={FRGN} isAnimationActive={false} />
              <Bar dataKey="기관" fill={INST} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      {/* 외국인 보유율 */}
      {hasRatio ? (
        <Card>
          <CardHeader>
            <CardTitle>외국인 보유율 (%)</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={120}>
              <LineChart data={chartData} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="date" tick={AXIS_TICK} tickLine={false} interval={Math.floor(chartData.length / 8)} />
                <YAxis tick={AXIS_TICK} tickLine={false} width={52} domain={["auto", "auto"]} />
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: unknown) => `${v}%`} />
                <Line
                  type="monotone"
                  dataKey="보유율"
                  stroke={FRGN}
                  strokeWidth={1.5}
                  dot={false}
                  connectNulls
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      ) : null}

      {/* 기관 세부 분해 */}
      <Card>
        <CardHeader>
          <button
            type="button"
            onClick={() => setShowBreakdown((v) => !v)}
            className="flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg"
          >
            기관 세부 분해 {data.breakdown.window ? `(${data.breakdown.window})` : ""}
            {showBreakdown ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </CardHeader>
        {showBreakdown ? (
          <CardContent>
            {data.breakdown.available && data.breakdown.items ? (
              <ul className="space-y-1.5">
                {data.breakdown.items.map((b) => {
                  const maxAbs = Math.max(...data.breakdown.items!.map((x) => Math.abs(x.value)), 1);
                  const width = Math.max(2, (Math.abs(b.value) / maxAbs) * 100);
                  return (
                    <li key={b.name} className="flex items-center gap-2 text-xs">
                      <span className="w-20 shrink-0 text-muted">{b.name}</span>
                      <div className="relative h-3.5 flex-1 overflow-hidden rounded bg-card-hover">
                        <div
                          className={cn("absolute inset-y-0 rounded", b.value >= 0 ? "bg-up/60" : "bg-down/60")}
                          style={{ width: `${width}%` }}
                        />
                      </div>
                      <span className={cn("tnum w-20 shrink-0 text-right", changeColorClass(b.value))}>
                        {b.value >= 0 ? "+" : ""}
                        {b.value.toLocaleString("ko-KR")}억
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <EmptyState
                title="기관 세부(연기금·투신·금융투자 등)는 KRX 계정 필요"
                hint="data.krx.co.kr 무료 가입 후 .env에 KRX_ID/KRX_PW 설정 — PER/PBR 밴드도 같이 켜져요"
              />
            )}
          </CardContent>
        ) : null}
      </Card>
    </div>
  );
}
