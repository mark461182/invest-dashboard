"use client";

import { useMemo } from "react";
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fmtKRW, fmtKrwCompact } from "@/lib/format";
import type { Holding } from "@/types/api";

const STOCK_PALETTE = [
  "#3182f6",
  "#f04452",
  "#41c4a4",
  "#f0a13f",
  "#7a82ff",
  "#5ac8fa",
  "#d684e3",
  "#8b8f97",
];

const MARKET_COLORS: Record<string, string> = { KR: "#f04452", US: "#3182f6" };

interface SliceDatum {
  name: string;
  value: number;
  color: string;
}

const TOOLTIP_STYLE: React.CSSProperties = {
  backgroundColor: "#17181c",
  border: "1px solid #26282c",
  borderRadius: 8,
  fontSize: 12,
};

interface PieLabelProps {
  cx?: number;
  cy?: number;
  midAngle?: number;
  outerRadius?: number;
  percent?: number;
  name?: string;
}

const RADIAN = Math.PI / 180;

/** 도넛 바깥쪽 라벨: "이름 12.3%" */
function MarketLabel({
  cx = 0,
  cy = 0,
  midAngle = 0,
  outerRadius = 0,
  percent = 0,
  name = "",
}: PieLabelProps) {
  const r = outerRadius + 14;
  const x = cx + r * Math.cos(-midAngle * RADIAN);
  const y = cy + r * Math.sin(-midAngle * RADIAN);
  return (
    <text
      x={x}
      y={y}
      fill="#e4e6eb"
      fontSize={12}
      textAnchor={x > cx ? "start" : "end"}
      dominantBaseline="central"
    >
      {name} {(percent * 100).toFixed(1)}%
    </text>
  );
}

/** 시장별/종목별 비중 도넛 차트 2개 */
export function AllocationCharts({ holdings }: { holdings: Holding[] }) {
  const marketData = useMemo<SliceDatum[]>(() => {
    let kr = 0;
    let us = 0;
    for (const h of holdings) {
      if (h.market === "KR") kr += h.value_krw ?? 0;
      else us += h.value_krw ?? 0;
    }
    const arr: SliceDatum[] = [];
    if (kr > 0) arr.push({ name: "국내", value: kr, color: MARKET_COLORS.KR });
    if (us > 0) arr.push({ name: "미국", value: us, color: MARKET_COLORS.US });
    return arr;
  }, [holdings]);

  const total = useMemo(() => marketData.reduce((acc, d) => acc + d.value, 0), [marketData]);

  const stockData = useMemo<SliceDatum[]>(() => {
    const rows = holdings
      .map((h) => ({ name: h.name, value: h.value_krw ?? 0 }))
      .filter((d) => d.value > 0)
      .sort((a, b) => b.value - a.value);
    const top = rows.slice(0, 7);
    const rest = rows.slice(7);
    const result: SliceDatum[] = top.map((d, i) => ({
      ...d,
      color: STOCK_PALETTE[i % STOCK_PALETTE.length],
    }));
    if (rest.length > 0) {
      result.push({
        name: "기타",
        value: rest.reduce((acc, d) => acc + d.value, 0),
        color: STOCK_PALETTE[7],
      });
    }
    return result;
  }, [holdings]);

  const krwFormatter = (value: number | string | Array<number | string>) =>
    `${fmtKRW(Number(value))}원`;

  return (
    <div className="grid gap-3 md:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>시장별 비중</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="relative h-[240px]">
            <ResponsiveContainer width="100%" height={240}>
              <PieChart>
                <Pie
                  data={marketData}
                  dataKey="value"
                  nameKey="name"
                  innerRadius="55%"
                  outerRadius="75%"
                  strokeWidth={0}
                  isAnimationActive={false}
                  label={MarketLabel}
                  labelLine={false}
                >
                  {marketData.map((d) => (
                    <Cell key={d.name} fill={d.color} />
                  ))}
                </Pie>
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={krwFormatter} />
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-[11px] text-muted">총 평가액</span>
              <span className="tnum text-base font-semibold text-fg">{fmtKrwCompact(total)}</span>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>종목별 비중</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height={240}>
              <PieChart>
                <Pie
                  data={stockData}
                  dataKey="value"
                  nameKey="name"
                  innerRadius="55%"
                  outerRadius="80%"
                  strokeWidth={0}
                  isAnimationActive={false}
                >
                  {stockData.map((d) => (
                    <Cell key={d.name} fill={d.color} />
                  ))}
                </Pie>
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={krwFormatter} />
                <Legend
                  verticalAlign="middle"
                  align="right"
                  layout="vertical"
                  iconType="circle"
                  iconSize={8}
                  formatter={(value: string) => (
                    <span className="text-xs text-muted">{value}</span>
                  )}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
