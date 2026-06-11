import { create } from "zustand";

import type { WsOrderBook, WsQuote, WsTrade } from "@/types/api";

export interface QuoteEntry extends WsQuote {
  dir: "up" | "down" | null; // 직전 틱 대비 방향 (플래시용)
  seq: number; // 갱신 시퀀스 (플래시 리트리거용)
}

const MAX_TRADES = 40;

interface QuotesState {
  quotes: Record<string, QuoteEntry>;
  orderbooks: Record<string, WsOrderBook>;
  trades: Record<string, WsTrade[]>;
  connected: boolean;
  applyQuote: (q: WsQuote) => void;
  applySnapshot: (qs: WsQuote[]) => void;
  applyOrderbook: (ob: WsOrderBook) => void;
  applyTrade: (t: WsTrade) => void;
  setConnected: (b: boolean) => void;
}

export const useQuotes = create<QuotesState>((set) => ({
  quotes: {},
  orderbooks: {},
  trades: {},
  connected: false,

  applyQuote: (q) =>
    set((s) => {
      const prev = s.quotes[q.code];
      const dir = prev == null || prev.price === q.price ? null : q.price > prev.price ? "up" : "down";
      return {
        quotes: {
          ...s.quotes,
          [q.code]: { ...q, dir, seq: (prev?.seq ?? 0) + 1 },
        },
      };
    }),

  applySnapshot: (qs) =>
    set((s) => {
      const next = { ...s.quotes };
      for (const q of qs) {
        if (next[q.code] == null) {
          next[q.code] = { ...q, dir: null, seq: 0 };
        }
      }
      return { quotes: next };
    }),

  applyOrderbook: (ob) =>
    set((s) => ({ orderbooks: { ...s.orderbooks, [ob.code]: ob } })),

  applyTrade: (t) =>
    set((s) => {
      const list = s.trades[t.code] ?? [];
      return { trades: { ...s.trades, [t.code]: [t, ...list].slice(0, MAX_TRADES) } };
    }),

  setConnected: (b) => set({ connected: b }),
}));
