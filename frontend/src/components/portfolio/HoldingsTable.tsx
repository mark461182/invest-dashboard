"use client";

import Link from "next/link";
import { useMemo } from "react";

import { ChangePct } from "@/components/common/ChangePct";
import { PriceText } from "@/components/common/PriceText";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtKRW, fmtPct, fmtPrice } from "@/lib/format";
import { changeColorClass, cn } from "@/lib/utils";
import { useQuotes } from "@/stores/quotes";
import type { Holding } from "@/types/api";

/** 보유종목 테이블 — live 시세가 있으면 현재가/평가액/손익/수익률을 실시간 재계산 */
export function HoldingsTable({ holdings, fx }: { holdings: Holding[]; fx: number | null }) {
  const { quotes } = useQuotes();

  const sorted = useMemo(
    () => [...holdings].sort((a, b) => (b.value_krw ?? 0) - (a.value_krw ?? 0)),
    [holdings],
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle>보유 종목</CardTitle>
        <span className="text-xs text-muted">{holdings.length}종목</span>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <Table>
            <THead>
              <TR>
                <TH>종목</TH>
                <TH className="text-right">수량</TH>
                <TH className="text-right">평단가</TH>
                <TH className="text-right">현재가</TH>
                <TH className="text-right">평가액</TH>
                <TH className="text-right">손익</TH>
                <TH className="text-right">수익률</TH>
                <TH className="text-right">비중</TH>
              </TR>
            </THead>
            <TBody>
              {sorted.map((h) => {
                const live = quotes[h.code];
                const price = live?.price ?? h.current_price;
                const pnl = live != null ? (live.price - h.avg_price) * h.qty : h.pnl;
                const pnlPct =
                  live != null
                    ? h.avg_price !== 0
                      ? (live.price / h.avg_price - 1) * 100
                      : h.pnl_pct
                    : h.pnl_pct;
                const valueNative = price != null ? h.qty * price : h.value;
                const valueKrw =
                  h.currency === "USD"
                    ? valueNative != null && fx != null
                      ? valueNative * fx
                      : h.value_krw
                    : valueNative ?? h.value_krw;
                const weight = Math.min(Math.max(h.weight_pct ?? 0, 0), 100);
                return (
                  <TR key={h.code} className="hover:bg-card-hover">
                    <TD>
                      <Link href={`/stock/${h.code}`} className="group flex flex-col">
                        <span className="text-sm text-fg group-hover:underline">{h.name}</span>
                        <span className="text-xs text-muted">{h.code}</span>
                      </Link>
                    </TD>
                    <TD className="tnum text-right">
                      {h.qty.toLocaleString("ko-KR", { maximumFractionDigits: 6 })}
                    </TD>
                    <TD className="tnum text-right">{fmtPrice(h.avg_price, h.currency)}</TD>
                    <TD className="text-right">
                      <PriceText
                        value={price}
                        currency={h.currency}
                        dir={live?.dir}
                        seq={live?.seq}
                        colorBy={live?.change}
                      />
                    </TD>
                    <TD className="text-right">
                      {h.currency === "USD" ? (
                        <div className="flex flex-col items-end">
                          <span className="tnum">{fmtPrice(valueNative, "USD")}</span>
                          <span className="tnum text-xs text-muted">₩ {fmtKRW(valueKrw)}</span>
                        </div>
                      ) : (
                        <span className="tnum">{fmtKRW(valueKrw)}</span>
                      )}
                    </TD>
                    <TD className={cn("tnum text-right", changeColorClass(pnl))}>
                      {pnl != null && pnl > 0 ? "+" : ""}
                      {fmtPrice(pnl, h.currency)}
                    </TD>
                    <TD className="text-right">
                      <ChangePct value={pnlPct} />
                    </TD>
                    <TD className="text-right">
                      <div className="flex flex-col items-end gap-1">
                        <span className="tnum text-xs text-fg">{fmtPct(h.weight_pct)}</span>
                        <div className="h-1 w-16 overflow-hidden rounded-full bg-card-hover">
                          <div
                            className="h-full rounded-full bg-accent"
                            style={{ width: `${weight}%` }}
                          />
                        </div>
                      </div>
                    </TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
