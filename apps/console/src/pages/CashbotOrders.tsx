import { useCallback, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronRight } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { PLATFORMS, asPlatform, siteName } from "@/lib/platform";
import { vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Drawer } from "@/ui/Drawer";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { Tile } from "@/ui/Tile";
import { say } from "@/ui/toast";

const API = "/bots/api/commissions";
type List = "alert" | "pending" | "seen" | "changed" | "approved" | "rejected";
type Row = {
  id: string; order: string | null; item: string; platform: string; user: string; purchased_at: string | null; gmv: number | null;
  first_commission: number | null; commission: number | null; cashback: number | null; owner: number | null;
  validation: string | null; validation_label: string; reason: string; settled: boolean; fraud: boolean; reviewed_at: string | null; can_ack: boolean;
};
type Data = { list: List; counts: Record<List | "total", number>; by_platform?: Record<string, number>; rows: Row[] };
type Detail = Row & { synced_at: string | null; fee: number | null; tax: number | null; changes: { field: string; old: string | null; new: string | null; significant: boolean; at: string | null }[] };

/** Tên mục theo việc anh cần làm, gọi «sàn» chung vì đơn có cả Shopee lẫn TikTok. */
const LISTS: { value: List; label: string; about: string }[] = [
  { value: "alert", label: "Cần anh xem", about: "Sàn báo gian lận hoặc trạng thái lạ. Xem xong thì đánh dấu để khỏi hiện lại." },
  { value: "pending", label: "Chờ sàn duyệt", about: "Đơn bình thường, sàn chưa chốt hoa hồng. Không cần làm gì." },
  { value: "seen", label: "Đã xem, chờ sàn", about: "Cảnh báo anh đã xem; còn chờ sàn xử lý." },
  { value: "changed", label: "Hoa hồng bị đổi", about: "Sàn sửa số hoa hồng sau lần báo đầu." },
  { value: "approved", label: "Sàn đã trả", about: "Hoa hồng đã nằm trong một kỳ sàn trả đã khớp." },
  { value: "rejected", label: "Bị từ chối, huỷ", about: "Đơn huỷ hoặc sàn không tính hoa hồng." },
];
/** Mã trạng thái thô của sàn → chữ. Giống bảng STATUS_WORDS ở apps/cashback/insights.py; mã lạ giữ nguyên. */
const WORDS: Record<string, string> = {
  PENDING: "chờ xử lý", UNPAID: "chưa thanh toán", PAID: "đã thanh toán", COMPLETED: "hoàn thành", CANCELLED: "đã huỷ", CANCELED: "đã huỷ",
  APPROVED: "đã duyệt", REJECTED: "bị từ chối", FRAUD: "gian lận", NEEDS_REVIEW: "cần kiểm tra", UNKNOWN: "chưa rõ",
};
const word = (v: string | null) => (v == null || v === "" ? "—" : (WORDS[v.toUpperCase()] ?? v));
const site = (r: { platform: string }) => siteName(r.platform);
const tone = (r: Row): Tone => (r.settled ? "leaf" : r.fraud ? "danger" : r.can_ack ? "warn" : r.validation === "REJECTED" ? "quiet" : "water");

