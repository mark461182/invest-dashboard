"use client";

import { X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChangePct } from "@/components/common/ChangePct";
import { EmptyState } from "@/components/common/EmptyState";
import { PriceText } from "@/components/common/PriceText";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { ApiError, apiDelete, apiPost } from "@/lib/api";
import { fmtVolume } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useRealtimeContext } from "@/lib/ws";
import { useQuotes } from "@/stores/quotes";
import type { WatchlistRow } from "@/types/api";

function addErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    try {
      const parsed = JSON.parse(e.message) as { detail?: unknown };
      if (typeof parsed.detail === "string") return parsed.detail;
    } catch {
      /* JSON 아님 — 아래 폴백 */
    }
    if (e.status === 404) return "종목을 찾을 수 없어요";
    return `추가 실패 (${e.status})`;
  }
  return "추가에 실패했어요";
}

export function WatchlistTable() {
  const router = useRouter();
  const { data, loading, refetch } = useApi<WatchlistRow[]>("/api/watchlist");
  const rows = data ?? [];
  const codes = rows.map((r) => r.code);
  useRealtimeContext("watchlist", codes);
  const quotes = useQuotes((s) => s.quotes);

  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    const raw = input.trim();
    if (!raw || busy) return;
    const code = /^[A-Za-z.\-]+$/.test(raw) ? raw.toUpperCase() : raw;
    setBusy(true);
    setAddError(null);
    try {
      await apiPost("/api/watchlist", { code });
      setInput("");
      refetch();
    } catch (err) {
      setAddError(addErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(code: string) {
    try {
      await apiDelete(`/api/watchlist/${code}`);
    } catch {
      /* 삭제 실패 시에도 refetch로 동기화 */
    }
    refetch();
  }

  return (
    <Card>
      <CardHeader className="items-start">
        <CardTitle className="pt-1.5">워치리스트</CardTitle>
        <div className="flex flex-col items-end gap-1">
          <form onSubmit={handleAdd} className="flex items-center gap-1.5">
            <Input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="코드/티커 추가"
              className="h-7 w-36 text-xs"
              aria-label="워치리스트 종목 추가"
            />
            <Button type="submit" size="sm" disabled={busy || input.trim() === ""}>
              추가
            </Button>
          </form>
          {addError ? <p className="text-xs text-up">{addError}</p> : null}
        </div>
      </CardHeader>
      <CardContent>
        {loading && data == null ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-9" />
            ))}
          </div>
        ) : rows.length === 0 ? (
          <EmptyState title="워치리스트가 비어 있어요" hint="위에서 종목 코드를 추가해보세요" />
        ) : (
          <Table>
            <THead>
              <TR>
                <TH>종목</TH>
                <TH className="text-right">현재가</TH>
                <TH className="text-right">등락률</TH>
                <TH className="text-right">거래량</TH>
                <TH className="w-8" />
              </TR>
            </THead>
            <TBody>
              {rows.map((row) => {
                const live = quotes[row.code];
                return (
                  <TR
                    key={row.code}
                    className="group cursor-pointer transition-colors hover:bg-card-hover"
                    onClick={() => router.push(`/stock/${row.code}`)}
                  >
                    <TD>
                      <div className="flex flex-col">
                        <span className="text-sm font-medium text-fg">{row.name}</span>
                        <span className="text-xs text-muted">{row.code}</span>
                      </div>
                    </TD>
                    <TD className="text-right">
                      <PriceText
                        value={live?.price ?? row.close}
                        currency={row.currency}
                        colorBy={live?.change ?? row.change}
                        dir={live?.dir}
                        seq={live?.seq}
                      />
                    </TD>
                    <TD className="text-right">
                      <ChangePct value={live?.change_pct ?? row.change_pct} />
                    </TD>
                    <TD className="tnum text-right text-muted">
                      {fmtVolume(live?.volume ?? row.volume)}
                    </TD>
                    <TD className="w-8 text-right">
                      <button
                        type="button"
                        aria-label={`${row.name} 삭제`}
                        className="rounded p-1 text-muted opacity-0 transition-opacity hover:bg-border hover:text-fg group-hover:opacity-100"
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleDelete(row.code);
                        }}
                      >
                        <X size={14} />
                      </button>
                    </TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
