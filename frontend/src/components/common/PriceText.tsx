"use client";

import { fmtPrice } from "@/lib/format";
import { changeColorClass, cn } from "@/lib/utils";

/**
 * 가격 텍스트 + 갱신 플래시.
 * - seq가 바뀔 때마다 key가 바뀌어 flash 애니메이션이 다시 트리거된다.
 * - dir: "up"(빨강 플래시) | "down"(파랑 플래시)
 * - colorBy: 양수=빨강, 음수=파랑 텍스트 (등락 기준 색)
 */
export function PriceText({
  value,
  currency = "KRW",
  colorBy,
  dir,
  seq,
  className,
}: {
  value: number | null | undefined;
  currency?: string;
  colorBy?: number | null;
  dir?: "up" | "down" | null;
  seq?: number;
  className?: string;
}) {
  const flashClass = dir === "up" ? "flash-up" : dir === "down" ? "flash-down" : "";
  return (
    <span
      key={seq ?? 0}
      className={cn(
        "tnum rounded px-0.5",
        colorBy !== undefined ? changeColorClass(colorBy) : "",
        flashClass,
        className,
      )}
    >
      {fmtPrice(value, currency)}
    </span>
  );
}
