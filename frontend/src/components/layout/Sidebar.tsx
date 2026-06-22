"use client";

import { Brain, Briefcase, LayoutDashboard } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";
import { useQuotes } from "@/stores/quotes";

const NAV = [
  { href: "/", label: "마켓", icon: LayoutDashboard },
  { href: "/portfolio", label: "포트폴리오", icon: Briefcase },
  { href: "/profile", label: "내 프로필", icon: Brain },
];

export function Sidebar() {
  const pathname = usePathname();
  const connected = useQuotes((s) => s.connected);

  return (
    <aside className="hidden h-screen w-52 shrink-0 flex-col border-r border-border bg-bg px-3 py-4 md:flex">
      <Link href="/" className="mb-6 px-2 text-base font-bold tracking-tight">
        invest<span className="text-accent">.</span>dashboard
      </Link>
      <nav className="flex flex-col gap-1">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
                active ? "bg-card-hover text-fg" : "text-muted hover:bg-card-hover hover:text-fg",
              )}
            >
              <Icon size={16} />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto flex items-center gap-2 px-2 text-xs text-muted">
        <span
          className={cn("inline-block h-2 w-2 rounded-full", connected ? "bg-up" : "bg-border")}
          title={connected ? "실시간 연결됨" : "실시간 연결 안 됨"}
        />
        {connected ? "실시간 연결됨" : "실시간 꺼짐"}
      </div>
    </aside>
  );
}
