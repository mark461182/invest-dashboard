import * as React from "react";

import { cn } from "@/lib/utils";

type Variant = "default" | "red" | "blue" | "outline";

const variantClasses: Record<Variant, string> = {
  default: "bg-card-hover text-muted",
  red: "bg-up/15 text-up",
  blue: "bg-down/15 text-down",
  outline: "border border-border text-muted",
};

export function Badge({
  className,
  variant = "default",
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & { variant?: Variant }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-medium leading-4",
        variantClasses[variant],
        className,
      )}
      {...props}
    />
  );
}
