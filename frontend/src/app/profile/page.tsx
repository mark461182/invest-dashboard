"use client";

import { RefreshCw, X } from "lucide-react";
import { useState } from "react";

import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { aiHttpBase } from "@/lib/ai";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import type { AiHistoryItem, AiProfile, PredictionsResponse } from "@/types/api";

const PRED_STATUS: Record<string, { label: string; variant: "red" | "blue" | "outline" | "default" }> = {
  correct: { label: "적중", variant: "red" },
  wrong: { label: "빗나감", variant: "blue" },
  unclear: { label: "애매", variant: "outline" },
  pending: { label: "대기", variant: "default" },
};

const LEVEL_ORDER = ["입문", "감잡음", "이해", "설명가능"];

function levelBadgeVariant(level: string): "default" | "red" | "blue" | "outline" {
  if (level === "설명가능") return "red";
  if (level === "이해") return "blue";
  return "outline";
}

/** 내 금융 프로필 — AI 멘토 Q&A에서 합성된 지식 노트·경향 */
export default function ProfilePage() {
  const { data: profile, loading, refetch } = useApi<AiProfile>("/api/ai/profile");
  const { data: history } = useApi<AiHistoryItem[]>("/api/ai/history?limit=10");
  const { data: preds, refetch: refetchPreds } = useApi<PredictionsResponse>("/api/predictions");

  const judgePrediction = async (id: number, status: "correct" | "wrong") => {
    try {
      await fetch(`${aiHttpBase()}/api/predictions/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status, note: "수동 판정" }),
      });
      refetchPreds();
    } catch {
      /* 폴링 동기화 */
    }
  };

  const deletePrediction = async (id: number) => {
    try {
      await fetch(`${aiHttpBase()}/api/predictions/${id}`, { method: "DELETE" });
      refetchPreds();
    } catch {
      /* 폴링 동기화 */
    }
  };
  const [refreshing, setRefreshing] = useState(false);
  const [refreshMsg, setRefreshMsg] = useState<string | null>(null);

  const runRefresh = async () => {
    setRefreshing(true);
    setRefreshMsg(null);
    try {
      const res = await fetch(`${aiHttpBase()}/api/ai/profile/refresh`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? `HTTP ${res.status}`);
      setRefreshMsg(
        data.skipped
          ? `스킵: ${data.skipped}`
          : `합성 완료 — 노트 ${data.notes}개 · 경향 ${data.traits}개 (Q&A ${data.messages}건 반영)`,
      );
      refetch();
    } catch (e) {
      setRefreshMsg(`실패: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setRefreshing(false);
    }
  };

  if (loading && !profile) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  const notes = profile?.notes ?? [];
  const traits = profile?.traits ?? [];
  const stats = profile?.stats;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-bold">내 금융 프로필</h1>
          <p className="mt-0.5 text-xs text-muted">
            AI 멘토에게 한 질문에서 합성된 나의 지식 지도 · 누적 Q&A{" "}
            <span className="tnum">{stats?.total_messages ?? 0}</span>건
            {stats && stats.unprofiled_messages > 0 ? (
              <span> · 미반영 {stats.unprofiled_messages}건</span>
            ) : null}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {refreshMsg ? <span className="text-xs text-muted">{refreshMsg}</span> : null}
          <Button size="sm" onClick={() => void runRefresh()} disabled={refreshing || !profile?.available}>
            <RefreshCw size={13} className={refreshing ? "animate-spin" : ""} />
            프로필 갱신
          </Button>
        </div>
      </div>

      {profile != null && !profile.available ? (
        <Card>
          <CardContent>
            <EmptyState
              title="AI 멘토가 꺼져 있어요"
              hint=".env에 ANTHROPIC_API_KEY를 설정하면 질문이 기록되고 프로필이 만들어집니다"
            />
          </CardContent>
        </Card>
      ) : null}

      {/* 경향 */}
      <Card>
        <CardHeader>
          <CardTitle>관찰된 경향</CardTitle>
          <span className="text-[10px] text-muted">근거 3회 이상일 때만 생성 (확증편향 방지)</span>
        </CardHeader>
        <CardContent>
          {traits.length === 0 ? (
            <EmptyState title="아직 경향 없음" hint="질문이 쌓이고 야간 합성(04:30)이 돌면 나타나요" />
          ) : (
            <ul className="space-y-3">
              {traits.map((t) => (
                <li key={t.trait} className="rounded-lg border border-border p-3">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-medium">{t.trait}</p>
                    <span className="tnum shrink-0 text-xs text-muted">근거 {t.evidence_count}회</span>
                  </div>
                  <p className="mt-1 text-xs text-muted">{t.basis}</p>
                  <div className="mt-2 h-1 w-full overflow-hidden rounded bg-card-hover">
                    <div
                      className="h-full rounded bg-accent"
                      style={{ width: `${Math.round(t.confidence * 100)}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {/* 지식 노트 */}
      <Card>
        <CardHeader>
          <CardTitle>지식 노트</CardTitle>
          <span className="text-[10px] text-muted">{notes.length}개 개념</span>
        </CardHeader>
        <CardContent>
          {notes.length === 0 ? (
            <EmptyState
              title="아직 지식 노트 없음"
              hint="우측 하단 AI 멘토에게 궁금한 개념을 물어보세요"
            />
          ) : (
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {[...notes]
                .sort((a, b) => LEVEL_ORDER.indexOf(b.level) - LEVEL_ORDER.indexOf(a.level))
                .map((n) => (
                  <div key={n.concept} className="rounded-lg border border-border p-3">
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate text-sm font-semibold">{n.concept}</p>
                      <Badge variant={levelBadgeVariant(n.level)}>{n.level}</Badge>
                    </div>
                    <p className="mt-1.5 line-clamp-3 text-xs leading-relaxed text-muted">{n.summary}</p>
                    <p className="tnum mt-2 text-[10px] text-muted/70">
                      질문 {n.evidence_count}회 · 최근 {fmtDateTime(n.last_seen)}
                    </p>
                  </div>
                ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* 예측 기록 — 판단→결과→사후평가 */}
      <Card>
        <CardHeader>
          <CardTitle>예측 기록</CardTitle>
          {preds?.stats.hit_rate != null ? (
            <span className="tnum text-xs font-bold text-fg">
              적중률 {preds.stats.hit_rate}%{" "}
              <span className="font-normal text-muted">
                ({preds.stats.correct}승 {preds.stats.wrong}패 · 대기 {preds.stats.pending})
              </span>
            </span>
          ) : (
            <span className="text-[10px] text-muted">종목 예측은 만기일 자동 판정</span>
          )}
        </CardHeader>
        <CardContent>
          {!preds || preds.items.length === 0 ? (
            <EmptyState
              title="아직 예측 기록 없음"
              hint='멘토에게 "삼성전자 한 달 안에 오를 것 같아, 기록해줘"라고 말해보세요'
            />
          ) : (
            <ul className="space-y-2">
              {preds.items.map((p) => {
                const st = PRED_STATUS[p.status] ?? PRED_STATUS.pending;
                return (
                  <li key={p.id} className="rounded-lg border border-border p-3">
                    <div className="flex items-center gap-2">
                      <Badge variant={st.variant}>{st.label}</Badge>
                      <span className="text-sm font-medium">{p.subject}</span>
                      <span className={cn("text-xs", p.direction === "up" ? "text-up" : p.direction === "down" ? "text-down" : "text-muted")}>
                        {p.direction_ko} 예측
                      </span>
                      <span className="tnum ml-auto text-[10px] text-muted">만기 {p.due_date}</span>
                      <button
                        type="button"
                        onClick={() => void deletePrediction(p.id)}
                        title="예측 삭제"
                        className="shrink-0 rounded p-0.5 text-muted/60 hover:bg-card-hover hover:text-fg"
                      >
                        <X size={13} />
                      </button>
                    </div>
                    <p className="mt-1 text-xs text-muted">{p.statement}</p>
                    {p.eval_note ? <p className="tnum mt-1 text-[11px] text-muted/80">{p.eval_note}</p> : null}
                    {p.status === "unclear" || (p.status === "pending" && p.code == null) ? (
                      <div className="mt-2 flex gap-2">
                        <button
                          type="button"
                          onClick={() => void judgePrediction(p.id, "correct")}
                          className="rounded-md bg-up/15 px-2 py-1 text-[11px] font-medium text-up hover:bg-up/25"
                        >
                          맞았어
                        </button>
                        <button
                          type="button"
                          onClick={() => void judgePrediction(p.id, "wrong")}
                          className="rounded-md bg-down/15 px-2 py-1 text-[11px] font-medium text-down hover:bg-down/25"
                        >
                          틀렸어
                        </button>
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </CardContent>
      </Card>

      {/* 최근 질문 */}
      <Card>
        <CardHeader>
          <CardTitle>최근 대화</CardTitle>
        </CardHeader>
        <CardContent>
          {!history || history.length === 0 ? (
            <EmptyState title="대화 기록 없음" />
          ) : (
            <ul className="space-y-2">
              {history.map((m) => (
                <li key={m.id} className="flex items-start gap-2 text-xs">
                  <span
                    className={cn(
                      "mt-0.5 shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium",
                      m.role === "user" ? "bg-accent/15 text-accent" : "bg-card-hover text-muted",
                    )}
                  >
                    {m.role === "user" ? "나" : "멘토"}
                  </span>
                  <p className="line-clamp-2 flex-1 leading-relaxed text-fg/90">{m.content}</p>
                  {m.code ? <Badge variant="outline">{m.code}</Badge> : null}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
