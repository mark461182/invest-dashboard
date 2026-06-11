/** 데이터 없음/키 미설정 등의 빈 상태 표시 */
export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1 py-10 text-center">
      <p className="text-sm text-muted">{title}</p>
      {hint ? <p className="text-xs text-muted/70">{hint}</p> : null}
    </div>
  );
}
