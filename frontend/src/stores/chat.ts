import { create } from "zustand";

/** 다른 컴포넌트에서 AI 멘토 독을 열고 질문을 미리 채우는 채널 */
interface ChatUIState {
  openTick: number; // 증가할 때마다 ChatDock이 열림
  prefill: string;
  askMentor: (question: string) => void;
  consumePrefill: () => string;
}

export const useChatUI = create<ChatUIState>((set, get) => ({
  openTick: 0,
  prefill: "",
  askMentor: (question) => set((s) => ({ openTick: s.openTick + 1, prefill: question })),
  consumePrefill: () => {
    const q = get().prefill;
    set({ prefill: "" });
    return q;
  },
}));