function OrderDrawer({ id, onClose, onAck, busy }: { id: string | null; onClose: () => void; onAck: (ids: string[]) => void; busy: boolean }) {
  const q = useQuery({ queryKey: ["cashbot-orders", "one", id], queryFn: () => get<Detail>(`${API}/${encodeURIComponent(id!)}`), enabled: id != null });
  const d = q.data;
  return (
    <Drawer open={id != null} onClose={onClose} title={d?.item ?? "Chi tiết đơn"}>
      {q.isPending ? (
        <Loading rows={5} />
      ) : q.isError ? (
        <Failed error={q.error} retry={() => q.refetch()} />
      ) : d ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={tone(d)}>{d.validation_label}</Badge>
            {d.reason ? <span className="text-[14.5px] text-navy-2">{d.reason}</span> : null}
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Tile label={`${site(d)} báo`} value={vnd(d.commission)} note={d.first_commission != null && d.first_commission !== d.commission ? `ban đầu ${vnd(d.first_commission)}` : undefined} />
            <Tile label="Khách nhận" value={vnd(d.cashback)} />
            <Tile label="Anh giữ" value={vnd(d.owner)} />
          </div>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 rounded-xl border border-line bg-card p-4 text-[14.5px]">
            {([
              ["Mã đơn", <span className="font-mono wrap-anywhere">{d.order ?? "—"}</span>],
              ["Khách", d.user],
              ["Mua lúc", whenIso(d.purchased_at)],
              ["Giá trị đơn", vnd(d.gmv)],
              ["Để dành", `phí sàn ${vnd(d.fee)} · thuế ${vnd(d.tax)}`],
              [`Tiền ${site(d)}`, d.settled ? "đã trả, nằm trong kỳ đã khớp" : "chưa trả, chưa nằm trong kỳ nào đã khớp"],
              ["Cập nhật từ sàn", whenIso(d.synced_at)],
              ...(d.reviewed_at ? [["Anh đã xem", whenIso(d.reviewed_at)] as const] : []),
            ] as const).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted">{k}</dt>
                <dd className="font-semibold">{v}</dd>
              </div>
            ))}
          </dl>
          {d.can_ack ? (
            <Button busy={busy} onClick={() => onAck([d.id])}>
              <Check size={17} aria-hidden /> Đã xem cảnh báo này
            </Button>
          ) : null}
          <section>
            <h3 className="mb-2 text-[15.5px]">Sàn đã đổi gì ở đơn này</h3>
            {d.changes.length === 0 ? <p className="text-[14.5px] text-muted">Chưa đổi gì kể từ lần báo đầu.</p> : (
              <ol className="space-y-2 border-l-2 border-line pl-4">
                {d.changes.map((c, i) => (
                  <li key={i} className="text-[14.5px]">
                    <span className="block text-[13px] text-muted">{whenIso(c.at)}</span>
                    <span className="wrap-anywhere">{c.field}: {word(c.old)} → <b>{word(c.new)}</b></span>
                    {c.significant ? <Badge tone="warn" className="ml-2">Đáng chú ý</Badge> : null}
                  </li>
                ))}
              </ol>
            )}
          </section>
        </>
      ) : null}
    </Drawer>
  );
}

