"use client";

import { Coffee, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { aiHttpBase } from "@/lib/ai";
import { changeColorClass, cn } from "@/lib/utils";
import type { Briefing } from "@/types/api";

const MIN_GAP_HOURS = 12; // 이만큼 부재했을 때만 자동 표시
const SESSION_KEY = "briefing-shown";

/** 부재중 브리핑 — 오랜만에 대시보드를 열면 놓친 것들을 모아 보여준다 */
export function BriefingModal() {
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (sessionStorage.getItem(SESSION_KEY)) return;
    sessionStorage.setItem(SESSION_KEY, "1");
    api<Briefing>("/api/briefing")
      .then((b) => {
        if (b.gap_hours >= MIN_GAP_HOURS && b.item_count > 0) {
          setBriefing(b);
          setOpen(true);
        } else {
          // 자동 표시 조건 미달이어도 접속 시각은 갱신
          void fetch(`${aiHttpBase()}/api/briefing/seen`, { method: "POST" });
        }
      })
      .catch(() => {});
  }, []);

  const close = () => {
    setOpen(false);
    void fetch(`${aiHttpBase()}/api/briefing/seen`, { method: "POST" });
  };

  if (!open || !briefing) return null;

  const gapLabel =
    briefing.gap_hours >= 48
      ? `${Math.round(briefing.gap_hours / 24)}일`
      : `${Math.round(briefing.gap_hours)}시간`;

  return (
    <div className="fixed inset-0 z-[95] flex items-center justify-center bg-black/60 p-4">
      <div className="flex max-h-[80vh] w-full max-w-lg flex-col overflow-hidden rounded-xl border border-border bg-card">
        <div className="flex items-center justify-between border-b border-border px-5 py-4">
          <div className="flex items-center gap-2">
            <Coffee size={18} className="text-accent" />
            <div>
              <h2 className="text-sm font-bold">다시 오셨네요 — {gapLabel} 동안의 브리핑</h2>
              <p className="text-[11px] text-muted">놓친 것 {briefing.item_count}건</p>
            </div>
          </div>
          <button type="button" onClick={close} className="text-muted hover:text-fg">
            <X size={18} />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {briefing.summary ? (
            <p className="rounded-lg bg-accent/10 p-3 text-[13px] leading-relaxed text-fg">
              {briefing.summary}
            </p>
          ) : null}

          {briefing.price_moves.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-semibold text-muted">큰 가격 변동</h3>
              <ul className="space-y-1">
                {briefing.price_moves.map((m) => (
                  <li key={m.code} className="flex items-center gap-2 text-sm">
                    <Link href={`/stock/${m.code}`} onClick={close} className="font-medium hover:underline">
                      {m.name}
                    </Link>
                    <span className={cn("tnum font-bold", changeColorClass(m.change_pct))}>
                      {m.change_pct > 0 ? "+" : ""}
                      {m.change_pct}%
                    </span>
                    <span className="tnum text-xs text-muted">
                      {m.from_close.toLocaleString()} → {m.to_close.toLocaleString()}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {briefing.bad_disclosures.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-semibold text-muted">워치리스트 악재 공시</h3>
              <ul className="space-y-1">
                {briefing.bad_disclosures.map((d, i) => (
                  <li key={i} className="border-l-2 border-l-up pl-2 text-xs">
                    <span className="text-muted">{d.rcept_dt}</span>{" "}
                    <span className="font-medium">{d.corp_name}</span> — {d.title.slice(0, 50)}
                    {d.tags.map((t) => (
                      <Badge key={t} variant="red" className="ml-1">
                        {t}
                      </Badge>
                    ))}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {briefing.flashes.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-semibold text-muted">중요 속보 (미검증)</h3>
              <ul className="space-y-1">
                {briefing.flashes.map((f, i) => (
                  <li key={i} className="text-xs">
                    <span className="text-muted">{f.ts.slice(5, 16).replace("T", " ")}</span>{" "}
                    {f.sentiment && f.sentiment !== "중립" ? (
                      <Badge variant={f.sentiment === "악재" ? "red" : "blue"}>{f.sentiment}</Badge>
                    ) : null}{" "}
                    {f.summary}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {briefing.triggered_alerts.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-semibold text-muted">발동된 알림</h3>
              <ul className="space-y-1">
                {briefing.triggered_alerts.map((a, i) => (
                  <li key={i} className="text-xs">
                    🔔 <span className="font-medium">{a.name}</span> — {a.rule_text}
                    <span className="ml-1 text-muted">{a.triggered_at.slice(5, 16).replace("T", " ")}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {briefing.evaluated_predictions.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-semibold text-muted">예측 판정 결과</h3>
              <ul className="space-y-1">
                {briefing.evaluated_predictions.map((p, i) => (
                  <li key={i} className="text-xs">
                    <Badge variant={p.status === "correct" ? "red" : p.status === "wrong" ? "blue" : "outline"}>
                      {p.status === "correct" ? "적중" : p.status === "wrong" ? "빗나감" : "애매"}
                    </Badge>{" "}
                    {p.subject} {p.direction === "up" ? "상승" : p.direction === "down" ? "하락" : "보합"} 예측
                    {p.eval_note ? <span className="ml-1 text-muted">({p.eval_note})</span> : null}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>

        <div className="border-t border-border p-4">
          <button
            type="button"
            onClick={close}
            className="w-full rounded-lg bg-accent py-2 text-sm font-medium text-white hover:opacity-90"
          >
            확인했어요
          </button>
        </div>
      </div>
    </div>
  );
}
