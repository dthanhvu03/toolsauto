import { ArrowUpRight, Hammer } from "lucide-react";
import type { NavItem } from "@/shell/nav";
import { Page } from "@/shell/Page";
import { Card } from "@/ui/Card";

/** Màn chưa dựng lại ở trang mới: nói thẳng và đưa đường sang bản đang dùng, không giả vờ có chức năng. */
export function Bridge({ item }: { item: NavItem }) {
  return (
    <Page title={item.label} about={item.about}>
      <Card className="flex flex-col items-start gap-4 p-6 sm:flex-row sm:items-center">
        <span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-water-soft text-water">
          <Hammer size={22} aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[16.5px] font-extrabold">Màn này chưa dựng lại ở trang mới</p>
          <p className="mt-1 text-[14.5px] text-muted">Trong lúc chờ, mọi chức năng của «{item.label}» vẫn dùng được ở bản cũ.</p>
        </div>
        <a href={item.old} className="inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-navy px-4 font-bold text-white hover:bg-navy-2">
          Mở ở bản cũ <ArrowUpRight size={18} aria-hidden />
        </a>
      </Card>
    </Page>
  );
}
