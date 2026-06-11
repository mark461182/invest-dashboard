"use client";

import {
  closestCenter,
  DndContext,
  type DragEndEvent,
  PointerSensor,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import { arrayMove, SortableContext, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { GripVertical, LayoutGrid, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";

import { AlertsCard } from "@/components/market/AlertsCard";
import { DisclosureFeed } from "@/components/market/DisclosureFeed";
import { EventCalendarCard } from "@/components/market/EventCalendarCard";
import { FlashFeed } from "@/components/market/FlashFeed";
import { IndexCards } from "@/components/market/IndexCards";
import { NewsFeed } from "@/components/market/NewsFeed";
import { VolatilityCards } from "@/components/market/VolatilityCards";
import { WatchlistTable } from "@/components/market/WatchlistTable";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { normalizeSections, useLayout } from "@/stores/layout";

const SECTION_LABELS: Record<string, string> = {
  indices: "지수",
  volatility: "변동성",
  main: "워치리스트 · 일정",
  alerts: "알림",
  feeds: "속보 · 공시 · 뉴스",
};

function renderSection(id: string) {
  switch (id) {
    case "indices":
      return <IndexCards />;
    case "volatility":
      return <VolatilityCards />;
    case "main":
      return (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="min-w-0 lg:col-span-2">
            <WatchlistTable />
          </div>
          <div className="min-w-0">
            <EventCalendarCard />
          </div>
        </div>
      );
    case "alerts":
      return <AlertsCard />;
    case "feeds":
      return (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 xl:grid-cols-3">
          <FlashFeed />
          <DisclosureFeed />
          <NewsFeed />
        </div>
      );
    default:
      return null;
  }
}

function SortableSection({
  id,
  editing,
  children,
}: {
  id: string;
  editing: boolean;
  children: React.ReactNode;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id,
    disabled: !editing,
  });

  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn("relative", isDragging && "z-50 opacity-90")}
    >
      {editing ? (
        <div className="mb-1 flex items-center gap-1.5">
          <button
            type="button"
            {...attributes}
            {...listeners}
            className="flex cursor-grab items-center gap-1 rounded-md bg-card-hover px-2 py-1 text-[11px] text-muted active:cursor-grabbing"
          >
            <GripVertical size={12} />
            {SECTION_LABELS[id] ?? id}
          </button>
        </div>
      ) : null}
      <div className={cn(editing && "rounded-xl ring-1 ring-accent/30")}>{children}</div>
    </div>
  );
}

export default function MarketDashboardPage() {
  const stored = useLayout((s) => s.marketSections);
  const setSections = useLayout((s) => s.setMarketSections);
  const resetMarket = useLayout((s) => s.resetMarket);
  const [editing, setEditing] = useState(false);

  const sections = useMemo(() => normalizeSections(stored), [stored]);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));

  const onDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (over == null || active.id === over.id) return;
    const from = sections.indexOf(String(active.id));
    const to = sections.indexOf(String(over.id));
    if (from < 0 || to < 0) return;
    setSections(arrayMove(sections, from, to));
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-end gap-2">
        {editing ? (
          <Button size="sm" variant="outline" onClick={resetMarket}>
            <RotateCcw size={12} />
            기본 배치
          </Button>
        ) : null}
        <Button size="sm" variant={editing ? "default" : "ghost"} onClick={() => setEditing((v) => !v)}>
          <LayoutGrid size={13} />
          {editing ? "완료" : "배치 편집"}
        </Button>
      </div>

      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={sections} strategy={verticalListSortingStrategy}>
          <div className="flex flex-col gap-4">
            {sections.map((id) => (
              <SortableSection key={id} id={id} editing={editing}>
                {renderSection(id)}
              </SortableSection>
            ))}
          </div>
        </SortableContext>
      </DndContext>
    </div>
  );
}
