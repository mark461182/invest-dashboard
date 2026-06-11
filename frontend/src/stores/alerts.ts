import { create } from "zustand";

export interface AlertToast {
  key: number;
  message: string;
  code: string | null;
}

interface AlertsState {
  toasts: AlertToast[];
  push: (t: { message: string; code: string | null }) => void;
  dismiss: (key: number) => void;
}

let seq = 0;
const TOAST_MS = 10_000;

export const useAlertToasts = create<AlertsState>((set) => ({
  toasts: [],
  push: (t) => {
    const key = ++seq;
    set((s) => ({ toasts: [...s.toasts, { ...t, key }] }));
    setTimeout(() => set((s) => ({ toasts: s.toasts.filter((x) => x.key !== key) })), TOAST_MS);
  },
  dismiss: (key) => set((s) => ({ toasts: s.toasts.filter((x) => x.key !== key) })),
}));
