import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowUpRight, Check, Copy, QrCode, Send, X } from "lucide-react";
import { cn } from "@/shared/lib/cn";
import { PageHeader } from "@/shared/ui/PageHeader";
import { Panel } from "@/shared/ui/Panel";
import { QueryBody } from "@/shared/ui/QueryBody";
import { SearchField } from "@/shared/ui/SearchField";
import { Pagination } from "@/shared/ui/Pagination";
import {
  fetchEngage, fetchSupport, fetchTicket, replyTicket, sendAnnouncement, setDealItem, setEngageSwitch, setSaleSlot, setTicketStatus,
  applyMarkup, createStoreBatch, fetchStoreBatch, fetchStoreMoney, fetchStoreProducts, findStoreCustomer, previewMarkup, setProductActive,
  createBatch, createPolicyBatch, createSettlementBatch, fetchSettlement, fetchSettlementDetail, markEvidenceSeen, reconcileSettlement, fetchBatch, fetchBatches, fetchCommission, fetchCommissions, fetchOpenPayouts, fetchPayouts, fetchTransfer,
  previewPolicy, qrUrl, fetchPolicy, fetchStore, fetchSummary, fetchTxns, fetchWallet,
  fetchWallets, reviewCommissions,
  type Batch, type BatchItem, type CashbotSummary, type CommissionList, type CommissionRow, type OpenPayout, type Policy, type PolicyChange, type Period, type SettlementChange, type SettlementPeriod, type StoreChange, type Engage, type EngageSwitch, type SaleSlot, type StoreCustomer, type StoreProduct, type StoreSummary,
} from "../api/botsFinanceApi";
import { parseVnd } from "@/shared/lib/money";

/** Dashboard tiền hai bot (PLAN-211). Đợt 1 chỉ xem; đợt 2 đưa thao tác admin Telegram lên web, làm theo lô. */

const TABS = [
  ["overview", "Tổng quan"], ["review", "Duyệt hoa hồng"], ["txns", "Giao dịch ra vào"], ["wallets", "Ví khách"],
  ["payouts", "Rút tiền"], ["settlement", "Kỳ thanh toán"], ["policy", "Tỉ lệ hoa hồng"], ["support", "Hỗ trợ"], ["engage", "Nhắc & deal"],
  ["store", "AI Store"],
] as const;
type Tab = (typeof TABS)[number][0];
const PERIODS: [Period, string][] = [["7d", "7 ngày"], ["30d", "30 ngày"], ["month", "Tháng này"], ["all", "Từ đầu"]];

const vnd = (n: number | null | undefined) => (n == null ? "—" : `${n.toLocaleString("vi-VN")}đ`);
const pct = (bps: number) => `${(bps / 100).toLocaleString("vi-VN")}%`;

function when(iso: string | null, withYear = false): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", hour12: false, day: "2-digit", month: "2-digit",
    ...(withYear ? { year: "numeric" } : {}), hour: "2-digit", minute: "2-digit",
  });
}

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on}
      className={cn("min-h-9 rounded-lg px-3 text-sm font-medium",
        on ? "bg-slate-900 text-white" : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50")}>
      {children}
    </button>
  );
}

function Stat({ label, value, note, tone }: { label: string; value: string; note?: ReactNode; tone?: "good" | "bad" }) {
  return (
    <div className="rounded-xl bg-white p-3 ring-1 ring-slate-200">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cn("mt-1 text-lg font-semibold tabular-nums text-slate-900",
        tone === "good" && "text-emerald-700", tone === "bad" && "text-red-600")}>{value}</div>
      {note ? <div className="mt-0.5 text-[11px] text-slate-500">{note}</div> : null}
    </div>
  );
}

function Delta({ now, before }: { now: number; before: number | undefined }) {
  if (before == null) return null;
  const diff = now - before;
  if (!before) return <>kỳ trước {vnd(before)}</>;
  const p = Math.round((diff * 100) / before);
  return <span className={diff >= 0 ? "text-emerald-700" : "text-red-600"}>{diff >= 0 ? "+" : ""}{p}% so với kỳ trước</span>;
}

function Errors({ errors }: { errors: string[] }) {
  if (!errors.length) return null;
  return <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">Không đọc được: {errors.join(" · ")}</p>;
}

// --- Tổng quan ---------------------------------------------------------------------------------------------------

