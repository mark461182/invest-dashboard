import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** 한국 종목코드(6자리 숫자) 여부 */
export function isKrCode(code: string): boolean {
  return /^\d{6}$/.test(code);
}

/** 등락 색 클래스: 상승=빨강, 하락=파랑 (한국식) */
export function changeColorClass(v: number | null | undefined): string {
  if (v == null || v === 0) return "text-muted";
  return v > 0 ? "text-up" : "text-down";
}
