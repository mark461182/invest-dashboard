"use client";

import { useApi } from "@/lib/hooks";
import type { MarketStatus } from "@/types/api";

import { SearchBox } from "./SearchBox";

export function TopBar() {
  const { data: status } = useApi<MarketStatus>("/api/market/status", { refreshMs: 60_000 });

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-border px-5">
      <SearchBox />
      <div className="flex items-center gap-3 text-xs text-muted">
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
    </header>
  );
}
