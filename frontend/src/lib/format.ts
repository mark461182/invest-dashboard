/** 숫자/날짜 포맷 — 원화 천단위 콤마, 달러 소수 2자리, 퍼센트 부호 */

export function fmtKRW(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return Math.round(v).toLocaleString("ko-KR");
}

export function fmtUSD(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function fmtPrice(v: number | null | undefined, currency: string): string {
  if (v == null || Number.isNaN(v)) return "—";
  return currency === "USD" ? `$${fmtUSD(v)}` : fmtKRW(v);
}

export function fmtPct(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${v.toFixed(2)}%`;
}

export function fmtSignedPct(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  const sign = v > 0 ? "+" : "";
  return `${sign}${v.toFixed(2)}%`;
}

export function fmtVolume(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  if (v >= 1_0000_0000) return `${(v / 1_0000_0000).toFixed(1)}억`;
  if (v >= 1_0000) return `${(v / 1_0000).toFixed(1)}만`;
  return Math.round(v).toLocaleString("ko-KR");
}

/** 원화 큰 금액: 조/억 단위 축약 */
export function fmtKrwCompact(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  const abs = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (abs >= 1_0000_0000_0000) return `${sign}${(abs / 1_0000_0000_0000).toFixed(2)}조`;
  if (abs >= 1_0000_0000) return `${sign}${(abs / 1_0000_0000).toFixed(1)}억`;
  if (abs >= 1_0000) return `${sign}${(abs / 1_0000).toFixed(0)}만`;
  return `${sign}${Math.round(abs).toLocaleString("ko-KR")}`;
}

/** "2026-06-10" | ISO → "06.10" 같은 짧은 표기 */
export function fmtDate(s: string | null | undefined): string {
  if (!s) return "—";
  const d = s.slice(0, 10);
  const parts = d.split("-");
  if (parts.length === 3) return `${parts[1]}.${parts[2]}`;
  return d;
}

export function fmtDateTime(s: string | null | undefined): string {
  if (!s) return "—";
  return s.slice(0, 16).replace("T", " ");
}
