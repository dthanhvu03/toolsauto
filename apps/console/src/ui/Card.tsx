import { useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/cn";

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cn("overflow-hidden rounded-2xl border border-line bg-card shadow-card", className)}>{children}</section>;
}

/** Đầu thẻ: tên phần, một dòng giải thích, và chỗ cho nút bên phải. */
export function CardHead({ title, hint, action }: { title: string; hint?: ReactNode; action?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5 sm:py-4">
      <div className="min-w-0">
        <h2 className="text-[17px]">{title}</h2>
        {hint ? <p className="mt-0.5 text-[13.5px] text-muted">{hint}</p> : null}
      </div>
      {action}
    </header>
  );
}

/** Thẻ «thêm mới»: trên điện thoại gập sẵn để danh sách nằm ngay đầu màn, bấm tên thẻ thì mở. Màn rộng luôn mở. */
export function FoldCard({ title, hint, children }: { title: string; hint?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <Card>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex min-h-[52px] w-full items-center justify-between gap-3 px-5 text-left text-[16px] font-extrabold sm:hidden">
        {title}
        <ChevronDown size={20} aria-hidden className={cn("shrink-0 text-leaf transition-transform", open && "rotate-180")} />
      </button>
      <div className="hidden sm:block"><CardHead title={title} hint={hint} /></div>
      <div className={cn("border-t border-line sm:block sm:border-t-0", !open && "hidden")}>
        {hint ? <p className="px-5 pt-4 text-[13.5px] text-muted sm:hidden">{hint}</p> : null}
        {children}
      </div>
    </Card>
  );
}
