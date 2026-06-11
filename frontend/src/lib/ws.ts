"use client";

import { useEffect } from "react";

import { useAlertToasts } from "@/stores/alerts";
import { useQuotes } from "@/stores/quotes";

type Context = "detail" | "watchlist" | "portfolio";

interface ContextSub {
  codes: string[];
  orderbook: boolean;
}

function wsUrl(): string {
  if (process.env.NEXT_PUBLIC_WS_URL) return process.env.NEXT_PUBLIC_WS_URL;
  if (typeof window === "undefined") return "";
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.hostname}:8000/ws/realtime`;
}

/** 싱글톤 실시간 클라이언트 — 자동 재연결 + context 단위 구독 교체 */
class RealtimeClient {
  private ws: WebSocket | null = null;
  private contexts = new Map<Context, ContextSub>();
  private retry = 0;
  private started = false;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;

  connect(): void {
    if (this.started) return;
    this.started = true;
    this.open();
  }

  private open(): void {
    const url = wsUrl();
    if (!url) return;
    try {
      this.ws = new WebSocket(url);
    } catch {
      this.scheduleReconnect();
      return;
    }

    this.ws.onopen = () => {
      this.retry = 0;
      useQuotes.getState().setConnected(true);
      // 재연결 시 보유 중인 모든 context 재구독
      for (const [context, sub] of this.contexts) {
        this.send({ type: "subscribe", context, codes: sub.codes, orderbook: sub.orderbook });
      }
    };

    this.ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data as string);
        const store = useQuotes.getState();
        switch (msg.type) {
          case "quote":
            store.applyQuote(msg.data);
            break;
          case "snapshot":
            store.applySnapshot(msg.quotes ?? []);
            break;
          case "orderbook":
            store.applyOrderbook(msg.data);
            break;
          case "trade":
            store.applyTrade(msg.data);
            break;
          case "alert":
            useAlertToasts.getState().push({
              message: msg.data?.message ?? "알림",
              code: msg.data?.code ?? null,
            });
            break;
          default:
            break;
        }
      } catch {
        /* malformed message 무시 */
      }
    };

    this.ws.onclose = () => {
      useQuotes.getState().setConnected(false);
      this.ws = null;
      this.scheduleReconnect();
    };

    this.ws.onerror = () => {
      this.ws?.close();
    };
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer) return;
    const delay = Math.min(1000 * 2 ** this.retry, 15000);
    this.retry += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.open();
    }, delay);
  }

  private send(obj: unknown): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(obj));
    }
  }

  setContext(context: Context, codes: string[], orderbook = false): void {
    this.contexts.set(context, { codes, orderbook });
    this.send({ type: "subscribe", context, codes, orderbook });
  }

  clearContext(context: Context): void {
    this.contexts.delete(context);
    this.send({ type: "subscribe", context, codes: [], orderbook: false });
  }
}

export const realtime = new RealtimeClient();

/** 페이지에서 실시간 구독을 선언적으로 관리. 언마운트 시 해당 context 해제. */
export function useRealtimeContext(context: Context, codes: string[], orderbook = false): void {
  const key = codes.join(",");
  useEffect(() => {
    realtime.connect();
    if (codes.length > 0) {
      realtime.setContext(context, codes, orderbook);
    }
    return () => {
      realtime.clearContext(context);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [context, key, orderbook]);
}