export function CashbotOrders() {
  const f = useFilters();
  const qc = useQueryClient();
  const list = (LISTS.find((l) => l.value === f.get("loc"))?.value ?? "alert") as List;
  const text = f.get("tim");
  const platform = asPlatform(f.get("san"));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [openId, setOpenId] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["cashbot-orders", list, text, platform], queryFn: () => get<Data>(`${API}?${new URLSearchParams({ list, q: text, platform })}`), placeholderData: keepPreviousData });
  const d = q.data;
  const ackable = useMemo(() => (d?.rows ?? []).filter((r) => r.can_ack).map((r) => r.id), [d]);
  const chosen = ackable.filter((id) => picked.has(id));
  const allOn = ackable.length > 0 && chosen.length === ackable.length;

  const ack = useMutation({
    mutationFn: (ids: string[]) => send<{ done: string[]; skipped: string[] }>(`${API}/review`, "POST", { ids }),
    onSuccess: (r) => {
      say.ok(`Đã đánh dấu ${r.done.length} đơn là đã xem.${r.skipped.length ? ` Bỏ qua ${r.skipped.length} đơn không còn cảnh báo.` : ""}`);
      setPicked(new Set());
      qc.invalidateQueries({ queryKey: ["cashbot-orders"] });
    },
    onError: say.fail,
  });
  const toggle = (id: string, on: boolean) => setPicked((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  const current = LISTS.find((l) => l.value === list)!;

  return (
    <Page title="Hoa hồng từng đơn" about="Mỗi đơn khách mua qua Cashbot: sàn báo bao nhiêu hoa hồng, khách nhận bao nhiêu, anh giữ bao nhiêu, và đơn nào có cảnh báo cần anh xem."
      action={<Segments label="Chọn sàn" value={platform} onChange={(v) => { setPicked(new Set()); f.set({ san: v || null }); }} items={PLATFORMS.map((p) => ({ ...p, count: p.value ? d?.by_platform?.[p.value] : undefined }))} />}
    >
      <p className="rounded-2xl bg-water-soft px-5 py-3.5 text-[14.5px] text-navy">
        <b>«Đã xem» không phải là duyệt tiền.</b> Nó chỉ ghi rằng anh đã đọc cảnh báo của đơn đó: không đổi hoa hồng, không đổi ví khách. Tiền chỉ vào ví khách khi kỳ sàn trả đã khớp.
      </p>
      <Card>
        <div className="space-y-3 border-b border-line px-5 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Segments label="Chọn nhóm đơn" value={list} onChange={(v) => { setPicked(new Set()); f.set({ loc: v === "alert" ? null : v }); }} items={LISTS.map((l) => ({ value: l.value, label: l.label, count: d?.counts[l.value] }))} />
            <SearchBox label="Tìm đơn" placeholder="Mã đơn, tên món, tên hoặc mã khách" value={text} onSearch={onSearch} />
          </div>
          <p className="text-[14px] text-muted">{current.about}</p>
          {ackable.length > 1 ? <Tick checked={allOn} onChange={(on) => setPicked(on ? new Set(ackable) : new Set())}>Chọn cả {ackable.length} đơn có cảnh báo</Tick> : null}
        </div>
        {q.isPending ? (
          <Loading rows={6} />
        ) : q.isError ? (
          <Failed error={q.error} retry={() => q.refetch()} />
        ) : d!.rows.length === 0 ? (
          <Empty title={text ? "Không có đơn nào khớp" : list === "alert" ? "Không có đơn nào cần anh xem" : "Chưa có đơn nào trong nhóm này"} />
        ) : (
          <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
            {d!.rows.map((r) => (
              <li key={r.id} className={cn("flex items-stretch border-t border-line first:border-t-0", picked.has(r.id) && "bg-leaf-soft/40")}>
                <div className="flex w-14 shrink-0 items-start justify-center pt-3.5">
                  {r.can_ack ? <Tick checked={picked.has(r.id)} onChange={(on) => toggle(r.id, on)} label={`Chọn đơn ${r.item}`} className="!min-h-0" /> : null}
                </div>
                <button type="button" onClick={() => setOpenId(r.id)} className="grid min-w-0 flex-1 gap-x-5 gap-y-1.5 py-3.5 pr-4 text-left hover:bg-paper lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1.1fr)_20px] lg:items-center">
                  <div className="min-w-0">
                    <p className="truncate text-[15.5px] font-extrabold">{r.item}</p>
                    <p className="text-[13.5px] text-muted">{site(r)} · {r.user} · mua {whenIso(r.purchased_at)}</p>
                  </div>
                  <p className="text-[14px] text-navy-2">
                    Sàn báo <b className="tnum">{vnd(r.commission)}</b>
                    {r.first_commission != null && r.first_commission !== r.commission ? <span className="tnum text-muted"> (ban đầu {vnd(r.first_commission)})</span> : null}
                    <br />
                    Khách <b className="tnum">{vnd(r.cashback)}</b> · anh giữ <b className="tnum">{vnd(r.owner)}</b>
                  </p>
                  <div className="min-w-0">
                    <Badge tone={tone(r)}>{r.validation_label}</Badge>
                    {r.reason ? <p className="mt-1 text-[13.5px] text-muted wrap-anywhere">{r.reason}</p> : null}
                    {r.fraud && !r.can_ack ? <p className="mt-1 text-[13.5px] font-semibold text-danger">Chờ {site(r)} xử lý, anh không cần bấm gì.</p> : null}
                  </div>
                  <ChevronRight size={18} className="hidden text-muted lg:block" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {chosen.length ? (
        <>
          <div className="h-20" aria-hidden />
          <div className="fixed inset-x-0 bottom-[var(--tab)] z-30 border-t border-navy-2 bg-navy px-4 py-3 text-white lg:left-[272px]" role="region" aria-label="Đơn đã chọn">
            <div className="mx-auto flex max-w-[1180px] flex-wrap items-center justify-between gap-3">
              <p className="font-bold">Đã chọn {chosen.length} đơn</p>
              <div className="flex gap-2">
                <Button tone="ghost" className="!text-[#d6ebe2] hover:!bg-navy-2" onClick={() => setPicked(new Set())}>Bỏ chọn</Button>
                <Button busy={ack.isPending} onClick={() => ack.mutate(chosen)}>
                  <Check size={17} aria-hidden /> Đánh dấu đã xem {chosen.length} đơn
                </Button>
              </div>
            </div>
          </div>
        </>
      ) : null}

      <OrderDrawer id={openId} onClose={() => setOpenId(null)} busy={ack.isPending} onAck={(ids) => ack.mutate(ids, { onSuccess: () => setOpenId(null) })} />
    </Page>
  );
}
