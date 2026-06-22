import type { Metadata, Viewport } from "next";

import { ChatDock } from "@/components/ai/ChatDock";
import { BriefingModal } from "@/components/common/BriefingModal";
import { Toaster } from "@/components/common/Toaster";
import { MobileNav } from "@/components/layout/MobileNav";
import { Sidebar } from "@/components/layout/Sidebar";
import { TopBar } from "@/components/layout/TopBar";

import "./globals.css";

export const metadata: Metadata = {
  title: "투자 대시보드",
  description: "개인 투자 대시보드 — 한국/미국 주식 펀더멘탈 + 이벤트 드리븐",
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, statusBarStyle: "black-translucent", title: "대시보드" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#0e1011",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko">
      <body className="font-sans">
        <div className="flex h-screen overflow-hidden">
          <Sidebar />
          <div className="flex min-w-0 flex-1 flex-col">
            <TopBar />
            {/* pb-20: 모바일 하단 탭바 높이만큼 여백 (데스크탑은 탭바 없음) */}
            <main className="min-h-0 flex-1 overflow-y-auto p-3 pb-20 md:p-5 md:pb-5">{children}</main>
          </div>
        </div>
        <MobileNav />
        <ChatDock />
        <Toaster />
        <BriefingModal />
      </body>
    </html>
  );
}
