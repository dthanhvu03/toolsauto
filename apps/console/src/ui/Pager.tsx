import { useRef } from "react";
import { Pagination } from "@ark-ui/react/pagination";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { num } from "@/lib/time";

const CELL = "grid h-10 min-w-10 place-items-center rounded-lg px-2 text-[14px] font-bold text-navy-2 hover:bg-soft disabled:opacity-40 data-[selected]:bg-navy data-[selected]:text-white";

const VI = {
  rootLabel: "Phân trang",
  prevTriggerLabel: "Trang trước",
  nextTriggerLabel: "Trang sau",
  itemLabel: ({ page, totalPages }: { page: number; totalPages: number }) => `Trang ${page} trên ${totalPages}`,
};

/** Phân trang (Ark Pagination). Ẩn khi chỉ có một trang. */
export function Pager({ total, pageSize, page, onPage, unit }: { total: number; pageSize: number; page: number; onPage: (p: number) => void; unit: string }) {
  const root = useRef<HTMLDivElement>(null);
  // Trang mới bắt đầu từ dòng đầu, không bắt anh cuộn ngược lên.
  const go = (p: number) => { onPage(p); root.current?.closest("section")?.scrollIntoView({ block: "start" }); };
  if (total <= pageSize) {
    return total > 0 ? <p className="px-5 py-3 text-[13.5px] text-muted">Tất cả {num(total)} {unit}.</p> : null;
  }
  return (
    <div ref={root} className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3">
      <p className="text-[13.5px] text-muted">
        {num(total)} {unit}
      </p>
      <Pagination.Root count={total} pageSize={pageSize} page={page} siblingCount={1} onPageChange={(d) => go(d.page)} translations={VI} className="flex flex-wrap items-center gap-1">
        <Pagination.PrevTrigger className={CELL} aria-label="Trang trước">
          <ChevronLeft size={18} aria-hidden />
        </Pagination.PrevTrigger>
        <Pagination.Context>
          {(api) =>
            api.pages.map((p, i) =>
              p.type === "page" ? (
                <Pagination.Item key={i} {...p} className={`${CELL} tnum`}>
                  {p.value}
                </Pagination.Item>
              ) : (
                <Pagination.Ellipsis key={i} index={i} className="px-1 text-muted">
                  …
                </Pagination.Ellipsis>
              ),
            )
          }
        </Pagination.Context>
        <Pagination.NextTrigger className={CELL} aria-label="Trang sau">
          <ChevronRight size={18} aria-hidden />
        </Pagination.NextTrigger>
      </Pagination.Root>
    </div>
  );
}