/** Một chuỗi (hoa hồng theo ngày): một màu, không chú thích; rê chuột từng cột ra số. */
function DayBars({ days }: { days: CashbotSummary["days"] }) {
  const rows = days.slice(-60);
  const max = Math.max(1, ...rows.map((d) => d.commission));
  const [hover, setHover] = useState<number | null>(null);
  const shown = hover != null ? rows[hover] : null;
  return (
    <div>
      <div className="flex h-5 items-center text-xs text-slate-600">
        {shown ? <>{shown.day} · hoa hồng <b className="mx-1 tabular-nums">{vnd(shown.commission)}</b> · giữ lại {vnd(shown.margin)} · {shown.orders} đơn</>
          : <span className="text-slate-400">Rê chuột vào cột để xem từng ngày</span>}
      </div>
      <div className="mt-1 flex h-32 items-end gap-[2px] border-b border-slate-200" onMouseLeave={() => setHover(null)}>
        {rows.map((d, i) => (
          <div key={d.day} className="flex h-full min-w-0 flex-1 items-end" onMouseEnter={() => setHover(i)}
            aria-label={`${d.day}: ${vnd(d.commission)}`}>
            <div className={cn("w-full rounded-t", hover === i ? "bg-emerald-700" : "bg-emerald-500")}
              style={{ height: d.commission ? `max(2px, ${(d.commission / max) * 100}%)` : 0 }} />
          </div>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-[10px] text-slate-400">
        <span>{rows[0]?.day}</span><span>{rows[rows.length - 1]?.day}</span>
      </div>
    </div>
  );
}

function CashbotBlock({ s }: { s: CashbotSummary }) {
  const m = s.money;
  const owedNow = s.owed.waiting_shopee + s.owed.waiting_hold + s.owed.in_wallet + s.owed.reserved;
  return (
    <Panel className="space-y-4 p-4">
      <h2 className="text-sm font-semibold text-slate-800">Cashbot · {s.period_label}</h2>
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Stat label="Hoa hồng ghi nhận" value={vnd(m.commission)} note={<Delta now={m.commission} before={s.previous?.commission} />} />
        <Stat label="Đã chia khách" value={vnd(m.cashback)}
          note={m.commission ? `${Math.round((m.cashback * 100) / m.commission)}% hoa hồng` : undefined} />
        <Stat label="Giữ lại (sau dự phòng phí, thuế)" value={vnd(m.margin)} tone={m.margin >= 0 ? "good" : "bad"} />
        <Stat label="Lãi sau chi phí vận hành" value={vnd(m.profit)} tone={m.profit == null ? undefined : m.profit >= 0 ? "good" : "bad"}
          note={m.ops_cost == null ? "chưa nhập chi phí" : `chi phí kỳ ${vnd(m.ops_cost)}`} />
        <Stat label="Đơn" value={String(m.orders)} note={`${m.customers} khách · huỷ ${m.cancelled_orders}`} />
        <Stat label="Doanh số qua bot" value={vnd(m.gmv)} />
        <Stat label="Đã đối soát (sàn trả)" value={vnd(m.settled_commission)} />
        <Stat label="Quỹ được phép chi" value={vnd(s.fund.allocatable)} note={s.fund.verified ? `${s.fund.batches} kỳ đã khớp` : "chưa có kỳ khớp"} />
      </div>
      <DayBars days={s.days} />
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Tiền của khách (mọi thời điểm)</h3>
        <div className="mt-2 grid grid-cols-2 gap-2 lg:grid-cols-6">
          <Stat label="Chờ sàn trả" value={vnd(s.owed.waiting_shopee)} />
          <Stat label="Chờ đủ ngày giữ" value={vnd(s.owed.waiting_hold)} />
          <Stat label="Trong ví, rút được" value={vnd(s.owed.in_wallet)} />
          <Stat label="Đang chờ chuyển" value={vnd(s.owed.reserved)} note={`${s.owed.open_requests} yêu cầu`} />
          <Stat label="Đã chuyển" value={vnd(s.owed.paid)} />
          <Stat label="Khách âm (sàn trừ lại)" value={vnd(s.owed.owed_back)} tone={s.owed.owed_back ? "bad" : undefined} />
        </div>
        <p className="mt-2 text-xs text-slate-500">Tổng còn nợ khách (chưa chuyển): <b className="tabular-nums text-slate-800">{vnd(owedNow)}</b></p>
      </div>
    </Panel>
  );
}

function StoreBlock({ s }: { s: StoreSummary }) {
  const t = s.total;
  return (
    <Panel className="space-y-4 p-4">
      <h2 className="text-sm font-semibold text-slate-800">AI Store · {s.from} → {s.to}</h2>
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Stat label="Doanh thu (đơn đã giao)" value={vnd(t.revenue)} note={<Delta now={t.revenue} before={s.previous?.revenue} />} />
        <Stat label="Vốn FatCat của đơn" value={vnd(t.cost)} />
        <Stat label="Chi phí khác" value={vnd(t.expense)} />
        <Stat label="Lãi" value={vnd(t.profit)} tone={t.profit >= 0 ? "good" : "bad"} note={<Delta now={t.profit} before={s.previous?.profit} />} />
        <Stat label="Khách nạp" value={vnd(t.cash_in)} />
        <Stat label="Đơn" value={String(t.orders)} />
        <Stat label="Tiền giữ hộ khách (số dư ví)" value={vnd(s.balances)} />
        <Stat label="Vốn FatCat đã nạp / đã dùng" value={`${vnd(s.capital)} / ${vnd(s.capital_used)}`}
          note={s.waiting_orders ? `${s.waiting_orders} đơn chờ vốn (${vnd(s.waiting_cost)})` : undefined} />
      </div>
      {s.top.length ? (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Món lãi nhất kỳ</th><th className="text-right">Bán</th><th className="text-right">Doanh thu</th><th className="text-right">Lãi</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {s.top.map((p) => <tr key={p.name}><td className="py-1.5">{p.name}</td><td className="text-right tabular-nums">{p.sold}</td><td className="text-right tabular-nums">{vnd(p.revenue)}</td><td className="text-right tabular-nums">{vnd(p.profit)}</td></tr>)}
          </tbody>
        </table>
      ) : null}
    </Panel>
  );
}

function Overview() {
  const [period, setPeriod] = useState<Period>("30d");
  const query = useQuery({ queryKey: ["bots", "summary", period], queryFn: () => fetchSummary(period), placeholderData: keepPreviousData });
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">{PERIODS.map(([k, l]) => <Chip key={k} on={period === k} onClick={() => setPeriod(k)}>{l}</Chip>)}</div>
      <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tính số…" errorText="Không đọc được số liệu.">
        {query.data ? (
          <>
            <Errors errors={query.data.errors} />
            {query.data.cashbot ? <CashbotBlock s={query.data.cashbot} /> : null}
            {query.data.store ? <StoreBlock s={query.data.store} /> : null}
          </>
        ) : null}
      </QueryBody>
    </div>
  );
}

// --- Duyệt hoa hồng -----------------------------------------------------------------------------------------------

const REVIEW_LISTS: CommissionList[] = ["alert", "pending", "seen", "changed", "approved", "rejected"];

function StatusBadge({ r }: { r: CommissionRow }) {
  const tone = r.settled ? "bg-emerald-50 text-emerald-800" : r.fraud ? "bg-rose-50 text-rose-700"
    : r.can_ack ? "bg-amber-50 text-amber-800" : r.validation === "REJECTED" ? "bg-slate-100 text-slate-600" : "bg-sky-50 text-sky-800";
  return <span className={cn("whitespace-nowrap rounded-full px-2 py-0.5 text-xs", tone)}>{r.validation_label}</span>;
}

function CommissionDrawer({ id, onClose, onAck, busy }: { id: string; onClose: () => void; onAck: (ids: string[]) => void; busy: boolean }) {
  const query = useQuery({ queryKey: ["bots", "commission", id], queryFn: () => fetchCommission(id) });
  const d = query.data;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30" onClick={onClose}>
      <div className="h-full w-full max-w-xl overflow-y-auto bg-slate-50 p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <h2 className="text-lg font-semibold text-slate-900">{d?.item ?? "Chi tiết đơn"}</h2>
          <button type="button" onClick={onClose} aria-label="Đóng" className="grid size-9 shrink-0 place-items-center rounded-lg hover:bg-slate-200"><X className="size-5" /></button>
        </div>
        <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được đơn này.">
          {d ? (
            <div className="mt-3 space-y-4">
              <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
                <StatusBadge r={d} />{d.reason ? <span>{d.reason}</span> : null}
              </div>
              <div className="grid grid-cols-3 gap-2">
                <Stat label={d.platform === "tiktok" ? "TikTok báo" : "Shopee báo"} value={vnd(d.commission)} note={d.first_commission != null && d.first_commission !== d.commission ? `ban đầu ${vnd(d.first_commission)}` : undefined} />
                <Stat label="Khách nhận" value={vnd(d.cashback)} />
                <Stat label="Phần anh" value={vnd(d.owner)} />
              </div>
              <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1 rounded-lg bg-white p-3 text-sm ring-1 ring-slate-200">
                <dt className="text-slate-500">Mã đơn</dt><dd className="font-mono">{d.order ?? "—"}</dd>
                <dt className="text-slate-500">Khách</dt><dd>{d.user}</dd>
                <dt className="text-slate-500">Mua lúc</dt><dd>{when(d.purchased_at, true)}</dd>
                <dt className="text-slate-500">Giá trị đơn</dt><dd>{vnd(d.gmv)}</dd>
                <dt className="text-slate-500">Dự phòng</dt><dd>phí {vnd(d.fee)} · thuế {vnd(d.tax)}</dd>
                <dt className="text-slate-500">{d.platform === "tiktok" ? "Tiền TikTok" : "Tiền Shopee"}</dt><dd>{d.settled ? "đã trả, kỳ đã khớp" : "chưa trả (chưa nằm trong kỳ đã khớp)"}</dd>
                <dt className="text-slate-500">Đồng bộ</dt><dd>{when(d.synced_at, true)}</dd>
                {d.reviewed_at ? <><dt className="text-slate-500">Đã kiểm tra</dt><dd>{when(d.reviewed_at, true)}</dd></> : null}
              </dl>
              {d.can_ack ? (
                <button type="button" disabled={busy} onClick={() => onAck([d.id])}
                  className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50">
                  <Check className="size-4" />Đã kiểm tra cảnh báo
                </button>
              ) : null}
              <Panel>
                <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Lịch sử thay đổi</h3>
                <ul className="divide-y divide-slate-100 text-sm">
                  {d.changes.map((c, i) => (
                    <li key={i} className="px-4 py-2"><span className="text-xs text-slate-400">{when(c.at, true)}</span> · {c.field}: {c.old ?? "—"} → <b>{c.new ?? "—"}</b>{c.significant ? <span className="ml-1 text-xs text-amber-700">(đáng chú ý)</span> : null}</li>
                  ))}
                  {!d.changes.length ? <li className="px-4 py-3 text-slate-500">Chưa có thay đổi nào sau lần ghi nhận đầu.</li> : null}
                </ul>
              </Panel>
            </div>
          ) : null}
        </QueryBody>
      </div>
    </div>
  );
}

function Review() {
  const client = useQueryClient();
  const [list, setList] = useState<CommissionList>("alert");
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const query = useQuery({ queryKey: ["bots", "commissions", list, q], queryFn: () => fetchCommissions({ list, q }),
    placeholderData: keepPreviousData });
  const d = query.data;
  const ackable = useMemo(() => (d?.rows ?? []).filter((r) => r.can_ack).map((r) => r.id), [d]);
  const chosen = ackable.filter((id) => picked.has(id));
  const ack = useMutation({
    mutationFn: reviewCommissions,
    onSuccess: (res) => {
      setNotice(`Đã ghi «đã kiểm tra» ${res.done.length} đơn` + (res.skipped.length ? `, bỏ qua ${res.skipped.length} đơn không còn cảnh báo.` : "."));
      setPicked(new Set());
      void client.invalidateQueries({ queryKey: ["bots", "commissions"] });
      void client.invalidateQueries({ queryKey: ["bots", "commission"] });
    },
    onError: (e: Error) => setNotice(`Chưa ghi được: ${e.message}`),
  });
  const toggle = (id: string) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const allOn = ackable.length > 0 && chosen.length === ackable.length;
  const switchList = (k: CommissionList) => { setList(k); setPicked(new Set()); setNotice(""); };
  return (
    <div className="space-y-3">
      <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">
        Giống màn Duyệt hoa hồng trên Telegram, nhưng tick được nhiều đơn rồi bấm một lần. «Đã kiểm tra» chỉ ghi là anh đã xem cảnh báo:
        không đổi hoa hồng, không đổi ví khách. Tiền vào ví vẫn chờ kỳ thanh toán khớp như cũ.
      </p>
      <div className="flex flex-wrap gap-2">
        {REVIEW_LISTS.map((k) => (
          <Chip key={k} on={list === k} onClick={() => switchList(k)}>{d?.labels[k] ?? k} {d ? `(${d.counts[k]})` : ""}</Chip>
        ))}
      </div>
      <div className="flex min-w-64 gap-2"><SearchField placeholder="Tìm mã đơn, tên món, @username, ID khách" value={draft} onChange={setDraft} onSubmit={() => setQ(draft)} /></div>
      {notice ? <p role="status" className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{notice}</p> : null}
      <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải đơn…" errorText="Không đọc được đơn hoa hồng.">
        {d ? (
          <Panel>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500">
                  <tr>
                    <th className="w-10 px-3 py-2">
                      <input type="checkbox" aria-label="Chọn mọi đơn cần kiểm tra" disabled={!ackable.length} checked={allOn}
                        onChange={() => setPicked(allOn ? new Set() : new Set(ackable))} />
                    </th>
                    <th className="px-2">Đơn</th><th className="px-3 text-right">Sàn báo</th><th className="px-3 text-right">Khách nhận</th>
                    <th className="px-3 text-right">Phần anh</th><th className="px-3">Trạng thái</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {d.rows.map((r) => (
                    <tr key={r.id} className={cn("cursor-pointer hover:bg-slate-50", picked.has(r.id) && "bg-emerald-50/60")} onClick={() => setOpen(r.id)}>
                      <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                        {r.can_ack ? <input type="checkbox" aria-label={`Chọn ${r.item}`} checked={picked.has(r.id)} onChange={() => toggle(r.id)} /> : null}
                      </td>
                      <td className="px-2 py-2">
                        <div className="max-w-xs truncate font-medium text-slate-800">{r.platform === "tiktok" ? "TikTok · " : ""}{r.item}</div>
                        <div className="text-xs text-slate-500">{r.user} · {when(r.purchased_at, true)} · <span className="font-mono">{r.order ?? "—"}</span></div>
                      </td>
                      <td className="px-3 text-right tabular-nums">
                        <div>{vnd(r.commission)}</div>
                        {r.first_commission != null && r.first_commission !== r.commission ? <div className="text-xs text-slate-400 line-through">{vnd(r.first_commission)}</div> : null}
                      </td>
                      <td className="px-3 text-right tabular-nums">{vnd(r.cashback)}</td>
                      <td className="px-3 text-right font-semibold tabular-nums">{vnd(r.owner)}</td>
                      <td className="px-3 py-2"><StatusBadge r={r} />{r.reason ? <div className="mt-0.5 text-xs text-slate-500">{r.reason}</div> : null}
                        {r.fraud && !r.can_ack ? <div className="mt-0.5 text-xs text-rose-700">Chờ {r.platform === "tiktok" ? "TikTok" : "Shopee"} xử lý, không cần bấm</div> : null}</td>
                    </tr>
                  ))}
                  {!d.rows.length ? <tr><td colSpan={6} className="px-4 py-6 text-slate-500">Chưa có đơn nào trong mục này.</td></tr> : null}
                </tbody>
              </table>
            </div>
          </Panel>
        ) : null}
      </QueryBody>
      {chosen.length ? (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center gap-3 rounded-xl bg-slate-900 px-4 py-3 text-sm text-white shadow-lg">
          <span>Đã chọn <b>{chosen.length}</b> đơn</span>
          <button type="button" onClick={() => setPicked(new Set())} className="text-slate-300 hover:text-white">Bỏ chọn</button>
          <button type="button" disabled={ack.isPending} onClick={() => ack.mutate(chosen)}
            className="ml-auto inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 font-medium hover:bg-emerald-500 disabled:opacity-50">
            <Check className="size-4" />{ack.isPending ? "Đang ghi…" : `Đánh dấu đã kiểm tra ${chosen.length} đơn`}
          </button>
        </div>
      ) : null}
      {open != null ? <CommissionDrawer id={open} onClose={() => setOpen(null)} busy={ack.isPending}
        onAck={(ids) => ack.mutate(ids, { onSuccess: () => setOpen(null) })} /> : null}
    </div>
  );
}

// --- Giao dịch ra vào --------------------------------------------------------------------------------------------

function Transactions() {
  const [days, setDays] = useState(30);
  const [bot, setBot] = useState("");
  const [direction, setDirection] = useState("");
  const [page, setPage] = useState(1);
  const query = useQuery({ queryKey: ["bots", "txns", days, bot, direction, page],
    queryFn: () => fetchTxns({ days, bot, direction, page }), placeholderData: keepPreviousData });
  const reset = (fn: () => void) => { fn(); setPage(1); };
  const d = query.data;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {[[7, "7 ngày"], [30, "30 ngày"], [90, "90 ngày"], [3650, "Từ đầu"]].map(([k, l]) =>
          <Chip key={k} on={days === k} onClick={() => reset(() => setDays(k as number))}>{l}</Chip>)}
        <span className="mx-1 w-px bg-slate-200" />
        {[["", "Cả hai bot"], ["cashbot", "Cashbot"], ["store", "AI Store"]].map(([k, l]) =>
          <Chip key={k} on={bot === k} onClick={() => reset(() => setBot(k))}>{l}</Chip>)}
        <span className="mx-1 w-px bg-slate-200" />
        {[["", "Vào và ra"], ["in", "Tiền vào"], ["out", "Tiền ra"]].map(([k, l]) =>
          <Chip key={k} on={direction === k} onClick={() => reset(() => setDirection(k))}>{l}</Chip>)}
      </div>
      <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải giao dịch…" errorText="Không đọc được giao dịch.">
        {d ? (
          <>
            <Errors errors={d.errors} />
            <div className="grid grid-cols-3 gap-2">
              <Stat label="Tiền vào" value={vnd(d.totals.in)} tone="good" />
              <Stat label="Tiền ra" value={vnd(d.totals.out)} />
              <Stat label="Chênh lệch" value={vnd(d.totals.in - d.totals.out)} tone={d.totals.in >= d.totals.out ? "good" : "bad"} note={`${d.total} giao dịch`} />
            </div>
            <Panel>
              <ul className="divide-y divide-slate-100">
                {d.rows.map((r, i) => (
                  <li key={`${r.ref}-${i}`} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                    <span className={cn("grid size-8 shrink-0 place-items-center rounded-full", r.dir === "in" ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600")}>
                      {r.dir === "in" ? <ArrowDownLeft className="size-4" /> : <ArrowUpRight className="size-4" />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium text-slate-800">{r.label}{r.party ? <span className="font-normal text-slate-500"> · {r.party}</span> : null}</div>
                      <div className="truncate text-xs text-slate-500">{when(r.at, true)} · {r.bot === "cashbot" ? "Cashbot" : "AI Store"} · {r.ref}</div>
                    </div>
                    <span className={cn("shrink-0 tabular-nums font-semibold", r.dir === "in" ? "text-emerald-700" : "text-slate-800")}>
                      {r.dir === "in" ? "+" : "−"}{vnd(r.amount)}
                    </span>
                  </li>
                ))}
                {!d.rows.length ? <li className="px-4 py-6 text-sm text-slate-500">Không có giao dịch trong kỳ này.</li> : null}
              </ul>
            </Panel>
            <Pagination page={d.page} totalPages={d.pages} onPageChange={setPage} disabled={query.isFetching} />
            <p className="text-xs text-slate-500">Tiền vào: Shopee / TikTok trả kỳ đối soát, khách nạp AI Store. Tiền ra: chuyển tiền khách rút (lúc tiền rời tài khoản), nạp vốn ví FatCat, chi phí ngoài bot.</p>
          </>
        ) : null}
      </QueryBody>
    </div>
  );
}

// --- Ví khách -----------------------------------------------------------------------------------------------------

function WalletDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const query = useQuery({ queryKey: ["bots", "wallet", id], queryFn: () => fetchWallet(id) });
  const d = query.data;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30" onClick={onClose}>
      <div className="h-full w-full max-w-2xl overflow-y-auto bg-slate-50 p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-900">{d?.customer.label ?? `Khách #${id}`}</h2>
          <button type="button" onClick={onClose} aria-label="Đóng" className="grid size-9 place-items-center rounded-lg hover:bg-slate-200"><X className="size-5" /></button>
        </div>
        <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được khách này.">
          {d ? (
            <div className="mt-3 space-y-4">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <Stat label="Trong ví" value={vnd(d.customer.wallet)} />
                <Stat label="Đã chia" value={vnd(d.customer.cashback)} />
                <Stat label="Đã rút" value={vnd(d.customer.paid)} />
                <Stat label="Giữ lại từ khách" value={vnd(d.customer.margin)} />
              </div>
              <p className="text-sm text-slate-600">Ngân hàng: {d.bank ?? "chưa có"}{d.bank ? ` · ${d.bank_state}` : ""} · {d.customer.channel} · {d.customer.orders} đơn, {d.customer.links} link</p>
              <Panel>
                <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Đơn và tiền hoàn</h3>
                <ul className="divide-y divide-slate-100 text-sm">
                  {d.entries.map((e) => (
                    <li key={e.order} className="flex items-center gap-3 px-4 py-2">
                      <div className="min-w-0 flex-1"><div className="truncate">{e.item ?? e.order}</div>
                        <div className="text-xs text-slate-500">{when(e.purchase_time, true)} · {e.label}</div></div>
                      <div className="text-right text-xs tabular-nums"><div className="text-sm font-semibold text-slate-800">{vnd(e.cashback)}</div><div className="text-slate-500">hoa hồng {vnd(e.commission)}</div></div>
                    </li>
                  ))}
                  {!d.entries.length ? <li className="px-4 py-3 text-slate-500">Chưa có đơn.</li> : null}
                </ul>
              </Panel>
              {d.payouts.length ? (
                <Panel>
                  <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Yêu cầu rút</h3>
                  <ul className="divide-y divide-slate-100 text-sm">
                    {d.payouts.map((p) => <li key={p.id} className="flex justify-between px-4 py-2"><span>#{p.id} · {p.status_label} · {when(p.created_at, true)}</span><b className="tabular-nums">{vnd(p.amount)}</b></li>)}
                  </ul>
                </Panel>
              ) : null}
              <Panel>
                <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Dòng thời gian</h3>
                <ul className="divide-y divide-slate-100 text-xs">
                  {d.timeline.map((t, i) => <li key={i} className="px-4 py-1.5"><span className="text-slate-400">{when(t.at)}</span> · {t.text}</li>)}
                </ul>
              </Panel>
            </div>
          ) : null}
        </QueryBody>
      </div>
    </div>
  );
}

function Wallets() {
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("wallet");
  const [all, setAll] = useState(false);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const query = useQuery({ queryKey: ["bots", "wallets", q, sort, all, page],
    queryFn: () => fetchWallets({ q, sort, only_money: !all, page }), placeholderData: keepPreviousData });
  const d = query.data;
  const cols: [string, string][] = [["wallet", "Trong ví"], ["cashback", "Đã chia"], ["paid", "Đã rút"], ["commission", "Hoa hồng"], ["margin", "Giữ lại"], ["orders", "Đơn"], ["recent", "Gần đây"]];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex min-w-64 flex-1 gap-2"><SearchField placeholder="Tìm tên, @username, ID khách" value={draft} onChange={setDraft} onSubmit={() => { setQ(draft); setPage(1); }} /></div>
        <label className="flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" checked={all} onChange={(e) => { setAll(e.target.checked); setPage(1); }} />Cả khách chưa có tiền</label>
      </div>
      <div className="flex flex-wrap gap-2">{cols.map(([k, l]) => <Chip key={k} on={sort === k} onClick={() => { setSort(k); setPage(1); }}>{l}</Chip>)}</div>
      <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải ví…" errorText="Không đọc được ví khách.">
        {d ? (
          <>
            <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
              <Stat label={`Trong ví (${d.total} khách)`} value={vnd(d.totals.wallet)} />
              <Stat label="Đã chia" value={vnd(d.totals.cashback)} />
              <Stat label="Đã rút" value={vnd(d.totals.paid)} />
              <Stat label="Giữ lại" value={vnd(d.totals.margin)} />
            </div>
            <Panel>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-sm">
                  <thead className="bg-slate-50 text-left text-xs text-slate-500">
                    <tr><th className="px-4 py-2">Khách</th><th className="px-3 text-right">Trong ví</th><th className="px-3 text-right">Đã chia</th><th className="px-3 text-right">Đã rút</th><th className="px-3 text-right">Hoa hồng</th><th className="px-3 text-right">Giữ lại</th><th className="px-3 text-right">Đơn</th><th className="px-3">Gần đây</th></tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {d.rows.map((w) => (
                      <tr key={w.user_id} className="cursor-pointer hover:bg-slate-50" onClick={() => setOpen(w.user_id)}>
                        <td className="px-4 py-2"><div className="font-medium text-slate-800">{w.label}</div><div className="text-xs text-slate-500">{w.channel}{w.blocked ? " · chặn bot" : ""}{w.open_tickets ? ` · ${w.open_tickets} ticket` : ""}</div></td>
                        <td className="px-3 text-right font-semibold tabular-nums">{vnd(w.wallet)}</td>
                        <td className="px-3 text-right tabular-nums">{vnd(w.cashback)}</td>
                        <td className="px-3 text-right tabular-nums">{vnd(w.paid)}</td>
                        <td className="px-3 text-right tabular-nums">{vnd(w.commission)}</td>
                        <td className="px-3 text-right tabular-nums">{vnd(w.margin)}</td>
                        <td className="px-3 text-right tabular-nums">{w.orders}</td>
                        <td className="px-3 text-xs text-slate-500">{when(w.last_active)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
            <Pagination page={d.page} totalPages={d.pages} onPageChange={setPage} disabled={query.isFetching} />
          </>
        ) : null}
      </QueryBody>
      {open != null ? <WalletDrawer id={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

// --- Rút tiền -----------------------------------------------------------------------------------------------------

function CopyText({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" onClick={() => { void navigator.clipboard?.writeText(value); setDone(true); setTimeout(() => setDone(false), 1200); }}
      className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-800" aria-label={`Chép ${label}`}>
      <Copy className="size-3.5" />{done ? "Đã chép" : "Chép"}
    </button>
  );
}

function TransferBox({ p }: { p: OpenPayout }) {
  const query = useQuery({ queryKey: ["bots", "transfer", p.id, p.version], queryFn: () => fetchTransfer(p.id) });
  const t = query.data;
  return (
    <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không lấy được thông tin chuyển khoản.">
      {t ? (
        <div className="flex flex-wrap gap-4 rounded-lg bg-slate-50 p-3">
          {t.qr ? <img src={qrUrl(p.id, p.version)} alt={`Mã VietQR yêu cầu #${p.id}`} className="size-44 rounded-lg bg-white p-1 ring-1 ring-slate-200" /> : null}
          <dl className="grid min-w-56 flex-1 grid-cols-[6.5rem_1fr] items-center gap-x-2 gap-y-1 text-sm">
            <dt className="text-slate-500">Ngân hàng</dt><dd>{t.bank_name}</dd>
            <dt className="text-slate-500">Số tài khoản</dt><dd className="font-mono">{t.account_no} <CopyText value={t.account_no} label="số tài khoản" /></dd>
            <dt className="text-slate-500">Tên</dt><dd>{t.account_name}</dd>
            <dt className="text-slate-500">Số tiền</dt><dd className="font-semibold">{vnd(t.amount)} <CopyText value={String(t.amount)} label="số tiền" /></dd>
            <dt className="text-slate-500">Nội dung</dt><dd className="font-mono">{t.note ?? "—"} {t.note ? <CopyText value={t.note} label="nội dung" /> : null}</dd>
          </dl>
          <p className="w-full text-xs text-slate-500">Quét mã bằng app ngân hàng (đã điền sẵn số tiền và nội dung). Kiểm tra tên người nhận app hiện ra có khớp không, chuyển xong thì nhập mã giao dịch bên dưới.</p>
        </div>
      ) : null}
    </QueryBody>
  );
}

function BatchCard({ b }: { b: Batch }) {
  const live = b.status === "queued" || b.status === "pending" || b.status === "running";
  const listed = b.kind === "policy" || b.kind === "settlement" || b.kind === "store";
  const tone = live ? "bg-amber-50 ring-amber-200" : b.status === "done" ? "bg-emerald-50 ring-emerald-200" : "bg-slate-50 ring-slate-200";
  return (
    <div className={cn("rounded-xl p-3 text-sm ring-1", tone)} role="status">
      <div className="flex flex-wrap items-center gap-2">
        <b>Lô #{b.id}</b><span>· {b.kind_label} · {listed ? `${b.items.length} việc` : `${b.items.length} yêu cầu · ${vnd(b.total)}`}</span>
        <span className="ml-auto rounded-full bg-white px-2 py-0.5 text-xs ring-1 ring-slate-200">{b.status_label}</span>
      </div>
      {listed && !b.results.length ? <ul className="mt-1 list-disc pl-5 text-slate-700">{b.items.map((i) => <li key={i.id}>{i.label}</li>)}</ul> : null}
      {b.status === "queued" ? <p className="mt-1 text-slate-700">Bot AI Store sẽ gửi tin duyệt trong khoảng 10 giây.</p> : null}
      {b.status === "pending" ? <p className="mt-1 text-slate-700">Đã gửi tin lên Telegram. Anh mở chat riêng với {b.kind === "store" ? "bot AI Store" : "Cashbot"} và bấm <b>✅ Duyệt cả lô</b> (hết hạn {when(b.expires_at)}).</p> : null}
      {b.results.length ? (
        <ul className="mt-2 space-y-0.5">
          {b.results.map((r) => <li key={r.id} className={r.ok ? "text-emerald-800" : "text-rose-700"}>{r.ok ? "Xong" : "Chưa được"} · {r.label ?? `#${r.id} · ${vnd(r.amount)}`} · {r.note}</li>)}
        </ul>
      ) : null}
    </div>
  );
}

function Payouts() {
  const client = useQueryClient();
  const open = useQuery({ queryKey: ["bots", "payouts-open"], queryFn: fetchOpenPayouts });
  const history = useQuery({ queryKey: ["bots", "payouts"], queryFn: fetchPayouts });
  const batches = useQuery({ queryKey: ["bots", "batches"], queryFn: fetchBatches });
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [refs, setRefs] = useState<Record<number, string>>({});
  const [verify, setVerify] = useState<Record<number, boolean>>({});
  const [shown, setShown] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [active, setActive] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [onlyOpen, setOnlyOpen] = useState(false);
  const watch = useQuery({ queryKey: ["bots", "batch", active], queryFn: () => fetchBatch(active as number), enabled: active != null,
    refetchInterval: (q) => (q.state.data && !["pending", "running"].includes(q.state.data.status) ? false : 3000) });
  useEffect(() => {
    if (watch.data && !["pending", "running"].includes(watch.data.status)) {
      void client.invalidateQueries({ queryKey: ["bots", "payouts-open"] });
      void client.invalidateQueries({ queryKey: ["bots", "payouts"] });
      void client.invalidateQueries({ queryKey: ["bots", "batches"] });
    }
  }, [watch.data, client]);
  const rows = open.data?.rows ?? [];
  // Yêu cầu đã nằm trong lô đang chờ Telegram: khoá chọn để không gửi trùng (bot cũng bỏ qua món đã đổi version).
  const waiting = new Map<number, number>();
  for (const b of batches.data?.rows ?? []) if (b.status === "pending") for (const i of b.items) waiting.set(i.id, b.id);
  if (watch.data?.status === "pending") for (const i of watch.data.items) waiting.set(i.id, watch.data.id);
  const chosen = rows.filter((p) => picked.has(p.id));
  const total = chosen.reduce((n, p) => n + p.amount, 0);
  const payProblems = chosen.flatMap((p) => [
    !p.can_pay ? `#${p.id} chưa đủ điều kiện` : "",
    (refs[p.id] ?? "").trim().length < 4 ? `#${p.id} thiếu mã giao dịch` : "",
    !p.verified && !verify[p.id] ? `#${p.id} chưa xác nhận tên người nhận` : "",
  ]).filter(Boolean);
  const send = useMutation({
    mutationFn: ({ kind, items }: { kind: "pay" | "reject"; items: BatchItem[] }) => createBatch(kind, items),
    onSuccess: (res) => { setActive(res.id); setPicked(new Set()); setRejecting(false); setReason(""); setError("");
      void client.invalidateQueries({ queryKey: ["bots", "batches"] }); },
    onError: (e: Error) => setError(e.message),
  });
  const toggle = (id: number) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const historyRows = history.data ? history.data.rows.filter((r) => !onlyOpen || r.open) : [];
  return (
    <div className="space-y-4">
      <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">
        Chuyển khoản bằng mã VietQR, nhập mã giao dịch, chọn nhiều yêu cầu rồi gửi một lần. Bot gửi <b>một</b> tin Telegram cho cả lô;
        anh bấm Duyệt thì bot mới ghi đã trả và nhắn khách, cùng các khoá an toàn như khi bấm trên Telegram.
      </p>
      {active != null && watch.data ? <BatchCard b={watch.data} /> : null}
      <QueryBody isLoading={open.isLoading} isError={open.isError} loadingText="Đang tải yêu cầu rút…" errorText="Không đọc được yêu cầu rút.">
        {open.data ? (
          <div className="space-y-3">
            {open.data.locked.length ? (
              <div className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800">
                <b>Khoá tài chính chưa mở</b>, chưa hiện số tài khoản và mã QR:
                <ul className="mt-1 list-disc pl-5">{open.data.locked.map((r) => <li key={r}>{r}</li>)}</ul>
              </div>
            ) : null}
            <h3 className="text-sm font-semibold text-slate-800">Đang chờ chuyển ({rows.length} yêu cầu · {vnd(open.data.total)})</h3>
            {!rows.length ? <Panel><p className="px-4 py-6 text-sm text-slate-500">Không có yêu cầu rút nào đang chờ.</p></Panel> : null}
            {rows.map((p) => {
              const inBatch = waiting.get(p.id);
              const selectable = (p.can_pay || p.can_reject) && inBatch == null;
              return (
                <Panel key={p.id}>
                  <div className={cn("space-y-3 p-4", picked.has(p.id) && "bg-emerald-50/50")}>
                    <div className="flex flex-wrap items-start gap-3">
                      <input type="checkbox" className="mt-1" aria-label={`Chọn yêu cầu #${p.id}`} disabled={!selectable}
                        checked={picked.has(p.id)} onChange={() => toggle(p.id)} />
                      <div className="min-w-0 flex-1">
                        <div className="font-medium text-slate-900">#{p.id} · {p.name} · <span className="tabular-nums">{vnd(p.amount)}</span></div>
                        <div className="text-xs text-slate-500">{p.bank} · {p.account_name} · gửi {when(p.created_at, true)} · {p.status_label}</div>
                        {inBatch != null ? <div className="mt-1 text-xs font-medium text-amber-700">Đang chờ duyệt ở lô #{inBatch} trên Telegram</div> : null}
                      </div>
                      {p.can_pay && !open.data.locked.length ? (
                        <button type="button" onClick={() => setShown(shown === p.id ? null : p.id)}
                          className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm ring-1 ring-slate-300 hover:bg-slate-50">
                          <QrCode className="size-4" />{shown === p.id ? "Ẩn mã QR" : "Chuyển khoản"}
                        </button>
                      ) : null}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {p.conditions.map((c) => (
                        <span key={c.code} className={cn("rounded-full px-2 py-0.5 text-xs", c.ok ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-700")}>
                          {c.ok ? "Đạt" : "Chưa đạt"}: {c.label}
                        </span>
                      ))}
                    </div>
                    {shown === p.id ? <TransferBox p={p} /> : null}
                    {p.can_pay ? (
                      <div className="flex flex-wrap items-center gap-3">
                        <label className="flex min-w-64 flex-1 items-center gap-2 text-sm">
                          <span className="whitespace-nowrap text-slate-600">Mã giao dịch</span>
                          <input value={refs[p.id] ?? ""} onChange={(e) => setRefs({ ...refs, [p.id]: e.target.value })}
                            placeholder="VD: FT26121012345" className="w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-sm" />
                        </label>
                        {!p.verified ? (
                          <label className="flex items-center gap-2 text-sm text-slate-700">
                            <input type="checkbox" checked={!!verify[p.id]} onChange={(e) => setVerify({ ...verify, [p.id]: e.target.checked })} />
                            App ngân hàng hiện đúng tên {p.account_name}
                          </label>
                        ) : <span className="text-xs text-emerald-700">Tài khoản đã xác nhận</span>}
                      </div>
                    ) : null}
                  </div>
                </Panel>
              );
            })}
          </div>
        ) : null}
      </QueryBody>
      {chosen.length ? (
        <div className="sticky bottom-3 z-10 space-y-2 rounded-xl bg-slate-900 px-4 py-3 text-sm text-white shadow-lg">
          <div className="flex flex-wrap items-center gap-3">
            <span>Đã chọn <b>{chosen.length}</b> yêu cầu · <b>{vnd(total)}</b></span>
            <button type="button" onClick={() => setPicked(new Set())} className="text-slate-300 hover:text-white">Bỏ chọn</button>
            <div className="ml-auto flex flex-wrap gap-2">
              <button type="button" disabled={send.isPending} onClick={() => setRejecting(!rejecting)}
                className="rounded-lg px-3 py-2 ring-1 ring-slate-500 hover:bg-slate-800 disabled:opacity-50">Từ chối…</button>
              <button type="button" disabled={send.isPending || payProblems.length > 0}
                onClick={() => send.mutate({ kind: "pay", items: chosen.map((p) => ({ id: p.id, version: p.version, ref: (refs[p.id] ?? "").trim(), verify: !p.verified && !!verify[p.id] })) })}
                className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 font-medium hover:bg-emerald-500 disabled:opacity-50">
                <Send className="size-4" />Gửi duyệt «đã chuyển» qua Telegram
              </button>
            </div>
          </div>
          {payProblems.length ? <p className="text-xs text-amber-300">Chưa gửi được: {payProblems.join(" · ")}</p> : null}
          {rejecting ? (
            <div className="flex flex-wrap items-center gap-2">
              <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Lý do từ chối (khách sẽ thấy), tiền trở lại ví khách"
                className="min-w-64 flex-1 rounded-lg px-3 py-2 text-slate-900" />
              <button type="button" disabled={send.isPending || reason.trim().length < 3 || chosen.some((p) => !p.can_reject)}
                onClick={() => send.mutate({ kind: "reject", items: chosen.map((p) => ({ id: p.id, version: p.version, reason: reason.trim() })) })}
                className="rounded-lg bg-rose-600 px-4 py-2 font-medium hover:bg-rose-500 disabled:opacity-50">Gửi duyệt từ chối qua Telegram</button>
            </div>
          ) : null}
          {error ? <p className="text-xs text-rose-300">{error}</p> : null}
        </div>
      ) : null}
      {batches.data?.rows.filter((b) => b.id !== active).length ? (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-800">Các lô gần đây</h3>
          {batches.data.rows.filter((b) => b.id !== active).slice(0, 5).map((b) => <BatchCard key={b.id} b={b} />)}
        </div>
      ) : null}
      <QueryBody isLoading={history.isLoading} isError={history.isError} loadingText="Đang tải…" errorText="Không đọc được lịch sử rút.">
        {history.data ? (
          <>
            <div className="flex items-center justify-between"><h3 className="text-sm font-semibold text-slate-800">Lịch sử rút tiền</h3>
              <Chip on={onlyOpen} onClick={() => setOnlyOpen(!onlyOpen)}>Chỉ yêu cầu đang mở</Chip></div>
            <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
              {history.data.groups.map((g) => <Stat key={g.status} label={g.label} value={vnd(g.amount)} note={`${g.count} yêu cầu`} />)}
            </div>
            <Panel>
              <ul className="divide-y divide-slate-100 text-sm">
                {historyRows.map((p) => (
                  <li key={p.id} className="flex items-center gap-3 px-4 py-2.5">
                    <div className="min-w-0 flex-1"><div className="font-medium text-slate-800">#{p.id} · {p.name}</div>
                      <div className="text-xs text-slate-500">{p.bank} · gửi {when(p.created_at, true)}{p.decided_at ? ` · xử lý ${when(p.decided_at, true)}` : ""}</div></div>
                    <span className={cn("rounded-full px-2 py-0.5 text-xs", p.open ? "bg-amber-50 text-amber-800" : "bg-slate-100 text-slate-600")}>{p.status_label}</span>
                    <b className="tabular-nums">{vnd(p.amount)}</b>
                  </li>
                ))}
                {!historyRows.length ? <li className="px-4 py-6 text-slate-500">Không có yêu cầu nào.</li> : null}
              </ul>
            </Panel>
          </>
        ) : null}
      </QueryBody>
    </div>
  );
}

// --- Hoa hồng -----------------------------------------------------------------------------------------------------

const toPct = (bps: number) => String(bps / 100).replace(".", ",");
const fromPct = (text: string): number | null => {
  const n = Number(text.trim().replace(",", ".").replace("%", ""));
  return text.trim() === "" || Number.isNaN(n) ? null : Math.round(n * 100);
};
const TIER_CODES = ["BRONZE", "SILVER", "GOLD"] as const;

function PolicyEditor({ d }: { d: Policy }) {
  const client = useQueryClient();
  const initTiers = () => Object.fromEntries(d.ranks.map((r) => [r.code, toPct(r.rate_bps)]));
  const initLimits = () => Object.fromEntries(d.thresholds.map((t) => [t.key, String(t.value)]));
  const [share, setShare] = useState(toPct(d.share_bps));
  const [whenShare, setWhenShare] = useState<"now" | "tomorrow">("now");
  const [tiers, setTiers] = useState<Record<string, string>>(initTiers);
  const [limits, setLimits] = useState<Record<string, string>>(initLimits);
  const [kind, setKind] = useState(d.reserve.account_kind ?? "");
  const [fee, setFee] = useState(toPct(d.reserve.fee_bps));
  const [tax, setTax] = useState(toPct(d.reserve.tax_reserve_bps));
  const [whenReserve, setWhenReserve] = useState<"now" | "tomorrow">("now");
  const [cancels, setCancels] = useState<Set<string>>(new Set());
  const [active, setActive] = useState<number | null>(null);
  const [error, setError] = useState("");
  const shareBps = fromPct(share);
  const feeBps = fromPct(fee);
  const taxBps = fromPct(tax);
  const tierBps = Object.fromEntries(TIER_CODES.map((c) => [c, fromPct(tiers[c] ?? "")]));
  const changes: PolicyChange[] = [];
  if (shareBps != null && shareBps !== d.share_bps) changes.push({ type: "share", bps: shareBps, when: whenShare });
  for (const r of d.ranks) { const v = tierBps[r.code]; if (v != null && v !== r.rate_bps) changes.push({ type: "tier", tier: r.code, bps: v }); }
  for (const t of d.thresholds) { const v = Number((limits[t.key] ?? "").replace(/\./g, "")); if (limits[t.key] && !Number.isNaN(v) && v !== t.value) changes.push({ type: "threshold", key: t.key, value: v }); }
  if (feeBps != null && taxBps != null && kind && (kind !== d.reserve.account_kind || feeBps !== d.reserve.fee_bps || taxBps !== d.reserve.tax_reserve_bps))
    changes.push({ type: "reserve", account_kind: kind, fee_bps: feeBps, tax_bps: taxBps, when: whenReserve });
  for (const c of cancels) { const [k, id] = c.split(":"); changes.push({ type: "cancel", policy_kind: k as "share" | "reserve", policy_id: Number(id) }); }
  const toggleCancel = (key: string) => setCancels((s) => { const n = new Set(s); if (n.has(key)) n.delete(key); else n.add(key); return n; });
  const previewBody = { fee_bps: feeBps, tax_bps: taxBps, share_bps: shareBps, tiers: Object.fromEntries(Object.entries(tierBps).filter(([, v]) => v != null)) as Record<string, number> };
  const preview = useQuery({ queryKey: ["bots", "policy-preview", previewBody], queryFn: () => previewPolicy(previewBody), placeholderData: keepPreviousData });
  const watch = useQuery({ queryKey: ["bots", "batch", active], queryFn: () => fetchBatch(active as number), enabled: active != null,
    refetchInterval: (q) => (q.state.data && !["pending", "running"].includes(q.state.data.status) ? false : 3000) });
  useEffect(() => {
    if (watch.data && !["pending", "running"].includes(watch.data.status)) void client.invalidateQueries({ queryKey: ["bots", "policy"] });
  }, [watch.data, client]);
  const send = useMutation({
    mutationFn: () => createPolicyBatch(changes),
    onSuccess: (res) => { setActive(res.id); setError(""); },
    onError: (e: Error) => setError(e.message),
  });
  const reset = () => {
    setShare(toPct(d.share_bps)); setWhenShare("now"); setTiers(initTiers()); setLimits(initLimits()); setError("");
    setKind(d.reserve.account_kind ?? ""); setFee(toPct(d.reserve.fee_bps)); setTax(toPct(d.reserve.tax_reserve_bps)); setWhenReserve("now"); setCancels(new Set());
  };
  const pending = watch.data?.status === "pending" || watch.data?.status === "running";
  const input = "w-24 rounded-lg border border-slate-300 px-2 py-1.5 text-right tabular-nums";
  return (
    <div className="space-y-4">
      {watch.data ? <BatchCard b={watch.data} /> : null}
      <Panel>
        <div className="space-y-4 p-4">
          <div className="flex flex-wrap items-end gap-4">
            <label className="text-sm"><div className="mb-1 text-slate-600">Tỉ lệ chia chung (trần, số nguyên %)</div>
              <input value={share} onChange={(e) => setShare(e.target.value)} className={input} inputMode="numeric" aria-label="Tỉ lệ chia chung" /> %</label>
            <div className="flex gap-2 text-sm">
              <Chip on={whenShare === "now"} onClick={() => setWhenShare("now")}>Áp ngay khi duyệt</Chip>
              <Chip on={whenShare === "tomorrow"} onClick={() => setWhenShare("tomorrow")}>Từ 0 giờ mai</Chip>
            </div>
            <p className="text-xs text-slate-500">Đang áp dụng {pct(d.share_bps)}.{d.upcoming_shares.length ? ` Đã hẹn: ${d.upcoming_shares.map((u) => `${pct(u.share_bps)} từ ${when(u.effective_at, true)}`).join(", ")}.` : ""}</p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr><th className="px-3 py-2">Hạng</th><th className="px-3">% hạng</th><th className="px-3 text-right">Khách nhận thực tế</th>
                  <th className="px-3 text-right">Đơn mẫu {vnd(preview.data?.sample_vnd ?? 100000)}</th>
                  <th className="px-3 text-right">{preview.data ? `${preview.data.recent_links} link gần nhất` : "Link gần nhất"}</th><th className="px-3 text-right">Số khách</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {d.ranks.map((r) => {
                  const row = preview.data?.rows.find((x) => x.code === r.code);
                  const moved = row && row.after_bps !== row.before_bps;
                  return (
                    <tr key={r.code}>
                      <td className="px-3 py-2 font-medium">{r.label}</td>
                      <td className="px-3"><input value={tiers[r.code] ?? ""} onChange={(e) => setTiers({ ...tiers, [r.code]: e.target.value })} className={input} aria-label={`% hạng ${r.label}`} /> %</td>
                      <td className="px-3 text-right tabular-nums">{row ? <>{moved ? <span className="text-slate-400 line-through">{pct(row.before_bps)}</span> : null} <b>{pct(row.after_bps)}</b>{row.capped ? <div className="text-xs text-amber-700">bị trần chung giới hạn</div> : null}</> : "—"}</td>
                      <td className="px-3 text-right tabular-nums">{row ? <>{row.sample_after !== row.sample_before ? <span className="text-slate-400 line-through">{vnd(row.sample_before)}</span> : null} <b>{vnd(row.sample_after)}</b></> : "—"}</td>
                      <td className="px-3 text-right tabular-nums">{row ? <>{row.recent_after !== row.recent_before ? <span className="text-slate-400 line-through">{vnd(row.recent_before)}</span> : null} <b>{vnd(row.recent_after)}</b></> : "—"}</td>
                      <td className="px-3 text-right tabular-nums">{r.members}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div>
            <h3 className="mb-2 text-sm font-semibold text-slate-800">Điều kiện lên hạng <span className="font-normal text-slate-500">(đơn hoàn thành tháng trước + tháng này; dùng từ lần xét kế tiếp)</span></h3>
            <div className="grid gap-2 sm:grid-cols-2">
              {d.thresholds.map((t) => (
                <label key={t.key} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2 text-sm">
                  <span>{t.label.replace(/^\S+\s/, "")}<span className="block text-xs text-slate-500">mặc định {t.default.toLocaleString("vi-VN")} {t.unit}</span></span>
                  <span><input value={limits[t.key] ?? ""} onChange={(e) => setLimits({ ...limits, [t.key]: e.target.value })} className={cn(input, "w-32")} inputMode="numeric" aria-label={t.label} /> {t.unit}</span>
                </label>
              ))}
            </div>
          </div>
          <div>
            <h3 className="mb-2 text-sm font-semibold text-slate-800">Dự phòng thuế và phí <span className="font-normal text-slate-500">(trừ trước khi chia khi bật báo giá v1.2; mỗi khoản tối đa {pct(d.max_reserve_bps)})</span></h3>
            <div className="flex flex-wrap items-end gap-4 text-sm">
              <div><div className="mb-1 text-slate-600">Tài khoản nhận tiền Shopee</div>
                <div className="flex flex-wrap gap-2">{Object.entries(d.account_kinds).map(([k, l]) => <Chip key={k} on={kind === k} onClick={() => setKind(k)}>{l}</Chip>)}</div></div>
              <label><div className="mb-1 text-slate-600">Phí dự phòng</div><input value={fee} onChange={(e) => setFee(e.target.value)} className={input} aria-label="Phí dự phòng" /> %</label>
              <label><div className="mb-1 text-slate-600">Thuế dự phòng</div><input value={tax} onChange={(e) => setTax(e.target.value)} className={input} aria-label="Thuế dự phòng" /> %</label>
              <div className="flex gap-2">
                <Chip on={whenReserve === "now"} onClick={() => setWhenReserve("now")}>Áp ngay khi duyệt</Chip>
                <Chip on={whenReserve === "tomorrow"} onClick={() => setWhenReserve("tomorrow")}>Từ 0 giờ mai</Chip>
              </div>
            </div>
            <p className="mt-1 text-xs text-slate-500">Đang áp dụng: {d.reserve.account_kind ? d.account_kinds[d.reserve.account_kind] : "chưa khai báo loại tài khoản"} · phí {pct(d.reserve.fee_bps)} · thuế {pct(d.reserve.tax_reserve_bps)}.
              {preview.data && !preview.data.reserve_counts ? " Báo giá đang chạy v1.1: đổi dự phòng không đổi tiền khách nhận, chỉ đổi phần giữ lại." : ""}</p>
          </div>
          {d.upcoming_shares.length || d.upcoming_reserves.length ? (
            <div>
              <h3 className="mb-2 text-sm font-semibold text-slate-800">Lịch đã hẹn <span className="font-normal text-slate-500">(tick để huỷ, chỉ huỷ được trước giờ hiệu lực)</span></h3>
              <ul className="space-y-1 text-sm">
                {d.upcoming_shares.map((u) => (
                  <li key={`s${u.id}`}><label className="flex items-center gap-2"><input type="checkbox" checked={cancels.has(`share:${u.id}`)} onChange={() => toggleCancel(`share:${u.id}`)} />
                    #{u.id} · tỉ lệ chia {pct(u.share_bps)} từ {when(u.effective_at, true)}</label></li>
                ))}
                {d.upcoming_reserves.map((u) => (
                  <li key={`r${u.id}`}><label className="flex items-center gap-2"><input type="checkbox" checked={cancels.has(`reserve:${u.id}`)} onChange={() => toggleCancel(`reserve:${u.id}`)} />
                    #{u.id} · dự phòng phí {pct(u.fee_bps)}, thuế {pct(u.tax_reserve_bps)} từ {when(u.effective_at, true)}</label></li>
                ))}
              </ul>
            </div>
          ) : null}
          <p className="text-xs text-slate-500">% hạng không vượt tỉ lệ chia chung; phải theo thứ tự Đồng ≤ Bạc ≤ Vàng, tối đa 70%. Chỉ áp cho link mới, link đã gửi giữ số cũ.</p>
        </div>
      </Panel>
      {changes.length ? (
        <div className="sticky bottom-3 z-10 space-y-2 rounded-xl bg-slate-900 px-4 py-3 text-sm text-white shadow-lg">
          <div className="flex flex-wrap items-center gap-3">
            <span><b>{changes.length}</b> thay đổi chưa gửi</span>
            <button type="button" onClick={reset} className="text-slate-300 hover:text-white">Về như đang áp dụng</button>
            <button type="button" disabled={send.isPending || pending} onClick={() => send.mutate()}
              className="ml-auto inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 font-medium hover:bg-emerald-500 disabled:opacity-50">
              <Send className="size-4" />Gửi duyệt qua Telegram
            </button>
          </div>
          {error ? <p className="text-xs text-rose-300">{error}</p> : null}
        </div>
      ) : null}
    </div>
  );
}

// --- Kỳ thanh toán Shopee -------------------------------------------------------------------------------------------

function SettlementDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["bots", "settlement", id], queryFn: () => fetchSettlementDetail(id) });
  const [note, setNote] = useState("");
  const refresh = () => { void client.invalidateQueries({ queryKey: ["bots", "settlement"] }); };
  const again = useMutation({ mutationFn: () => reconcileSettlement(id),
    onSuccess: (r) => { setNote(`Đã đối soát lại: ${r.status_label}.`); refresh(); }, onError: (e: Error) => setNote(e.message) });
  const seen = useMutation({ mutationFn: (evidence: number) => markEvidenceSeen(evidence),
    onSuccess: () => { setNote("Đã ghi: anh đã xem chứng từ."); refresh(); }, onError: (e: Error) => setNote(e.message) });
  const d = query.data;
  const table = (rows: [string, number | null][]) => (
    <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 rounded-lg bg-white p-3 text-sm ring-1 ring-slate-200">
      {rows.map(([k, v]) => <Fragment key={k}><dt className="text-slate-500">{k}</dt><dd className="text-right tabular-nums">{vnd(v)}</dd></Fragment>)}
    </dl>
  );
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30" onClick={onClose}>
      <div className="h-full w-full max-w-2xl overflow-y-auto bg-slate-50 p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <h2 className="text-lg font-semibold text-slate-900">{d ? `Kỳ ${d.period} · #${d.batch_id}` : "Chi tiết kỳ"}</h2>
          <button type="button" onClick={onClose} aria-label="Đóng" className="grid size-9 shrink-0 place-items-center rounded-lg hover:bg-slate-200"><X className="size-5" /></button>
        </div>
        <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được kỳ này.">
          {d ? (
            <div className="mt-3 space-y-4">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <PeriodBadge status={d.status} label={d.status_label} />
                {d.payment_ref ? <span className="font-mono text-slate-500">mã {d.payment_ref}</span> : null}
                {!d.reversed ? (
                  <button type="button" disabled={again.isPending} onClick={() => again.mutate()}
                    className="ml-auto rounded-lg bg-white px-3 py-1.5 font-medium ring-1 ring-slate-300 hover:bg-slate-100 disabled:opacity-50">Đối soát lại</button>
                ) : null}
              </div>
              {note ? <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{note}</p> : null}
              <div className="grid grid-cols-2 gap-2">
                <Stat label="Khách (tiền hoàn đơn bot)" value={vnd(d.customer)} />
                <Stat label="Phần anh" value={vnd(d.owner)} note={d.owner == null ? "tính khi tiền về" : undefined} />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div><h3 className="mb-1 text-sm font-semibold">Số của kỳ</h3>{table(d.rows)}</div>
                <div><h3 className="mb-1 text-sm font-semibold">Chia theo đơn</h3>{table(d.split)}</div>
              </div>
              {d.discrepancies.length ? (
                <div className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">
                  <h3 className="font-semibold">Cần để ý</h3>
                  <ul className="mt-1 list-disc pl-5">{d.discrepancies.map((x, i) => <li key={i}>{x.label}{x.amount != null ? `: ${vnd(x.amount)}` : ""}{x.detail ? ` (${x.detail})` : ""}</li>)}</ul>
                </div>
              ) : <p className="text-sm text-emerald-800">Không có chênh lệch.</p>}
              <Panel>
                <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Chứng từ</h3>
                <ul className="divide-y divide-slate-100 text-sm">
                  {d.evidence.map((e) => (
                    <li key={e.id} className="flex flex-wrap items-center gap-2 px-4 py-2">
                      <span>{e.kind}</span><span className="font-mono text-xs text-slate-500">{e.ref}</span>
                      <span className="text-xs text-slate-500">· {e.verification} · {when(e.recorded_at, true)}</span>
                      {e.viewed ? <span className="ml-auto text-xs text-emerald-700">đã xem {when(e.viewed_at, true)}</span> : (
                        <button type="button" disabled={seen.isPending} onClick={() => seen.mutate(e.id)}
                          className="ml-auto rounded-lg px-2 py-1 text-xs font-medium text-emerald-800 ring-1 ring-emerald-300 hover:bg-emerald-50 disabled:opacity-50">Đã xem</button>
                      )}
                    </li>
                  ))}
                  {!d.evidence.length ? <li className="px-4 py-3 text-slate-500">Chưa có chứng từ.</li> : null}
                </ul>
                <p className="px-4 pb-2 text-xs text-slate-500">«Đã xem» chỉ ghi là anh đã xem, không phải xác minh và không đổi tiền.</p>
              </Panel>
              <Panel>
                <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Đơn trong kỳ ({d.items.length})</h3>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="text-left text-xs text-slate-500"><tr><th className="px-3 py-2">Mã đơn</th><th className="px-3">Loại</th><th className="px-3 text-right">Bot ghi</th><th className="px-3 text-right">Sàn trả</th><th className="px-3">Khớp</th></tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {d.items.map((r, i) => (
                        <tr key={i}><td className="px-3 py-1.5 font-mono text-xs">{r.order}</td><td className="px-3">{r.is_bot ? "qua bot" : "ngoài bot"}</td>
                          <td className="px-3 text-right tabular-nums">{vnd(r.approved)}</td><td className="px-3 text-right tabular-nums">{vnd(r.settled)}</td><td className="px-3">{r.match_label}</td></tr>
                      ))}
                      {!d.items.length ? <tr><td colSpan={5} className="px-3 py-3 text-slate-500">Báo cáo chưa có danh sách đơn.</td></tr> : null}
                    </tbody>
                  </table>
                </div>
              </Panel>
            </div>
          ) : null}
        </QueryBody>
      </div>
    </div>
  );
}

function PeriodBadge({ status, label }: { status: string; label: string }) {
  const tone = status === "MATCHED" ? "bg-emerald-50 text-emerald-800 ring-emerald-200" : status === "DISPUTED" ? "bg-rose-50 text-rose-700 ring-rose-200"
    : status === "REVERSED" ? "bg-slate-100 text-slate-500 ring-slate-200" : "bg-sky-50 text-sky-800 ring-sky-200";
  return <span className={cn("whitespace-nowrap rounded-full px-2 py-0.5 text-xs ring-1", tone)}>{label}</span>;
}

function SettlementView() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["bots", "settlement"], queryFn: fetchSettlement });
  const batches = useQuery({ queryKey: ["bots", "batches"], queryFn: fetchBatches });
  const [shown, setShown] = useState<number | null>(null);
  const [banks, setBanks] = useState<Set<number>>(new Set());
  const [adjusts, setAdjusts] = useState<Set<number>>(new Set());
  const [active, setActive] = useState<number | null>(null);
  const [error, setError] = useState("");
  const watch = useQuery({ queryKey: ["bots", "batch", active], queryFn: () => fetchBatch(active as number), enabled: active != null,
    refetchInterval: (q) => (q.state.data && !["pending", "running"].includes(q.state.data.status) ? false : 3000) });
  useEffect(() => {
    if (watch.data && !["pending", "running"].includes(watch.data.status)) {
      void client.invalidateQueries({ queryKey: ["bots", "settlement"] });
      void client.invalidateQueries({ queryKey: ["bots", "batches"] });
    }
  }, [watch.data, client]);
  const d = query.data;
  const waiting = (watch.data?.status === "pending" || watch.data?.status === "running")
    || (batches.data?.rows ?? []).some((b) => b.kind === "settlement" && b.status === "pending");
  const changes: SettlementChange[] = [
    ...(d?.periods ?? []).filter((p) => banks.has(p.batch_id) && p.confirm_amount != null)
      .map((p) => ({ type: "bank" as const, batch_id: p.batch_id, amount: p.confirm_amount as number })),
    ...[...adjusts].map((id) => ({ type: "adjust" as const, adjustment_id: id })),
  ];
  const send = useMutation({
    mutationFn: () => createSettlementBatch(changes),
    onSuccess: (res) => { setActive(res.id); setBanks(new Set()); setAdjusts(new Set()); setError("");
      void client.invalidateQueries({ queryKey: ["bots", "batches"] }); },
    onError: (e: Error) => setError(e.message),
  });
  const flip = (set: Set<number>, id: number) => { const n = new Set(set); if (n.has(id)) n.delete(id); else n.add(id); return n; };
  const bankCell = (p: SettlementPeriod) => (p.confirm_amount != null ? (
    <label className="flex items-center gap-2 whitespace-nowrap"><input type="checkbox" disabled={waiting} checked={banks.has(p.batch_id)} onChange={() => setBanks((s) => flip(s, p.batch_id))} />
      Đã nhận đúng {vnd(p.confirm_amount)}</label>
  ) : p.received != null ? <span className="text-xs text-emerald-700">đã ghi</span> : <span className="text-xs text-slate-400">chưa tính được</span>);
  return (
    <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được kỳ thanh toán.">
      {d ? (
        <div className="space-y-4">
          <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">
            Mỗi kỳ là một lần Shopee hoặc TikTok chuyển hoa hồng. Xem sao kê tài khoản, đúng số thì tick <b>Đã nhận đúng</b>; gửi <b>một</b> tin Telegram cho cả lô,
            anh bấm Duyệt thì bot ghi như nút trên màn 💳 Kỳ thanh toán. «Đối soát lại» và «Đã xem chứng từ» không đổi tiền nên làm ngay trên web.
          </p>
          {active != null && watch.data ? <BatchCard b={watch.data} /> : null}
          <Panel>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate-500">
                  <tr><th className="px-3 py-2">Kỳ</th><th className="px-3">Trạng thái</th><th className="px-3 text-right">Hoa hồng</th><th className="px-3 text-right">Phí + thuế</th>
                    <th className="px-3 text-right">Sàn chuyển</th><th className="px-3 text-right">Về tài khoản</th><th className="px-3 text-right">Khách</th><th className="px-3 text-right">Phần anh</th><th className="hidden px-3 sm:table-cell">Tiền về</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {d.periods.map((p) => (
                    <tr key={p.batch_id} className="hover:bg-slate-50">
                      <td className="px-3 py-2"><button type="button" onClick={() => setShown(p.batch_id)} className="text-left font-medium text-sky-800 hover:underline">{p.period} · #{p.batch_id}</button>
                        {p.payment_ref ? <div className="font-mono text-xs text-slate-400">{p.payment_ref}</div> : null}
                        <div className="mt-1 sm:hidden">{bankCell(p)}</div></td>
                      <td className="px-3"><PeriodBadge status={p.status} label={p.status_label} /></td>
                      <td className="px-3 text-right tabular-nums">{vnd(p.commission)}</td>
                      <td className="px-3 text-right tabular-nums">{p.fee == null && p.tax == null ? "—" : vnd((p.fee ?? 0) + (p.tax ?? 0))}</td>
                      <td className="px-3 text-right tabular-nums">{vnd(p.payout)}</td>
                      <td className="px-3 text-right tabular-nums">{vnd(p.received)}</td>
                      <td className="px-3 text-right tabular-nums">{vnd(p.customer)}</td>
                      <td className="px-3 text-right tabular-nums">{vnd(p.owner)}</td>
                      <td className="hidden px-3 sm:table-cell">{bankCell(p)}</td>
                    </tr>
                  ))}
                  {!d.periods.length ? <tr><td colSpan={9} className="px-3 py-3 text-slate-500">Chưa có kỳ nào.</td></tr> : null}
                </tbody>
              </table>
            </div>
          </Panel>
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Điều chỉnh đang mở <span className="font-normal text-slate-500">(hoa hồng đổi sau khi đã vào kỳ)</span></h3>
              <ul className="divide-y divide-slate-100 text-sm">
                {d.adjustments.map((a) => (
                  <li key={a.id} className="px-4 py-2"><label className="flex items-center gap-2">
                    <input type="checkbox" disabled={waiting} checked={adjusts.has(a.id)} onChange={() => setAdjusts((s) => flip(s, a.id))} />
                    <span className="font-mono text-xs">{a.order}</span> {vnd(a.old)} → <b>{vnd(a.new)}</b>
                    <span className={cn("ml-auto tabular-nums", a.delta < 0 ? "text-rose-700" : "text-emerald-700")}>{a.delta > 0 ? "+" : ""}{vnd(a.delta)}</span></label></li>
                ))}
                {!d.adjustments.length ? <li className="px-4 py-3 text-slate-500">Không có điều chỉnh nào cần đóng.</li> : null}
              </ul>
            </Panel>
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Nhật ký đối soát</h3>
              <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto text-sm">
                {d.history.map((h, i) => (
                  <li key={i} className="flex gap-2 px-4 py-1.5"><span className="shrink-0 text-xs text-slate-400">{when(h.at, true)}</span>
                    <span>{h.batch_id != null ? `#${h.batch_id} · ` : ""}{h.action}</span><span className="ml-auto shrink-0 text-xs text-slate-500">{h.actor}</span></li>
                ))}
                {!d.history.length ? <li className="px-4 py-3 text-slate-500">Chưa có.</li> : null}
              </ul>
            </Panel>
          </div>
          {changes.length ? (
            <div className="sticky bottom-3 z-10 space-y-2 rounded-xl bg-slate-900 px-4 py-3 text-sm text-white shadow-lg">
              <div className="flex flex-wrap items-center gap-3">
                <span><b>{changes.length}</b> việc chưa gửi</span>
                <button type="button" onClick={() => { setBanks(new Set()); setAdjusts(new Set()); }} className="text-slate-300 hover:text-white">Bỏ chọn</button>
                <button type="button" disabled={send.isPending || waiting} onClick={() => send.mutate()}
                  className="ml-auto inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 font-medium hover:bg-emerald-500 disabled:opacity-50">
                  <Send className="size-4" />Gửi duyệt qua Telegram
                </button>
              </div>
              {error ? <p className="text-xs text-rose-300">{error}</p> : null}
            </div>
          ) : null}
          {shown != null ? <SettlementDrawer id={shown} onClose={() => setShown(null)} /> : null}
        </div>
      ) : null}
    </QueryBody>
  );
}

// --- Hỗ trợ (ticket) ----------------------------------------------------------------------------------------------

function TicketDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["bots", "ticket", id], queryFn: () => fetchTicket(id) });
  const [target, setTarget] = useState<{ status: string; label: string; needs_reason: boolean } | null>(null);
  const [note, setNote] = useState("");
  const [reply, setReply] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const done = (text: string) => (t: unknown) => {
    client.setQueryData(["bots", "ticket", id], t); void client.invalidateQueries({ queryKey: ["bots", "support"] });
    setMsg(text); setError(""); setTarget(null); setNote(""); setReply("");
  };
  const move = useMutation({ mutationFn: () => setTicketStatus(id, target!.status, note), onSuccess: done("Đã đổi trạng thái."), onError: (e: Error) => setError(e.message) });
  const answer = useMutation({ mutationFn: () => replyTicket(id, reply), onSuccess: done("Đã gửi trả lời cho khách."), onError: (e: Error) => setError(e.message) });
  const d = query.data;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30" onClick={onClose}>
      <div className="h-full w-full max-w-xl overflow-y-auto bg-slate-50 p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <h2 className="text-lg font-semibold text-slate-900">Yêu cầu #{id}</h2>
          <button type="button" onClick={onClose} aria-label="Đóng" className="grid size-9 shrink-0 place-items-center rounded-lg hover:bg-slate-200"><X className="size-5" /></button>
        </div>
        <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được yêu cầu.">
          {d ? (
            <div className="mt-3 space-y-4 text-sm">
              <div className="flex flex-wrap items-center gap-2 text-slate-600">
                <span className="rounded-full bg-white px-2 py-0.5 text-xs ring-1 ring-slate-200">{d.status_label}</span>
                <span>{d.category}</span><span>· {d.username ? `@${d.username}` : "chưa có username"} · <span className="font-mono">{d.user_id}</span></span>
              </div>
              <blockquote className="whitespace-pre-wrap rounded-lg bg-white p-3 italic ring-1 ring-slate-200">{d.message}</blockquote>
              {d.resolution ? <p>Kết luận: {d.resolution}</p> : null}
              {msg ? <p className="rounded-lg bg-emerald-50 px-3 py-2 text-emerald-800">{msg}</p> : null}
              {error ? <p className="rounded-lg bg-rose-50 px-3 py-2 text-rose-700">{error}</p> : null}
              {d.can_reply ? (
                <div className="space-y-2">
                  <textarea value={reply} onChange={(e) => setReply(e.target.value)} maxLength={1000} rows={3} aria-label="Trả lời khách"
                    placeholder="Trả lời khách (bot gửi đúng nội dung này, tối đa 1.000 ký tự)" className="w-full rounded-lg p-2 ring-1 ring-slate-300" />
                  <button type="button" disabled={!reply.trim() || answer.isPending} onClick={() => answer.mutate()}
                    className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-3 py-1.5 font-medium text-white hover:bg-emerald-800 disabled:opacity-50"><Send className="size-4" />Gửi khách</button>
                </div>
              ) : null}
              {d.targets.length ? (
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-2">
                    {d.targets.map((t) => <Chip key={t.status} on={target?.status === t.status} onClick={() => setTarget(target?.status === t.status ? null : t)}>{t.label}</Chip>)}
                  </div>
                  {target ? (
                    <div className="space-y-2 rounded-lg bg-white p-3 ring-1 ring-slate-200">
                      <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} aria-label="Lý do"
                        placeholder={target.needs_reason ? "Lý do (bắt buộc, khách sẽ thấy)" : "Lý do (không bắt buộc)"} className="w-full rounded-lg px-2 py-1.5 ring-1 ring-slate-300" />
                      <button type="button" disabled={move.isPending || (target.needs_reason && !note.trim())} onClick={() => move.mutate()}
                        className="rounded-lg bg-slate-800 px-3 py-1.5 font-medium text-white disabled:opacity-50">Chuyển sang {target.label}</button>
                    </div>
                  ) : null}
                </div>
              ) : null}
              <Panel>
                <h3 className="border-b border-slate-100 px-4 py-2 font-semibold">Dữ liệu đối chiếu <span className="font-normal text-slate-500">(chỉ đọc)</span></h3>
                <ul className="space-y-1 px-4 py-2 text-xs text-slate-700">{d.facts.map((f, i) => <li key={i} className="whitespace-pre-wrap">{f}</li>)}</ul>
              </Panel>
              <Panel>
                <h3 className="border-b border-slate-100 px-4 py-2 font-semibold">Lịch sử</h3>
                <ul className="divide-y divide-slate-100">
                  {d.history.map((h, i) => <li key={i} className="px-4 py-1.5"><span className="text-xs text-slate-400">{when(h.at, true)}</span> · {h.actor} · {h.action}{h.change ? ` ${h.change}` : ""}{h.note ? `: ${h.note}` : ""}</li>)}
                </ul>
              </Panel>
              <p className="text-xs text-slate-500">Ticket chỉ để kiểm tra và trả lời; không sửa hoa hồng, ví hay chi trả.</p>
            </div>
          ) : null}
        </QueryBody>
      </div>
    </div>
  );
}

function SupportView() {
  const [group, setGroup] = useState("new");
  const [shown, setShown] = useState<number | null>(null);
  const query = useQuery({ queryKey: ["bots", "support", group], queryFn: () => fetchSupport(group), placeholderData: keepPreviousData });
  const d = query.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">{(d?.groups ?? []).map((g) => <Chip key={g.key} on={group === g.key} onClick={() => setGroup(g.key)}>{g.label} ({g.count})</Chip>)}</div>
      <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được yêu cầu hỗ trợ.">
        <Panel>
          <ul className="divide-y divide-slate-100 text-sm">
            {(d?.tickets ?? []).map((t) => (
              <li key={t.id}><button type="button" onClick={() => setShown(t.id)} className="flex w-full flex-wrap items-baseline gap-x-2 px-4 py-2 text-left hover:bg-slate-50">
                <b>#{t.id}</b><span>{t.category}</span><span className="text-xs text-slate-500">· {t.username ? `@${t.username}` : t.user_id} · cập nhật {when(t.updated_at)}</span>
                <span className="w-full truncate text-slate-600">{t.message}</span></button></li>
            ))}
            {d && !d.tickets.length ? <li className="px-4 py-3 text-slate-500">Không có yêu cầu nào ở nhóm này.</li> : null}
          </ul>
        </Panel>
      </QueryBody>
      {shown != null ? <TicketDrawer id={shown} onClose={() => setShown(null)} /> : null}
    </div>
  );
}

// --- Nhắc mùa sale, deal hời, tin giới thiệu, báo mã -------------------------------------------------------------

function Toggle({ on, label, onClick, busy }: { on: boolean; label: string; onClick: () => void; busy: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={busy} onClick={onClick}
      className={cn("inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm ring-1 disabled:opacity-50", on ? "bg-emerald-50 text-emerald-900 ring-emerald-300" : "bg-slate-50 text-slate-500 ring-slate-300")}>
      <span className={cn("size-2.5 rounded-full", on ? "bg-emerald-600" : "bg-slate-400")} />{label}: <b>{on ? "bật" : "tắt"}</b>
    </button>
  );
}

function SlotRow({ s, busy, act }: { s: SaleSlot; busy: boolean; act: (a: "approve" | "skip" | "undo") => void }) {
  const [open, setOpen] = useState(false);
  const tone = s.status === "approved" ? "text-emerald-800" : s.status === "pending" ? "text-amber-700" : "text-slate-500";
  return (
    <li className="px-4 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <b>{s.label}</b><span className="text-xs text-slate-500">{when(s.at)} · {s.tier}, {s.stage}</span>
        <span className={cn("text-xs", tone)}>{s.status_label}</span>
        <button type="button" onClick={() => setOpen(!open)} className="text-xs text-sky-800 hover:underline">{open ? "Ẩn tin" : "Xem tin"}</button>
        {s.can_change ? (
          <span className="ml-auto flex gap-2">
            {s.status === "approved" ? <button type="button" disabled={busy} onClick={() => act("undo")} className="rounded-lg px-2.5 py-1 text-xs ring-1 ring-slate-300 disabled:opacity-50">Huỷ duyệt</button> : <>
              <button type="button" disabled={busy} onClick={() => act("approve")} className="rounded-lg bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50">Duyệt gửi</button>
              {s.status !== "skipped" ? <button type="button" disabled={busy} onClick={() => act("skip")} className="rounded-lg px-2.5 py-1 text-xs ring-1 ring-slate-300 disabled:opacity-50">Bỏ qua</button> : null}
            </>}
          </span>
        ) : null}
      </div>
      {open ? <blockquote className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm ring-1 ring-slate-200">{s.text}</blockquote> : null}
    </li>
  );
}

function EngageView() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["bots", "engage"], queryFn: fetchEngage });
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<string | null>(null);
  const after = (text: string) => () => { setNote(text); setError(""); void client.invalidateQueries({ queryKey: ["bots", "engage"] }); };
  const fail = (e: Error) => setError(e.message);
  const flip = useMutation({ mutationFn: ({ key, on }: { key: EngageSwitch; on: boolean }) => setEngageSwitch(key, on), onSuccess: after("Đã lưu."), onError: fail });
  const deal = useMutation({ mutationFn: ({ id, on }: { id: number; on: boolean }) => setDealItem(id, on), onSuccess: after("Đã lưu món."), onError: fail });
  const slot = useMutation({ mutationFn: ({ id, a }: { id: string; a: "approve" | "skip" | "undo" }) => setSaleSlot(id, a),
    onSuccess: (r) => after(r.status === "approved" ? "Đã duyệt: bot gửi đúng giờ." : r.status === "skipped" ? "Đã bỏ qua lượt này." : "Đã huỷ duyệt.")(), onError: fail });
  const announce = useMutation({ mutationFn: (key: string) => sendAnnouncement(key),
    onSuccess: (r) => after(r.queued ? `Đã đưa ${r.queued} tin vào hàng chờ, bot gửi ngay (Telegram và Zalo).` : "Mọi khách đã nhận tin này rồi.")(), onError: fail });
  const d: Engage | undefined = query.data;
  const sw = (key: EngageSwitch, label: string) => d ? <Toggle key={key} on={d.switches[key]} label={label} busy={flip.isPending} onClick={() => flip.mutate({ key, on: !d.switches[key] })} /> : null;
  return (
    <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được.">
      {d ? (
        <div className="space-y-4">
          <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">Không đụng tiền nên bấm là áp ngay, cùng luật và cùng 📊 Lịch sử với màn ⚙️ Cài đặt → 📣 Nhắc mùa sale trên Telegram.</p>
          {note ? <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">{note}</p> : null}
          {error ? <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p> : null}
          <Panel>
            <div className="space-y-2 border-b border-slate-100 p-4">
              <h3 className="text-sm font-semibold">Nhắc mùa sale <span className="font-normal text-slate-500">· {d.sale.recipients} khách sẽ nhận · {d.sale.dormant} khách lâu không dùng có thêm câu «{d.sale.dormant_opener}»</span></h3>
              <div className="flex flex-wrap gap-2">{sw("sale", "Nhắc mùa sale")}{sw("nudge", "Nhắc link chưa dùng")}{sw("price_drop", "Báo giảm giá món từng xem")}{sw("watchlist", "Theo dõi giá")}</div>
              <p className="text-xs text-slate-500">Nhắc link 7 ngày qua: {d.sale.nudge.total} tin ({d.sale.nudge.sent} đã gửi) · báo giảm giá: {d.sale.price_drop} · theo dõi giá: {d.sale.watch.items} món, {d.sale.watch.sent} tin 7 ngày. Mỗi lượt nhắc sale phải duyệt mới gửi.</p>
            </div>
            <ul className="divide-y divide-slate-100 text-sm">
              {d.sale.slots.map((s) => <SlotRow key={s.id} s={s} busy={slot.isPending} act={(a) => slot.mutate({ id: s.id, a })} />)}
              {!d.sale.slots.length ? <li className="px-4 py-3 text-slate-500">Không có dịp nào trong 45 ngày tới.</li> : null}
            </ul>
          </Panel>
          <Panel>
            <div className="space-y-2 border-b border-slate-100 p-4">
              <h3 className="text-sm font-semibold">Deal hời <span className="font-normal text-slate-500">· {d.deals.subscribers} khách chọn danh mục · đoán gu được {d.deals.inferred} khách · hôm nay gửi {d.deals.sent_today} tin cho {d.deals.sent_people} khách</span></h3>
              <div className="flex flex-wrap gap-2">{sw("deals", "Deal hời")}{sw("deals_infer", "Đoán gu khách chưa chọn")}{sw("deals_xtra_note", "Nhắc mua đúng món")}{sw("deals_saving_rank", "Xếp theo tổng tiết kiệm")}</div>
              <p className="text-xs text-slate-500">{d.deals.scan}{d.deals.per_category.length ? " · " + d.deals.per_category.map((c) => `${c.label} ${c.count}`).join(" · ") : ""}</p>
            </div>
            <div className="max-h-[420px] overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-4 py-2">Món đang hời (12 giờ qua)</th><th className="hidden px-3 text-right sm:table-cell">Giá</th><th className="hidden px-3 text-right sm:table-cell">Hoàn</th><th className="px-3">Gửi khách</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {d.deals.items.map((i) => (
                    <tr key={i.item_id} className={i.removed ? "text-slate-400" : undefined}>
                      <td className="px-4 py-1.5"><div className="line-clamp-2">{i.name}</div><div className="text-xs text-slate-500">{i.category}{i.drop_pct != null ? ` · −${i.drop_pct}%` : ""}{i.rating ? ` · ⭐${i.rating}` : ""}<span className="sm:hidden"> · {vnd(i.price)}</span></div></td>
                      <td className="hidden px-3 text-right tabular-nums sm:table-cell">{vnd(i.price)}{i.usual ? <div className="text-xs text-slate-400 line-through">{vnd(i.usual)}</div> : null}</td>
                      <td className="hidden px-3 text-right tabular-nums sm:table-cell">{vnd(i.cashback)}</td>
                      <td className="px-3"><button type="button" disabled={deal.isPending} onClick={() => deal.mutate({ id: i.item_id, on: i.removed })}
                        className={cn("whitespace-nowrap rounded-lg px-2.5 py-1 text-xs ring-1 disabled:opacity-50", i.removed ? "ring-emerald-300 text-emerald-800" : "ring-slate-300")}>{i.removed ? "Lấy lại" : "Bỏ món"}</button></td>
                    </tr>
                  ))}
                  {!d.deals.items.length ? <tr><td colSpan={4} className="px-4 py-3 text-slate-500">Chưa có món hời trong 12 giờ qua.</td></tr> : null}
                </tbody>
              </table>
            </div>
          </Panel>
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Tin giới thiệu <span className="font-normal text-slate-500">(mỗi khách nhận một lần)</span></h3>
              <ul className="divide-y divide-slate-100 text-sm">
                {d.announcements.map((a) => (
                  <li key={a.key} className="space-y-2 px-4 py-2">
                    <div className="flex flex-wrap items-center gap-2"><b>{a.title}</b><span className="text-xs text-slate-500">đã gửi {a.sent} · còn {a.waiting} khách ({a.telegram} Telegram, {a.zalo} Zalo)</span>
                      <button type="button" onClick={() => setPreview(preview === a.key ? null : a.key)} className="text-xs text-sky-800 hover:underline">{preview === a.key ? "Ẩn tin" : "Xem tin"}</button>
                      {a.waiting ? <button type="button" disabled={announce.isPending}
                        onClick={() => { if (window.confirm(`Gửi «${a.title}» cho ${a.waiting} khách chưa nhận?`)) announce.mutate(a.key); }}
                        className="ml-auto inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50"><Send className="size-3.5" />Gửi {a.waiting} khách</button> : null}
                    </div>
                    {preview === a.key ? <blockquote className="whitespace-pre-wrap rounded-lg bg-slate-50 p-3 ring-1 ring-slate-200">{a.text}{a.buttons.length ? <div className="mt-2 flex flex-wrap gap-1">{a.buttons.map((b) => <span key={b} className="rounded bg-white px-2 py-0.5 text-xs ring-1 ring-slate-200">{b}</span>)}</div> : null}</blockquote> : null}
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Báo mã giảm giá</h3>
              <div className="space-y-2 p-4 text-sm">
                <div className="flex flex-wrap gap-2">{sw("voucher", "Báo mã")}{sw("voucher_customers", "Gửi mọi khách (tắt = chỉ admin)")}</div>
                <p className="text-slate-600">Kênh: {d.sale.voucher.bound ? "đã gắn" : "chưa gắn (gắn trên Telegram)"} · 7 ngày qua {d.sale.voucher.posts} tin mã, {d.sale.voucher.sent} tin gửi khách · {d.sale.voucher.on} khách đang nhận.</p>
              </div>
            </Panel>
          </div>
        </div>
      ) : null}
    </QueryBody>
  );
}

function PolicyView() {
  const query = useQuery({ queryKey: ["bots", "policy"], queryFn: fetchPolicy });
  const d = query.data;
  return (
    <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được chính sách.">
      {d ? (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <Stat label="Tỉ lệ chia chung (trần)" value={pct(d.share_bps)} note={d.label} />
            <Stat label="Dự phòng phí" value={pct(d.reserve.fee_bps)} />
            <Stat label="Dự phòng thuế" value={pct(d.reserve.tax_reserve_bps)} />
            <Stat label="Chia theo hạng" value={d.membership_enabled ? "Đang bật" : "Tắt"} />
          </div>
          <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">
            Sửa số, xem ngay khách mỗi hạng nhận bao nhiêu, rồi gửi <b>một</b> tin Telegram cho cả các thay đổi. Anh bấm Duyệt thì bot áp dụng
            như trên màn % hoàn / Hạng thành viên / Dự phòng thuế & phí và ghi vào Lịch sử cấu hình.
          </p>
          <PolicyEditor key={JSON.stringify([d.share_bps, d.ranks, d.thresholds, d.reserve, d.upcoming_shares, d.upcoming_reserves])} d={d} />
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Lịch sử tỉ lệ chia</h3>
              <ul className="divide-y divide-slate-100 text-sm">
                {d.share_history.map((s) => <li key={s.id} className="flex justify-between px-4 py-2"><span>từ {when(s.effective_at, true)}</span><b>{pct(s.share_bps)}</b></li>)}
                {!d.share_history.length ? <li className="px-4 py-3 text-slate-500">Chưa đổi lần nào: dùng mặc định cấu hình.</li> : null}
              </ul>
            </Panel>
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Lịch sử dự phòng phí, thuế</h3>
              <ul className="divide-y divide-slate-100 text-sm">
                {d.reserve_history.map((s) => <li key={s.id} className="flex justify-between px-4 py-2"><span>{s.account_kind} · từ {when(s.effective_at, true)}</span><b>phí {pct(s.fee_bps)} · thuế {pct(s.tax_reserve_bps)}</b></li>)}
                {!d.reserve_history.length ? <li className="px-4 py-3 text-slate-500">Chưa đổi lần nào.</li> : null}
              </ul>
            </Panel>
          </div>
        </div>
      ) : null}
    </QueryBody>
  );
}

// --- AI Store -----------------------------------------------------------------------------------------------------

// --- AI Store: giá bán, bật/tắt (làm thẳng) · nạp, cộng trừ ví (một tin Telegram) -------------------------------------

/** «10%», «7,5%», «10» (≤ 100 hiểu là %), «5k», «5000», «5.000đ» → mã mức tăng của bot (p1000 / v5000). */
function markupCode(text: string): string | null {
  const raw = text.trim().toLowerCase().replace(/\s|\+/g, "");
  if (!raw) return null;
  const pct = raw.replace(/%$/, "").replace(",", ".");
  if (/^\d+(\.\d{1,2})?$/.test(pct) && (raw.endsWith("%") || Number(pct) <= 100)) return `p${Math.round(Number(pct) * 100)}`;
  const k = raw.match(/^(\d+)k$/);
  if (k) return `v${Number(k[1]) * 1000}`;
  const n = raw.replace(/[.đ]/g, "");
  return /^\d+$/.test(n) ? `v${Number(n)}` : null;
}

function StorePrices() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["bots", "store-products"], queryFn: fetchStoreProducts });
  const [code, setCode] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  const [own, setOwn] = useState<{ id: number; code: string } | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const d = query.data;
  const preview = useQuery({ queryKey: ["bots", "markup-preview", code], queryFn: () => previewMarkup({ product_id: null, code: code as string }),
    enabled: code != null && code !== d?.global.code, retry: false });
  const ownPreview = useQuery({ queryKey: ["bots", "markup-preview", own], queryFn: () => previewMarkup({ product_id: own!.id, code: own!.code }),
    enabled: own != null, retry: false });
  const done = (text: string) => { setNote(text); setError(""); void client.invalidateQueries({ queryKey: ["bots", "store-products"] });
    void client.invalidateQueries({ queryKey: ["bots", "store"] }); };
  const apply = useMutation({ mutationFn: (body: { product_id: number | null; code: string }) => applyMarkup(body),
    onSuccess: (r, body) => { done(`Đã đổi giá ${r.changed} món.`); if (body.product_id == null) setCode(null); else setOwn(null); },
    onError: (e: Error) => setError(e.message) });
  const toggle = useMutation({ mutationFn: (p: StoreProduct) => setProductActive(p.id, !p.active),
    onSuccess: (r) => done(r.active ? "Đã bật món." : "Đã tắt món: khách không thấy, không mua được."), onError: (e: Error) => setError(e.message) });
  const pick = (c: string) => { setCode(c); setCustom(""); };
  const switchFor = (p: StoreProduct) => (
    <button type="button" role="switch" aria-checked={p.active} aria-label={`${p.active ? "Tắt" : "Bật"} ${p.name}`} disabled={toggle.isPending}
      onClick={() => toggle.mutate(p)}
      className={cn("whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ring-1", p.active ? "bg-emerald-50 text-emerald-800 ring-emerald-300" : "bg-slate-100 text-slate-500 ring-slate-300")}>
      {p.active ? "Đang bật" : "Đang tắt"}
    </button>
  );
  const typed = markupCode(custom);
  const pv = preview.data;
  return (
    <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được sản phẩm.">
      {d ? (
        <Panel>
          <div className="space-y-3 border-b border-slate-100 p-4">
            <h3 className="text-sm font-semibold">Giá bán <span className="font-normal text-slate-500">(giá lẻ FatCat + mức tăng; làm thẳng trên web như 💲 Tăng giá bán, áp ngay)</span></h3>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-slate-600">Mức chung đang dùng: <b>{d.global.label}</b> · đổi thành</span>
              {d.presets.map((m) => <Chip key={m.code} on={code === m.code} onClick={() => pick(m.code)}>{m.label}</Chip>)}
              <input value={custom} onChange={(e) => { setCustom(e.target.value); const c = markupCode(e.target.value); setCode(c); }}
                placeholder="mức khác: 12% / 3000" aria-label="Mức tăng khác" className="w-40 rounded-lg px-2 py-1 ring-1 ring-slate-300" />
              {custom && !typed ? <span className="text-xs text-rose-700">chưa hiểu mức này</span> : null}
            </div>
            {preview.isError ? <p className="text-sm text-rose-700">{(preview.error as Error).message}</p> : null}
            {code != null && code !== d.global.code && pv ? (
              <div className="rounded-lg bg-slate-50 p-3 text-sm ring-1 ring-slate-200">
                <p>Đổi giá <b>{pv.changed}</b> món. 30 ngày qua bán {pv.projection.sold} món: lãi {vnd(pv.projection.profit)} → nếu bán y vậy với giá mới <b>{vnd(pv.projection.new_profit)}</b>. Món có giá riêng giữ giá riêng.</p>
                <ul className="mt-2 max-h-48 space-y-0.5 overflow-y-auto text-xs text-slate-600">
                  {pv.rows.filter((r) => r.new_price !== r.price).map((r) => <li key={r.id}>{r.name}: <span className="line-through">{vnd(r.price)}</span> → <b className="text-slate-900">{vnd(r.new_price)}</b> (vốn {vnd(r.cost)})</li>)}
                </ul>
                <div className="mt-2 flex gap-2">
                  <button type="button" disabled={apply.isPending} onClick={() => apply.mutate({ product_id: null, code })}
                    className="rounded-lg bg-emerald-700 px-3 py-1.5 font-medium text-white hover:bg-emerald-800 disabled:opacity-50">Áp dụng mức chung</button>
                  <button type="button" onClick={() => { setCode(null); setCustom(""); }} className="rounded-lg px-3 py-1.5 ring-1 ring-slate-300">Bỏ</button>
                </div>
              </div>
            ) : null}
            {note ? <p className="text-sm text-emerald-800">{note}</p> : null}
            {error ? <p className="text-sm text-rose-700">{error}</p> : null}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm sm:min-w-[760px]">
              <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-4 py-2">Món</th><th className="px-3 text-right">Giá bán</th><th className="hidden px-3 text-right sm:table-cell">Giá vốn</th><th className="hidden px-3 text-right sm:table-cell">Lãi / món</th><th className="px-3">Mức tăng riêng</th><th className="hidden px-3 sm:table-cell">Bán</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {d.products.map((p) => {
                  const editing = own?.id === p.id;
                  const row = editing ? ownPreview.data?.rows[0] : undefined;
                  return (
                    <tr key={p.id} className={p.active && p.available ? undefined : "text-slate-400"}>
                      <td className="px-4 py-2">{p.name}{!p.available ? <span className="ml-1 text-xs">(FatCat hết hàng)</span> : null}
                        <div className="mt-1 sm:hidden">{switchFor(p)}</div></td>
                      <td className="px-3 text-right tabular-nums">{vnd(p.price)}</td><td className="hidden px-3 text-right tabular-nums sm:table-cell">{vnd(p.cost)}</td>
                      <td className={cn("hidden px-3 text-right tabular-nums sm:table-cell", p.margin != null && p.margin < 0 && "text-red-600")}>{vnd(p.margin)}</td>
                      <td className="px-3">
                        {p.fatcat && p.available ? (
                          <div className="flex flex-wrap items-center gap-2">
                            <select value={editing ? own!.code : p.own?.code ?? "x"} aria-label={`Mức tăng riêng ${p.name}`}
                              onChange={(e) => setOwn(e.target.value === (p.own?.code ?? "x") ? null : { id: p.id, code: e.target.value })}
                              className="rounded-md bg-white px-1.5 py-1 text-xs ring-1 ring-slate-300">
                              <option value="x">theo mức chung</option>
                              {d.presets.map((m) => <option key={m.code} value={m.code}>{m.label}</option>)}
                              {p.own && !d.presets.some((m) => m.code === p.own!.code) ? <option value={p.own.code}>{p.own.label}</option> : null}
                            </select>
                            {editing && row ? (
                              <>
                                <span className="text-xs">→ <b>{vnd(row.new_price)}</b></span>
                                <button type="button" disabled={apply.isPending} onClick={() => apply.mutate({ product_id: p.id, code: own!.code })}
                                  className="rounded-md bg-emerald-700 px-2 py-0.5 text-xs font-medium text-white disabled:opacity-50">Áp dụng</button>
                              </>
                            ) : null}
                          </div>
                        ) : <span className="text-xs">—</span>}
                      </td>
                      <td className="hidden px-3 sm:table-cell">{switchFor(p)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : null}
    </QueryBody>
  );
}

function StoreMoney() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["bots", "store-money"], queryFn: fetchStoreMoney, refetchInterval: 30_000 });
  const [topups, setTopups] = useState<Record<number, "topup" | "topup_cancel">>({});
  const [adjusts, setAdjusts] = useState<{ user: StoreCustomer; delta: number; note: string }[]>([]);
  const [ref, setRef] = useState("");
  const [found, setFound] = useState<StoreCustomer | null>(null);
  const [sign, setSign] = useState<1 | -1>(1);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [active, setActive] = useState<number | null>(null);
  const [error, setError] = useState("");
  const watch = useQuery({ queryKey: ["bots", "store-batch", active], queryFn: () => fetchStoreBatch(active as number), enabled: active != null,
    refetchInterval: (q) => (q.state.data && !["queued", "pending", "running"].includes(q.state.data.status) ? false : 3000) });
  useEffect(() => {
    if (watch.data && !["queued", "pending", "running"].includes(watch.data.status)) {
      void client.invalidateQueries({ queryKey: ["bots", "store-money"] });
      void client.invalidateQueries({ queryKey: ["bots", "store"] });
    }
  }, [watch.data, client]);
  const lookup = useMutation({ mutationFn: () => findStoreCustomer(ref.trim()), onSuccess: (u) => { setFound(u); setError(""); },
    onError: (e: Error) => { setFound(null); setError(e.message); } });
  const value = parseVnd(amount);
  const addAdjust = () => {
    if (!found || !value || reason.trim().length < 3) { setError("Cần khách, số tiền và lý do (khách sẽ thấy lý do)."); return; }
    setAdjusts((a) => [...a, { user: found, delta: sign * value, note: reason.trim() }]);
    setAmount(""); setReason(""); setFound(null); setRef(""); setError("");
  };
  const changes: StoreChange[] = [
    ...Object.entries(topups).map(([id, type]) => ({ type, id: Number(id) })),
    ...adjusts.map((a) => ({ type: "adjust" as const, user_id: a.user.user_id, delta: a.delta, note: a.note })),
  ];
  const rows = query.data?.topups ?? [];
  // Mã nạp đã nằm trong lô chưa duyệt xong: khoá để không gửi trùng (bot cũng bỏ qua mã đã xử lý).
  const locked = new Map<number, number>();
  const live = (b: Batch) => ["queued", "pending", "running"].includes(b.status);
  for (const b of [...(query.data?.batches ?? []), ...(watch.data ? [watch.data] : [])])
    if (live(b)) for (const i of b.items as { topup_id?: number }[]) if (i.topup_id != null) locked.set(i.topup_id, b.id);
  const total = rows.filter((t) => topups[t.id] === "topup").reduce((n, t) => n + t.amount, 0) + adjusts.reduce((n, a) => n + a.delta, 0);
  const waiting = watch.data != null && ["queued", "pending", "running"].includes(watch.data.status);
  const send = useMutation({ mutationFn: () => createStoreBatch(changes),
    onSuccess: (r) => { setActive(r.id); setTopups({}); setAdjusts([]); setError(""); void client.invalidateQueries({ queryKey: ["bots", "store-money"] }); },
    onError: (e: Error) => setError(e.message) });
  const input = "rounded-lg px-2 py-1.5 ring-1 ring-slate-300";
  return (
    <div className="space-y-3">
      {active != null && watch.data ? <BatchCard b={watch.data} /> : null}
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel>
          <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Mã nạp đang chờ <span className="font-normal text-slate-500">(SePay chưa tự cộng: xem sao kê rồi chọn)</span></h3>
          <ul className="divide-y divide-slate-100 text-sm">
            {rows.map((t) => (
              <li key={t.id} className="space-y-1 px-4 py-2">
                <div className="flex justify-between gap-2"><span>#{t.id} · <span className="font-mono text-xs">{t.code}</span> · {t.user}<span className="text-xs text-slate-500"> · {when(t.created_at)}</span></span><b className="tabular-nums">{vnd(t.amount)}</b></div>
                {locked.has(t.id) ? <p className="text-xs text-amber-700">đang trong lô #{locked.get(t.id)} chờ duyệt</p> : <div className="flex gap-2">
                  <Chip on={topups[t.id] === "topup"} onClick={() => setTopups((m) => { const n = { ...m }; if (n[t.id] === "topup") delete n[t.id]; else n[t.id] = "topup"; return n; })}>Đã nhận tiền, cộng ví</Chip>
                  <Chip on={topups[t.id] === "topup_cancel"} onClick={() => setTopups((m) => { const n = { ...m }; if (n[t.id] === "topup_cancel") delete n[t.id]; else n[t.id] = "topup_cancel"; return n; })}>Huỷ mã</Chip>
                </div>}
              </li>
            ))}
            {!rows.length ? <li className="px-4 py-3 text-slate-500">Không có mã nạp nào đang chờ.</li> : null}
          </ul>
        </Panel>
        <Panel>
          <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Cộng / trừ ví khách <span className="font-normal text-slate-500">(hoàn tiền, cộng nhầm…)</span></h3>
          <div className="space-y-2 p-4 text-sm">
            <div className="flex gap-2">
              <input value={ref} onChange={(e) => { setRef(e.target.value); setFound(null); }} onKeyDown={(e) => { if (e.key === "Enter" && ref.trim()) lookup.mutate(); }}
                placeholder="@username hoặc ID" aria-label="Khách AI Store" className={cn(input, "flex-1")} />
              <button type="button" disabled={!ref.trim() || lookup.isPending} onClick={() => lookup.mutate()} className="rounded-lg px-3 ring-1 ring-slate-300 hover:bg-slate-50 disabled:opacity-50">Tìm</button>
            </div>
            {found ? <p className="text-slate-700">{found.label} · ví đang có <b>{vnd(found.balance)}</b></p> : null}
            <div className="flex flex-wrap items-center gap-2">
              <Chip on={sign === 1} onClick={() => setSign(1)}>Cộng</Chip><Chip on={sign === -1} onClick={() => setSign(-1)}>Trừ</Chip>
              <input value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="số tiền, vd 20000" inputMode="numeric" aria-label="Số tiền" className={cn(input, "w-36")} />
              <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="lý do, vd hoàn đơn 12" aria-label="Lý do" className={cn(input, "min-w-0 basis-full sm:basis-auto sm:flex-1")} />
              <button type="button" onClick={addAdjust} className="rounded-lg bg-slate-800 px-3 py-1.5 font-medium text-white hover:bg-slate-700">Thêm vào lô</button>
            </div>
            {adjusts.length ? (
              <ul className="space-y-1">
                {adjusts.map((a, i) => (
                  <li key={i} className="flex items-center gap-2 rounded-md bg-slate-50 px-2 py-1">
                    <span>{a.user.label}</span><b className={cn("tabular-nums", a.delta < 0 ? "text-rose-700" : "text-emerald-700")}>{a.delta > 0 ? "+" : "−"}{vnd(Math.abs(a.delta))}</b>
                    <span className="min-w-0 flex-1 truncate text-slate-500">{a.note}</span>
                    <button type="button" aria-label="Bỏ" onClick={() => setAdjusts((all) => all.filter((_, j) => j !== i))} className="text-slate-400 hover:text-slate-700"><X className="size-4" /></button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </Panel>
      </div>
      {error && !changes.length ? <p className="text-sm text-rose-700">{error}</p> : null}
      {changes.length ? (
        <div className="sticky bottom-3 z-10 space-y-2 rounded-xl bg-slate-900 px-4 py-3 text-sm text-white shadow-lg">
          <div className="flex flex-wrap items-center gap-3">
            <span><b>{changes.length}</b> việc · ví khách {total >= 0 ? "+" : "−"}{vnd(Math.abs(total))}</span>
            <button type="button" onClick={() => { setTopups({}); setAdjusts([]); }} className="text-slate-300 hover:text-white">Bỏ hết</button>
            <button type="button" disabled={send.isPending || waiting} onClick={() => send.mutate()}
              className="ml-auto inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 font-medium hover:bg-emerald-500 disabled:opacity-50">
              <Send className="size-4" />Gửi duyệt qua Telegram
            </button>
          </div>
          {error ? <p className="text-xs text-rose-300">{error}</p> : null}
        </div>
      ) : null}
    </div>
  );
}

function StoreView() {
  const query = useQuery({ queryKey: ["bots", "store"], queryFn: fetchStore });
  const d = query.data;
  return (
    <QueryBody isLoading={query.isLoading} isError={query.isError} loadingText="Đang tải…" errorText="Không đọc được AI Store.">
      {d ? (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <Stat label="Doanh thu hôm nay" value={vnd(d.stats.revenue_today)} note={`lãi ${vnd(d.stats.profit_today)}`} />
            <Stat label="Doanh thu 7 ngày" value={vnd(d.stats.revenue_7d)} note={`lãi ${vnd(d.stats.profit_7d)}`} />
            <Stat label="Từ đầu" value={vnd(d.stats.revenue_all)} note={`lãi ${vnd(d.stats.profit_all)}`} />
            <Stat label="Chờ xử lý" value={`${d.stats.pending_orders} đơn · ${d.stats.pending_topups} nạp`} note={`${d.stats.buyers}/${d.stats.users} khách đã mua`} />
          </div>
          <StoreMoney />
          <StorePrices />
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Đơn gần đây</h3>
              <ul className="max-h-[480px] divide-y divide-slate-100 overflow-y-auto text-sm">
                {d.orders.map((o) => <li key={o.id} className="flex justify-between gap-2 px-4 py-2"><span className="min-w-0 truncate">#{o.id} · {o.product} ×{o.quantity}<span className="text-xs text-slate-500"> · {o.status}{o.admin ? " · admin" : ""} · {when(o.created_at)}</span></span><b className="shrink-0 tabular-nums">{vnd(o.total - o.refunded)}</b></li>)}
              </ul>
            </Panel>
            <Panel>
              <h3 className="border-b border-slate-100 px-4 py-2 text-sm font-semibold">Nạp tiền gần đây</h3>
              <ul className="max-h-[480px] divide-y divide-slate-100 overflow-y-auto text-sm">
                {d.topups.map((t) => <li key={t.id} className="flex justify-between gap-2 px-4 py-2"><span>#{t.id} · khách {t.user_id}<span className="text-xs text-slate-500"> · {t.status} · {when(t.created_at)}</span></span><b className="tabular-nums">{vnd(t.credited ?? t.amount)}</b></li>)}
              </ul>
            </Panel>
          </div>
        </div>
      ) : null}
    </QueryBody>
  );
}

export function BotsFinancePage() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find(([k]) => k === params.get("tab"))?.[0] ?? "overview") as Tab;
  return (
    <div className="space-y-4">
      <PageHeader title="Tiền hai bot" subtitle="Cashbot và AI Store · xem số liệu, duyệt theo lô" />
      <nav className="flex gap-1 overflow-x-auto border-b border-slate-200 lg:flex-wrap" aria-label="Mục">
        {TABS.map(([k, l]) => (
          <button key={k} type="button" onClick={() => setParams({ tab: k })}
            className={cn("min-h-10 shrink-0 border-b-2 px-3 text-sm font-medium",
              tab === k ? "border-slate-900 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800")}>
            {l}
          </button>
        ))}
      </nav>
      {tab === "overview" ? <Overview /> : null}
      {tab === "review" ? <Review /> : null}
      {tab === "txns" ? <Transactions /> : null}
      {tab === "wallets" ? <Wallets /> : null}
      {tab === "payouts" ? <Payouts /> : null}
      {tab === "settlement" ? <SettlementView /> : null}
      {tab === "policy" ? <PolicyView /> : null}
      {tab === "support" ? <SupportView /> : null}
      {tab === "engage" ? <EngageView /> : null}
      {tab === "store" ? <StoreView /> : null}
    </div>
  );
}
