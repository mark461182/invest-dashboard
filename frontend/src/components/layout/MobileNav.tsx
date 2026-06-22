"use client";

import { Brain, Briefcase, LayoutDashboard } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "마켓", icon: LayoutDashboard },
  { href: "/portfolio", label: "포트폴리오", icon: Briefcase },
  { href: "/profile", label: "프로필", icon: Brain },
];

/** 모바일 하단 탭 내비게이션 — 데스크탑(md+)에서는 좌측 Sidebar가 대신한다.
 *  pb-[env(safe-area-inset-bottom)]: iOS 홈 인디케이터 영역 회피 (PWA standalone). */
export function MobileNav() {
  const pathname = usePathname();

  return (
    <nav className="fixed inset-x-0 bottom-0 z-40 flex border-t border-border bg-bg pb-[env(safe-area-inset-bottom)] md:hidden">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            className={cn(
              "flex flex-1 flex-col items-center gap-0.5 py-2 text-[10px] transition-colors",
              active ? "text-accent" : "text-muted",
            )}
          >
            <Icon size={20} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
