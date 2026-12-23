import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export type Tone = "leaf" | "water" | "warn" | "danger" | "navy" | "quiet";

const TONE: Record<Tone, string> = {
  leaf: "bg-leaf-soft text-leaf-deep",
  water: "bg-water-soft text-water",
  warn: "bg-warn-soft text-warn",
  danger: "bg-danger-soft text-danger",
  navy: "bg-navy text-mint",
  quiet: "bg-soft text-muted",
};

export function Badge({ tone = "quiet", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[12.5px] font-bold", TONE[tone], className)}>
      {children}
    </span>
  );
}
