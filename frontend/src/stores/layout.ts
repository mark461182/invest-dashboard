import { create } from "zustand";
import { persist } from "zustand/middleware";

/** 마켓 대시보드 섹션 기본 순서 — 새 섹션이 생기면 여기 추가 */
export const DEFAULT_MARKET_SECTIONS = ["indices", "volatility", "main", "alerts", "feeds"];

interface LayoutState {
  marketSections: string[];
  setMarketSections: (sections: string[]) => void;
  resetMarket: () => void;
}

export const useLayout = create<LayoutState>()(
  persist(
    (set) => ({
      marketSections: [...DEFAULT_MARKET_SECTIONS],
      setMarketSections: (sections) => set({ marketSections: sections }),
      resetMarket: () => set({ marketSections: [...DEFAULT_MARKET_SECTIONS] }),
    }),
    { name: "invest-dashboard-layout" },
  ),
);

/** 저장된 순서를 기본 목록과 동기화 — 새 섹션은 뒤에 붙이고, 사라진 섹션은 제거 */
export function normalizeSections(stored: string[]): string[] {
  const valid = stored.filter((s) => DEFAULT_MARKET_SECTIONS.includes(s));
  const missing = DEFAULT_MARKET_SECTIONS.filter((s) => !valid.includes(s));
  return [...valid, ...missing];
}
