import type { Metadata } from "next";

import { ChatDock } from "@/components/ai/ChatDock";
import { BriefingModal } from "@/components/common/BriefingModal";
import { Toaster } from "@/components/common/Toaster";
import { Sidebar } from "@/components/layout/Sidebar";
import { TopBar } from "@/components/layout/TopBar";

import "./globals.css";

export const metadata: Metadata = {
  title: "투자 대시보드",
  description: "개인 투자 대시보드 — 한국/미국 주식 펀더멘탈 + 이벤트 드리븐",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko">
      <body className="font-sans">
        <div className="flex h-screen overflow-hidden">
          <Sidebar />
          <div className="flex min-w-0 flex-1 flex-col">
            <TopBar />
            <main className="min-h-0 flex-1 overflow-y-auto p-5">{children}</main>
          </div>
        </div>
        <ChatDock />
        <Toaster />
        <BriefingModal />
      </body>
    </html>
  );
}
