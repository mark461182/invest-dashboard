"use client";

import { useState } from "react";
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
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useApi } from "@/lib/hooks";
import type { BandStats, FundamentalsResponse } from "@/types/api";

const AXIS_TICK = { fill: "#8b8f97", fontSize: 11 };
const AXIS_LINE = { stroke: "#26282c" };
const GRID = "#1d1f24";
const TOOLTIP_STYLE = {
  backgroundColor: "#17181c",
  border: "1px solid #26282c",
  borderRadius: 8,
  fontSize: 12,
};
const TOOLTIP_LABEL = { color: "#8b8f97" };

function fmtNum(v: number | null | undefined, digits = 1): string {
  if (v == null || Number.isNaN(v)) return "—";
  return v.toLocaleString("ko-KR", { maximumFractionDigits: digits });
}

function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardContent className="pt-4">
        <p className="text-xs text-muted">{label}</p>
        <p className="tnum mt-1 text-xl font-bold text-fg">{value}</p>
      </CardContent>
    </Card>
  );
}

/** PER/PBR 5년 밴드 라인차트 + 분위수 ReferenceLine */
function BandChart({
  dates,
  values,
  stats,
  label,
}: {
  dates: string[];
  values: (number | null)[];
  stats: BandStats | null;
  label: string;
}) {
  const data = dates.map((d, i) => ({ date: d, v: values[i] ?? null }));
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis
          dataKey="date"
          tick={AXIS_TICK}
          axisLine={AXIS_LINE}
          tickLine={false}
          minTickGap={70}
          tickFormatter={(d: string) => d.slice(0, 7)}
        />
        <YAxis
          tick={AXIS_TICK}
          axisLine={AXIS_LINE}
          tickLine={false}
          width={48}
          domain={["auto", "auto"]}
        />
        <Tooltip
          contentStyle={TOOLTIP_STYLE}
          labelStyle={TOOLTIP_LABEL}
          formatter={(v: unknown) => [typeof v === "number" ? v.toFixed(2) : "—", label]}
        />
        {stats?.min != null && (
          <ReferenceLine y={stats.min} stroke="#8b8f97" strokeOpacity={0.2} />
        )}
        {stats?.max != null && (
          <ReferenceLine y={stats.max} stroke="#8b8f97" strokeOpacity={0.2} />
        )}
        {stats?.p25 != null && (
          <ReferenceLine
            y={stats.p25}
            stroke="#8b8f97"
            strokeOpacity={0.55}
            strokeDasharray="4 4"
            label={{
              value: `25% ${fmtNum(stats.p25, 2)}`,
              position: "insideBottomRight",
              fill: "#8b8f97",
              fontSize: 10,
            }}
          />
        )}
        {stats?.median != null && (
          <ReferenceLine
            y={stats.median}
            stroke="#8b8f97"
            strokeOpacity={0.55}
            strokeDasharray="4 4"
            label={{
              value: `중앙값 ${fmtNum(stats.median, 2)}`,
              position: "insideTopRight",
              fill: "#8b8f97",
              fontSize: 10,
            }}
          />
        )}
        {stats?.p75 != null && (
          <ReferenceLine
            y={stats.p75}
            stroke="#8b8f97"
            strokeOpacity={0.55}
            strokeDasharray="4 4"
            label={{
              value: `75% ${fmtNum(stats.p75, 2)}`,
              position: "insideTopRight",
              fill: "#8b8f97",
              fontSize: 10,
            }}
          />
        )}
        <Line
          type="monotone"
          dataKey="v"
          stroke="#e4e6eb"
          strokeWidth={1.5}
          dot={false}
          connectNulls
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** 펀더멘탈 탭: PER/PBR 밴드 + 분기 실적 + ROE·영업이익률 */
export function FundamentalsTab({ code }: { code: string }) {
  const { data, error, loading } = useApi<FundamentalsResponse>(
    `/api/stocks/${encodeURIComponent(code)}/fundamentals`,
  );
  const [metric, setMetric] = useState<"per" | "pbr">("per");

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-[320px] w-full" />
        <Skeleton className="h-[280px] w-full" />
      </div>
    );
  }
  if (!data) {
    return <EmptyState title="펀더멘탈 로드 실패" hint={error ?? undefined} />;
  }

  const band = data.band;
  const hasBandChart = band != null && band.dates.length > 0;
  const hasNow = band != null && (band.per_now != null || band.pbr_now != null);
  const quarterly = [...data.quarterly].sort((a, b) => a.period.localeCompare(b.period));
  const hasQuarterly = quarterly.length > 0;

  if (!hasBandChart && !hasNow && !hasQuarterly) {
    return (
      <EmptyState
        title="펀더멘탈 데이터 없음"
        hint="데이터 수집 후 표시됩니다 (KR: pykrx·DART, US: yfinance)"
      />
    );
  }

  const isKrw = data.currency === "KRW";
  const divUnit = isKrw ? 1e8 : 1e6;
  const unit = isKrw ? "억원" : "M$";
  // Y축 틱 압축: 억원 → 조 / M$ → B$ (긴 숫자가 축 폭(56px)을 넘어 잘리는 것 방지)
  const compactTick = (v: number): string => {
    if (isKrw) {
      return Math.abs(v) >= 10000 ? `${(v / 10000).toFixed(0)}조` : v.toLocaleString("ko-KR");
    }
    return Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(0)}B` : v.toLocaleString("en-US");
  };
  const qData = quarterly.map((q) => ({
    period: q.period,
    매출: q.revenue == null ? null : q.revenue / divUnit,
    영업이익: q.operating_income == null ? null : q.operating_income / divUnit,
    순이익: q.net_income == null ? null : q.net_income / divUnit,
  }));
  const hasRoe = quarterly.some((q) => q.roe != null);
  const hasOpm = quarterly.some((q) => q.op_margin != null);
  const ratioData = quarterly.map((q) => ({
    period: q.period,
    ROE: q.roe,
    영업이익률: q.op_margin,
  }));

  const stats = band == null ? null : metric === "per" ? band.per_stats : band.pbr_stats;
  const nowValue = band == null ? null : metric === "per" ? band.per_now : band.pbr_now;
  const values = band == null ? [] : metric === "per" ? band.per : band.pbr;

  return (
    <div className="space-y-4">
      {hasBandChart && band != null && (
        <Card>
          <CardHeader>
            <CardTitle>밴드 차트 (5년)</CardTitle>
            <Tabs value={metric} onValueChange={(v) => setMetric(v === "pbr" ? "pbr" : "per")}>
              <TabsList>
                <TabsTrigger value="per">PER</TabsTrigger>
                <TabsTrigger value="pbr">PBR</TabsTrigger>
              </TabsList>
            </Tabs>
          </CardHeader>
          <CardContent>
            <div className="mb-2 flex justify-end">
              <span className="tnum rounded-md bg-card-hover px-2 py-1 text-xs text-fg">
                현재 {metric.toUpperCase()} {fmtNum(nowValue, 2)} · 5년 중앙값{" "}
                {fmtNum(stats?.median, 2)}
              </span>
            </div>
            <BandChart
              dates={band.dates}
              values={values}
              stats={stats}
              label={metric.toUpperCase()}
            />
          </CardContent>
        </Card>
      )}

      {!hasBandChart && hasNow && band != null && (
        <div className="grid grid-cols-2 gap-4">
          <StatCard label="현재 PER" value={fmtNum(band.per_now, 2)} />
          <StatCard label="현재 PBR" value={fmtNum(band.pbr_now, 2)} />
        </div>
      )}

      {hasQuarterly && (
        <Card>
          <CardHeader>
            <CardTitle>분기 실적 ({unit})</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={qData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="period" tick={AXIS_TICK} axisLine={AXIS_LINE} tickLine={false} />
                <YAxis
                  tick={AXIS_TICK}
                  axisLine={AXIS_LINE}
                  tickLine={false}
                  width={56}
                  tickFormatter={compactTick}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={TOOLTIP_LABEL}
                  cursor={{ fill: "rgba(139, 143, 151, 0.08)" }}
                  formatter={(v: unknown) =>
                    typeof v === "number" ? `${fmtNum(v, 1)} ${unit}` : "—"
                  }
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="매출" fill="#8b8f97" isAnimationActive={false} />
                <Bar dataKey="영업이익" fill="#3182f6" isAnimationActive={false} />
                <Bar dataKey="순이익" fill="#f04452" isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      )}

      {hasQuarterly && (hasRoe || hasOpm) && (
        <Card>
          <CardHeader>
            <CardTitle>ROE · 영업이익률 (%)</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={160}>
              <LineChart data={ratioData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="period" tick={AXIS_TICK} axisLine={AXIS_LINE} tickLine={false} />
                <YAxis
                  tick={AXIS_TICK}
                  axisLine={AXIS_LINE}
                  tickLine={false}
                  width={44}
                  tickFormatter={(v: number) => `${v}%`}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={TOOLTIP_LABEL}
                  formatter={(v: unknown) => (typeof v === "number" ? `${v.toFixed(1)}%` : "—")}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                {hasRoe && (
                  <Line
                    type="monotone"
                    dataKey="ROE"
                    stroke="#e4e6eb"
                    strokeWidth={1.5}
                    dot={false}
                    connectNulls
                    isAnimationActive={false}
                  />
                )}
                {hasOpm && (
                  <Line
                    type="monotone"
                    dataKey="영업이익률"
                    stroke="#3182f6"
                    strokeWidth={1.5}
                    dot={false}
                    connectNulls
                    isAnimationActive={false}
                  />
                )}
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
