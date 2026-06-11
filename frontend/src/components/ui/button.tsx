"use client";

import * as React from "react";

import { cn } from "@/lib/utils";

type Variant = "default" | "ghost" | "outline" | "danger";
type Size = "sm" | "md";

const variantClasses: Record<Variant, string> = {
  default: "bg-accent text-white hover:opacity-90",
  ghost: "bg-transparent text-fg hover:bg-card-hover",
  outline: "border border-border bg-transparent text-fg hover:bg-card-hover",
  danger: "bg-up text-white hover:opacity-90",
};

const sizeClasses: Record<Size, string> = {
  sm: "h-7 px-2.5 text-xs",
  md: "h-9 px-4 text-sm",
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "md", ...props }, ref) => (
    <button
      ref={ref}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:pointer-events-none disabled:opacity-50",
        variantClasses[variant],
        sizeClasses[size],
        className,
      )}
      {...props}
    />
  ),
);
Button.displayName = "Button";
