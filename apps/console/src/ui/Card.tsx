import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cn("overflow-hidden rounded-2xl border border-line bg-card shadow-card", className)}>{children}</section>;
}

/** Đầu thẻ: tên phần, một dòng giải thích, và chỗ cho nút bên phải. */
export function CardHead({ title, hint, action }: { title: string; hint?: ReactNode; action?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
      <div className="min-w-0">
        <h2 className="text-[17px]">{title}</h2>
        {hint ? <p className="mt-0.5 text-[13.5px] text-muted">{hint}</p> : null}
      </div>
      {action}
    </header>
  );
}
