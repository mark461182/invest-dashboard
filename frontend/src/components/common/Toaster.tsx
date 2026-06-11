"use client";

import { Bell, X } from "lucide-react";
import Link from "next/link";

import { useAlertToasts } from "@/stores/alerts";

/** 알림 발동 토스트 — WS {type:"alert"} 수신 시 표시, 10초 후 자동 제거 */
export function Toaster() {
  const toasts = useAlertToasts((s) => s.toasts);
  const dismiss = useAlertToasts((s) => s.dismiss);

  if (toasts.length === 0) return null;

  return (
    <div className="fixed right-5 top-16 z-[100] flex w-[360px] max-w-[calc(100vw-2.5rem)] flex-col gap-2">
      {toasts.map((t) => (
        <div
          key={t.key}
          className="flex items-start gap-2.5 rounded-xl border border-accent/40 bg-card p-3 shadow-2xl"
        >
          <Bell size={16} className="mt-0.5 shrink-0 text-accent" />
          <div className="min-w-0 flex-1">
            <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-fg">{t.message}</p>
            {t.code ? (
              <Link href={`/stock/${t.code}`} className="mt-1 inline-block text-xs text-accent hover:underline">
                {t.code} 차트 보기 →
              </Link>
            ) : null}
          </div>
          <button type="button" onClick={() => dismiss(t.key)} className="shrink-0 text-muted hover:text-fg">
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}
