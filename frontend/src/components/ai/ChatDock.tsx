"use client";

import { GraduationCap, Send, X } from "lucide-react";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { streamAiChat } from "@/lib/ai";
import { cn } from "@/lib/utils";
import { useChatUI } from "@/stores/chat";
import type { AiHistoryItem, AiStatus } from "@/types/api";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

/** 모든 페이지에 떠 있는 AI 멘토 채팅 독. 보고 있는 종목을 자동으로 컨텍스트에 싣는다. */
export function ChatDock() {
  const pathname = usePathname();
  const stockMatch = pathname.match(/^\/stock\/([^/]+)/);
  const code = stockMatch ? decodeURIComponent(stockMatch[1]) : null;

  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadedRef = useRef(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<AiStatus>("/api/ai/status").then(setStatus).catch(() => setStatus(null));
  }, []);

  // 외부(캘린더 지표 클릭 등)에서 "멘토에게 묻기" → 독 열고 질문 프리필
  const openTick = useChatUI((s) => s.openTick);
  const consumePrefill = useChatUI((s) => s.consumePrefill);
  useEffect(() => {
    if (openTick === 0) return;
    const q = consumePrefill();
    setOpen(true);
    if (q) setInput(q);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openTick]);

  // 처음 열 때 최근 히스토리 로드
  useEffect(() => {
    if (!open || loadedRef.current) return;
    loadedRef.current = true;
    api<AiHistoryItem[]>("/api/ai/history?limit=20")
      .then((items) => setMessages(items.map((m) => ({ role: m.role, content: m.content }))))
      .catch(() => {});
  }, [open]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [messages, open]);

  const send = useCallback(async () => {
    const question = input.trim();
    if (!question || busy) return;
    setInput("");
    setError(null);
    setBusy(true);
    setMessages((prev) => [...prev, { role: "user", content: question }, { role: "assistant", content: "" }]);
    try {
      await streamAiChat({ question, code, page: pathname }, (chunk) => {
        setMessages((prev) => {
          const next = [...prev];
          const last = next[next.length - 1];
          if (last?.role === "assistant") {
            next[next.length - 1] = { ...last, content: last.content + chunk };
          }
          return next;
        });
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setMessages((prev) => (prev[prev.length - 1]?.content === "" ? prev.slice(0, -2) : prev));
    } finally {
      setBusy(false);
    }
  }, [input, busy, code, pathname]);

  return (
    <>
      {/* 플로팅 버튼 */}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title="AI 멘토"
        className={cn(
          // 모바일은 하단 탭바 위로 띄운다(bottom-20). 데스크탑은 탭바가 없어 bottom-5.
          "fixed bottom-20 right-4 z-50 flex h-12 w-12 items-center justify-center rounded-full shadow-lg transition-colors md:bottom-5 md:right-5",
          open ? "bg-card-hover text-fg" : "bg-accent text-white hover:opacity-90",
        )}
      >
        {open ? <X size={20} /> : <GraduationCap size={22} />}
      </button>

      {open ? (
        <div className="fixed inset-x-2 bottom-4 top-16 z-50 flex flex-col overflow-hidden rounded-xl border border-border bg-card shadow-2xl md:inset-x-auto md:top-auto md:bottom-20 md:right-5 md:h-[560px] md:w-[400px]">
          {/* 헤더 */}
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <div className="flex items-center gap-2">
              <GraduationCap size={16} className="text-accent" />
              <span className="text-sm font-semibold">AI 멘토</span>
              {code ? <Badge variant="outline">{code} 보는 중</Badge> : null}
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] text-muted">{status?.model ?? ""}</span>
              {/* 모바일 풀스크린에선 FAB이 가려지므로 헤더에 닫기 버튼 */}
              <button type="button" onClick={() => setOpen(false)} className="text-muted hover:text-fg md:hidden">
                <X size={18} />
              </button>
            </div>
          </div>

          {/* 메시지 영역 */}
          <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto px-4 py-3">
            {status != null && !status.available ? (
              <p className="py-8 text-center text-xs text-muted">
                .env에 ANTHROPIC_API_KEY를 설정하면 멘토가 켜져요
              </p>
            ) : messages.length === 0 ? (
              <div className="space-y-2 py-6 text-center text-xs text-muted">
                <p>차트나 지표를 보다가 궁금한 걸 그대로 물어보세요.</p>
                <p className="text-muted/70">
                  예: &ldquo;PER 밴드가 왜 중요해?&rdquo; · &ldquo;지금 낙폭 -17%면 어떻게 봐야 해?&rdquo;
                </p>
              </div>
            ) : (
              messages.map((m, i) => (
                <div key={i} className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}>
                  <div
                    className={cn(
                      "max-w-[85%] whitespace-pre-wrap rounded-lg px-3 py-2 text-[13px] leading-relaxed",
                      m.role === "user" ? "bg-accent/20 text-fg" : "bg-card-hover text-fg",
                    )}
                  >
                    {m.content || (busy && i === messages.length - 1 ? "…" : "")}
                  </div>
                </div>
              ))
            )}
            {error ? <p className="text-center text-xs text-up">{error}</p> : null}
          </div>

          {/* 입력 */}
          <div className="border-t border-border p-3">
            <div className="flex items-end gap-2">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void send();
                  }
                }}
                rows={2}
                placeholder={code ? `${code}에 대해 물어보기…` : "금융 개념, 지표, 시장 상황 질문…"}
                disabled={status != null && !status.available}
                className="max-h-28 flex-1 resize-none rounded-lg border border-border bg-bg px-3 py-2 text-base text-fg placeholder:text-muted focus:outline-none focus:ring-1 focus:ring-accent md:text-[13px]"
              />
              <button
                type="button"
                onClick={() => void send()}
                disabled={busy || !input.trim()}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent text-white disabled:opacity-40"
              >
                <Send size={15} />
              </button>
            </div>
            <p className="mt-1.5 text-[10px] text-muted/70">
              질문은 자동으로 기록돼 내 금융 프로필을 만들어요 · 매수/매도 판단은 본인 몫
            </p>
          </div>
        </div>
      ) : null}
    </>
  );
}
