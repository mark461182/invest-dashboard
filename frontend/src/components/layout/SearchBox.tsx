"use client";

import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { StockSearchItem } from "@/types/api";

/** 헤더 종목 검색 — 디바운스 + 드롭다운 + 키보드 내비게이션 */
export function SearchBox({ className }: { className?: string }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<StockSearchItem[]>([]);
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 1) {
      setResults([]);
      setOpen(false);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const items = await api<StockSearchItem[]>(`/api/stocks/search?q=${encodeURIComponent(q)}&limit=8`);
        setResults(items);
        setOpen(items.length > 0);
        setHighlight(0);
      } catch {
        setResults([]);
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    const onClickOutside = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const go = (item: StockSearchItem) => {
    setOpen(false);
    setQuery("");
    router.push(`/stock/${item.code}`);
  };

  return (
    <div ref={boxRef} className={cn("relative", className)}>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3">
        <Search size={14} className="text-muted" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setOpen(true)}
          onKeyDown={(e) => {
            if (!open) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setHighlight((h) => Math.min(h + 1, results.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setHighlight((h) => Math.max(h - 1, 0));
            } else if (e.key === "Enter" && results[highlight]) {
              go(results[highlight]);
            } else if (e.key === "Escape") {
              setOpen(false);
            }
          }}
          placeholder="종목 검색 (이름 / 코드 / 티커)"
          className="h-9 w-full bg-transparent text-base text-fg placeholder:text-muted focus:outline-none md:w-64 md:text-sm"
        />
      </div>
      {open ? (
        <div className="absolute left-0 top-10 z-50 w-full overflow-hidden rounded-lg border border-border bg-card shadow-xl">
          {results.map((item, i) => (
            <button
              key={item.code}
              type="button"
              onMouseEnter={() => setHighlight(i)}
              onClick={() => go(item)}
              className={cn(
                "flex w-full items-center justify-between px-3 py-2 text-left text-sm",
                i === highlight ? "bg-card-hover" : "",
              )}
            >
              <span className="truncate">{item.name}</span>
              <span className="ml-2 shrink-0 text-xs text-muted">
                {item.code} · {item.market}
              </span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
