import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowUpRight } from "lucide-react";
import { get } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Card, CardHead } from "@/ui/Card";
import { Pager } from "@/ui/Pager";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tile } from "@/ui/Tile";

const PER_PAGE = 50;
type Row = { at: string | null; bot: "cashbot" | "store"; dir: "in" | "out"; kind: string; label: string; amount: number; party: string; ref: string };
type Feed = { days: number; total: number; totals: { in: number; out: number }; page: number; pages: number; rows: Row[]; errors: string[] };

const DAYS = [{ value: "7", label: "7 ngày" }, { value: "30", label: "30 ngày" }, { value: "90", label: "90 ngày" }, { value: "3650", label: "Từ đầu" }];
const BOTS = [{ value: "", label: "Cả hai bot" }, { value: "cashbot", label: "Cashbot" }, { value: "store", label: "AI Store" }];
const DIRS = [{ value: "", label: "Vào và ra" }, { value: "in", label: "Tiền vào" }, { value: "out", label: "Tiền ra" }];
const SETTLE: Record<string, string> = { MATCHED: "đã khớp", EVIDENCE_PENDING: "chờ chứng từ", DISPUTED: "đang lệch", REVERSED: "đã đảo" };
/** Máy chủ ghi «Shopee trả kỳ 2026-12 (Sàn báo, chưa xác nhận về TK)» và «Kỳ #9 · MATCHED»: viết lại cho dễ đọc. */
function words(r: Row): { title: string; ref: string; unconfirmed: boolean } {
  if (r.kind !== "shopee") return { title: r.label, ref: r.ref, unconfirmed: false };
  const month = r.label.match(/(\d{4})-(\d{2})/);
  const id = r.ref.match(/#(\d+)\s*·\s*(\w+)/);
  return {
    title: `${r.party} chuyển hoa hồng${month ? ` tháng ${month[2]}/${month[1]}` : ""}`,
    ref: id ? `Đợt #${id[1]} · ${SETTLE[id[2]] ?? id[2].toLowerCase()}` : r.ref,
    unconfirmed: r.label.includes("chưa xác nhận"),
  };
}

export function MoneyLedger() {
  const f = useFilters();
  const days = DAYS.some((d) => d.value === f.get("ngay")) ? f.get("ngay") : "30";
  const bot = f.get("bot") === "cashbot" || f.get("bot") === "store" ? f.get("bot") : "";
  const dir = f.get("chieu") === "in" || f.get("chieu") === "out" ? f.get("chieu") : "";
  const q = useQuery({
    queryKey: ["ledger", days, bot, dir, f.page],
    queryFn: () => get<Feed>(`/bots/api/transactions?days=${days}&bot=${bot}&direction=${dir}&page=${f.page}&per_page=${PER_PAGE}`),
    placeholderData: keepPreviousData,
  });
  const d = q.data;
  const span = days === "3650" ? "Từ đầu tới giờ" : `Trong ${DAYS.find((x) => x.value === days)?.label ?? ""}`;

  return (
    <Page title="Sổ tiền ra vào" about="Từng lần tiền thật vào hoặc ra của hai bot: sàn chuyển hoa hồng, khách nạp ví, chuyển tiền khách rút, nạp vốn cho nguồn hàng, chi phí. Màn này chỉ để xem.">
      <div className="flex flex-wrap gap-3">
        <Segments label="Khoảng thời gian" value={days} onChange={(v) => f.set({ ngay: !v || v === "30" ? null : v })} items={DAYS} />
        <Segments label="Bot nào" value={bot} onChange={(v) => f.set({ bot: v || null })} items={BOTS} />
        <Segments label="Tiền vào hay ra" value={dir} onChange={(v) => f.set({ chieu: v || null })} items={DIRS} />
      </div>
      {q.isPending ? (
        <Card><Loading rows={8} /></Card>
      ) : q.isError || !d ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <div className={cn("grid gap-5", q.isPlaceholderData && "opacity-60")}>
          {d.errors.length ? <p className="rounded-xl bg-warn-soft px-4 py-3 text-[14.5px] font-semibold text-warn">Thiếu dữ liệu: {d.errors.join(" · ")}</p> : null}
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Tile label="Tiền vào" value={dir === "out" ? "—" : vnd(d.totals.in)} note={dir === "out" ? "Đang chỉ xem tiền ra" : span} tone={dir === "out" ? undefined : "good"} />
            <Tile label="Tiền ra" value={dir === "in" ? "—" : vnd(d.totals.out)} note={dir === "in" ? "Đang chỉ xem tiền vào" : span} />
            <Tile label="Vào trừ ra" value={dir ? "—" : vnd(d.totals.in - d.totals.out)} note={dir ? "Chọn «Vào và ra» để xem" : "Chênh lệch tiền mặt, không phải lãi"} tone={!dir && d.totals.in - d.totals.out < 0 ? "bad" : undefined} />
            <Tile label="Số lần tiền ra vào" value={num(d.total)} />
          </div>

          <Card>
            <CardHead title="Từng lần tiền ra vào" hint="Mới nhất ở trên. Tiền khách nạp ví là tiền giữ hộ; khoản sàn mới báo mà anh chưa xác nhận về tài khoản cũng tính vào «tiền vào» và có nhãn riêng." />
            {d.rows.length === 0 ? <Empty title="Không có lần nào khớp bộ lọc" /> : (
              <ul>
                {d.rows.map((r, i) => {
                  const w = words(r);
                  const incoming = r.dir === "in";
                  return (
                    <li key={`${r.at}-${r.kind}-${r.ref}-${i}`} className="flex items-start gap-x-3 border-t sm:items-center sm:gap-x-4 border-line px-5 py-3 first:border-t-0">
                      <span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-full", incoming ? "bg-leaf-soft text-leaf-deep" : "bg-water-soft text-water")} aria-hidden>
                        {incoming ? <ArrowDownLeft size={18} /> : <ArrowUpRight size={18} />}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="flex flex-wrap items-center gap-2 font-bold wrap-anywhere">
                          {w.title}
                          <Badge tone={r.bot === "cashbot" ? "leaf" : "water"}>{r.bot === "cashbot" ? "Cashbot" : "AI Store"}</Badge>
                          {w.unconfirmed ? <Badge tone="warn">chưa xác nhận về tài khoản</Badge> : null}
                        </p>
                        <p className="tnum text-[13.5px] text-muted wrap-anywhere">{r.at ? whenIso(r.at) : "chưa rõ giờ"}{r.kind !== "shopee" && r.party ? ` · ${r.party}` : ""}{w.ref ? ` · ${w.ref}` : ""}</p>
                      </div>
                      <p className={cn("tnum shrink-0 text-right text-[15.5px] font-extrabold", incoming ? "text-leaf-deep" : "text-ink")}>
                        <span className="sr-only">{incoming ? "Tiền vào" : "Tiền ra"} </span>{incoming ? "+" : "−"}{vnd(r.amount)}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
            <Pager total={d.total} pageSize={PER_PAGE} page={d.page} onPage={(p) => f.set({ trang: p })} unit="lần" />
          </Card>
        </div>
      )}
    </Page>
  );
}
