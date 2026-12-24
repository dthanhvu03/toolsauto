import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** Ô số liệu: nhãn, con số lớn, một dòng ghi chú. */
export function Tile({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: "good" | "bad" }) {
  return (
    <div className="rounded-2xl border border-line bg-card min-w-0 p-3.5 shadow-card sm:p-4">
      <p className="text-[13px] font-bold sm:text-[13.5px] text-muted">{label}</p>
      <p className={cn("tnum mt-1.5 text-[20px] wrap-anywhere sm:text-[26px] font-extrabold leading-tight tracking-tight", tone === "good" && "text-leaf-deep", tone === "bad" && "text-danger")}>{value}</p>
      {note ? <p className="mt-1 text-[13px] sm:text-[13.5px] text-muted">{note}</p> : null}
    </div>
  );
}
