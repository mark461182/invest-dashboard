"use client";

import { DisclosureFeed } from "@/components/market/DisclosureFeed";
import { EventCalendarCard } from "@/components/market/EventCalendarCard";
import { FlashFeed } from "@/components/market/FlashFeed";
import { IndexCards } from "@/components/market/IndexCards";
import { NewsFeed } from "@/components/market/NewsFeed";
import { VolatilityCards } from "@/components/market/VolatilityCards";
import { WatchlistTable } from "@/components/market/WatchlistTable";

export default function MarketDashboardPage() {
  return (
    <div className="flex flex-col gap-4">
      <IndexCards />
      <VolatilityCards />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="min-w-0 lg:col-span-2">
          <WatchlistTable />
        </div>
        <div className="min-w-0">
          <EventCalendarCard />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 xl:grid-cols-3">
        <FlashFeed />
        <DisclosureFeed />
        <NewsFeed />
      </div>
    </div>
  );
}
