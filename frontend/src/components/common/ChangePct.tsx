import { fmtSignedPct } from "@/lib/format";
import { changeColorClass, cn } from "@/lib/utils";

/** 등락률 표시: ▲+1.23% / ▼-0.45% (상승 빨강, 하락 파랑) */
export function ChangePct({
  value,
  className,
  arrow = true,
}: {
  value: number | null | undefined;
  className?: string;
  arrow?: boolean;
}) {
  const symbol = value == null || value === 0 ? "" : value > 0 ? "▲" : "▼";
  return (
    <span className={cn("tnum", changeColorClass(value), className)}>
      {arrow && symbol ? `${symbol} ` : ""}
      {fmtSignedPct(value)}
    </span>
  );
}
