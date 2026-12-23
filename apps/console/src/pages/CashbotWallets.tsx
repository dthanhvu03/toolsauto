import { useCallback, useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Clock, Lock, QrCode, Send, X } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { agoIso, num, vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Copy } from "@/ui/Copy";
import { Drawer } from "@/ui/Drawer";
import { Field } from "@/ui/Field";
import { Pager } from "@/ui/Pager";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { Tile } from "@/ui/Tile";
import { say } from "@/ui/toast";

const API = "/bots/api";

type OpenPayout = {
  id: number; version: number; name: string; amount: number; status_label: string; created_at: string; bank: string; account_name: string;
  conditions: { code: string; label: string; ok: boolean }[]; verified: boolean; can_pay: boolean; can_reject: boolean;
};
type OpenPayouts = { locked: string[]; rows: OpenPayout[]; total: number };
type Transfer = { bank_name: string; account_no: string; account_name: string; amount: number; note: string | null; qr: boolean };
type Batch = {
  id: number; kind: string; kind_label: string; status: string; status_label: string; total: number; expires_at: string;
  items: { id: number; amount: number; label?: string }[];
  results: { id: number; amount: number; ok: boolean; note: string; label?: string }[];
};
type Payout = { id: number; name: string; amount: number; status: string; status_label: string; open: boolean; bank: string; created_at: string | null; decided_at: string | null };
type History = { rows: Payout[]; groups: { status: string; label: string; count: number; amount: number; open: boolean }[] };
type Wallet = {
  user_id: number; label: string; channel: string; last_active: string | null; orders: number; completed: number; cancelled: number;
  commission: number; cashback: number; wallet: number; requested: number; paid: number; open_tickets: number; blocked: boolean; segment: string; flags: string[];
};
type Wallets = { total: number; totals: { wallet: number; cashback: number; requested: number; paid: number }; page: number; rows: Wallet[] };
type WalletDetail = {
  customer: Wallet; bank: string | null; bank_state: string;
  entries: { order: string; item: string | null; commission: number; cashback: number; status: string; label: string; purchase_time: string | null; available_at: string | null }[];
  payouts: Payout[];
  timeline: { at: string | null; kind: string; text: string }[];
};

/** Mã máy chủ trả thô → chữ cho chủ bot. Mã lạ thì giữ nguyên chữ máy chủ gửi. */
const ENTRY: Record<string, string> = { pending: "Chờ sàn xác nhận đơn", holding: "Sàn đã trả, đang trong thời gian giữ", available: "Đã vào ví, rút được", cancelled: "Đã huỷ", canceled: "Đã huỷ" };
const BANK: Record<string, string> = { VERIFIED: "đã xác nhận đúng tên", UNVERIFIED: "chưa xác nhận tên", REJECTED: "bị từ chối" };

const LIVE = ["queued", "pending", "running"];
const MONEY_BATCH = ["pay", "reject"];

/* ───────────────────────── Yêu cầu rút ───────────────────────── */

function TransferBox({ p }: { p: OpenPayout }) {
  const q = useQuery({ queryKey: ["cashbot", "transfer", p.id, p.version], queryFn: () => get<Transfer>(`${API}/payouts/${p.id}/transfer`) });
  if (q.isPending) return <Loading rows={2} />;
  if (q.isError) return <Failed error={q.error} retry={() => q.refetch()} />;
  const t = q.data;
  const rows: [string, string, string?][] = [
    ["Ngân hàng", t.bank_name],
    ["Số tài khoản", t.account_no, "số tài khoản"],
    ["Tên người nhận", t.account_name],
    ["Số tiền", vnd(t.amount), "số tiền"],
    ["Nội dung", t.note ?? "—", t.note ? "nội dung chuyển khoản" : undefined],
  ];
  return (
    <div className="flex flex-wrap gap-5 rounded-xl bg-paper p-4">
      {t.qr ? <img src={`${API}/payouts/${p.id}/qr.png?v=${p.version}`} alt={`Mã VietQR chuyển ${vnd(t.amount)} cho ${t.account_name}`} width={184} height={184} className="h-[184px] w-[184px] rounded-xl border border-line bg-white p-1.5" /> : null}
      <div className="min-w-0 flex-1 basis-64">
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-1 text-[14.5px]">
          {rows.map(([k, v, copy]) => (
            <div key={k} className="contents">
              <dt className="text-muted">{k}</dt>
              <dd className="flex flex-wrap items-center gap-1 font-bold wrap-anywhere">
                <span className={copy ? "tnum" : undefined}>{v}</span>
                {copy ? <Copy value={k === "Số tiền" ? String(t.amount) : v} what={copy} /> : null}
              </dd>
            </div>
          ))}
        </dl>
        <p className="mt-2 text-[13.5px] text-muted">Quét mã bằng app ngân hàng, số tiền và nội dung đã điền sẵn. Xem tên người nhận app hiện ra có khớp không, chuyển xong thì nhập mã giao dịch ở ô bên dưới.</p>
      </div>
    </div>
  );
}

function BatchCard({ b }: { b: Batch }) {
  const live = LIVE.includes(b.status);
  return (
    <div className={cn("rounded-2xl border px-5 py-3.5", live ? "border-[#ecd58b] bg-warn-soft" : "border-line bg-card")} role="status">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {live ? <Clock size={18} className="text-warn" aria-hidden /> : null}
        <b>Lô #{b.id}</b>
        <span className="text-[14.5px]">{b.kind_label} · {b.items.length} yêu cầu · <b className="tnum">{vnd(b.total)}</b></span>
        <Badge tone={live ? "warn" : b.status === "done" ? "leaf" : "quiet"} className="ml-auto">{b.status_label}</Badge>
      </div>
      {b.status === "pending" ? <p className="mt-1.5 text-[14.5px] text-warn">Cashbot đã nhắn anh trên Telegram. Mở chat riêng với Cashbot và bấm <b>Duyệt cả lô</b> thì bot mới ghi sổ và báo khách. Hết hạn lúc {whenIso(b.expires_at)}.</p> : null}
      {b.results.length ? (
        <ul className="mt-2 space-y-0.5 text-[14px]">
          {b.results.map((r) => (
            <li key={r.id} className={cn("flex items-start gap-1.5", r.ok ? "text-leaf-deep" : "text-danger")}>
              {r.ok ? <CircleCheck size={15} className="mt-0.5 shrink-0" aria-hidden /> : <CircleAlert size={15} className="mt-0.5 shrink-0" aria-hidden />}
              <span className="wrap-anywhere">{r.ok ? "Xong" : "Chưa được"} · yêu cầu #{r.id} · {vnd(r.amount)} · {r.note}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function Requests() {
  const qc = useQueryClient();
  const open = useQuery({ queryKey: ["cashbot", "open"], queryFn: () => get<OpenPayouts>(`${API}/payouts/open`), refetchInterval: 60_000 });
  const batches = useQuery({ queryKey: ["cashbot", "batches"], queryFn: () => get<{ rows: Batch[] }>(`${API}/batches`) });
  const history = useQuery({ queryKey: ["cashbot", "history"], queryFn: () => get<History>(`${API}/payouts`) });
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [refs, setRefs] = useState<Record<number, string>>({});
  const [verify, setVerify] = useState<Record<number, boolean>>({});
  const [shown, setShown] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [active, setActive] = useState<number | null>(null);
  const [group, setGroup] = useState("");

  const watch = useQuery({
    queryKey: ["cashbot", "batch", active],
    queryFn: () => get<Batch>(`${API}/batches/${active}`),
    enabled: active != null,
    refetchInterval: (q) => (q.state.data && !LIVE.includes(q.state.data.status) ? false : 3000),
  });
  const settled = watch.data && !LIVE.includes(watch.data.status) ? watch.data.id : null;
  useEffect(() => {
    if (settled != null) qc.invalidateQueries({ queryKey: ["cashbot"] });
  }, [settled, qc]);

  const rows = open.data?.rows ?? [];
  const locked = open.data?.locked ?? [];
  // Yêu cầu đã nằm trong một lô đang chờ bấm trên Telegram thì khoá lại, tránh gửi trùng.
  const waiting = new Map<number, number>();
  for (const b of [...(batches.data?.rows ?? []), ...(watch.data ? [watch.data] : [])]) {
    if (LIVE.includes(b.status) && MONEY_BATCH.includes(b.kind)) for (const i of b.items) waiting.set(i.id, b.id);
  }
  const chosen = rows.filter((p) => picked.has(p.id) && !waiting.has(p.id));
  const total = chosen.reduce((n, p) => n + p.amount, 0);
  const problems = chosen.flatMap((p) => [
    !p.can_pay ? `#${p.id} chưa đủ điều kiện chuyển` : "",
    p.can_pay && (refs[p.id] ?? "").trim().length < 4 ? `#${p.id} thiếu mã giao dịch` : "",
    p.can_pay && !p.verified && !verify[p.id] ? `#${p.id} chưa xác nhận tên người nhận` : "",
  ]).filter(Boolean);

  const submit = useMutation({
    mutationFn: (body: { kind: "pay" | "reject"; items: object[] }) => send<{ id: number; items: number; total: number }>(`${API}/batches`, "POST", body),
    onSuccess: (r) => {
      setActive(r.id);
      setPicked(new Set());
      setRejecting(false);
      setReason("");
      say.ok(`Đã tạo lô #${r.id}. Mở Telegram bấm duyệt để hoàn tất.`);
      qc.invalidateQueries({ queryKey: ["cashbot", "batches"] });
    },
    onError: say.fail,
  });
  const toggle = (id: number, on: boolean) => setPicked((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
  const past = (batches.data?.rows ?? []).filter((b) => b.id !== active && MONEY_BATCH.includes(b.kind)).slice(0, 5);
  const shownHistory = (history.data?.rows ?? []).filter((r) => !group || r.status === group);

  return (
    <>
      <p className="rounded-2xl bg-water-soft px-5 py-3.5 text-[14.5px] text-navy">
        <b>Cách làm:</b> chuyển khoản cho khách bằng mã QR → nhập mã giao dịch → tick chọn các yêu cầu → gửi một lần. Cashbot nhắn anh <b>một</b> tin Telegram cho cả lô; anh bấm duyệt ở đó thì bot mới ghi «đã trả» và báo khách.
      </p>

      {locked.length ? (
        <div className="flex items-start gap-3 rounded-2xl bg-danger-soft px-5 py-3.5 text-danger" role="alert">
          <Lock size={19} className="mt-0.5 shrink-0" aria-hidden />
          <div>
            <p className="font-extrabold">Khoá tài chính chưa mở nên chưa hiện số tài khoản và mã QR</p>
            <ul className="mt-1 list-disc pl-5 text-[14.5px]">{locked.map((r) => <li key={r}>{r}</li>)}</ul>
          </div>
        </div>
      ) : null}

      {active != null && watch.data ? <BatchCard b={watch.data} /> : null}

      <Card>
        <CardHead title="Yêu cầu đang chờ chuyển" hint={open.data ? (rows.length ? `${num(rows.length)} yêu cầu, tổng ${vnd(open.data.total)}.` : undefined) : undefined} />
        {open.isPending ? (
          <Loading rows={3} />
        ) : open.isError ? (
          <Failed error={open.error} retry={() => open.refetch()} />
        ) : rows.length === 0 ? (
          <Empty title="Không có ai đang chờ rút tiền">Khi khách bấm rút trong bot, yêu cầu sẽ hiện ở đây.</Empty>
        ) : (
          <ul>
            {rows.map((p) => {
              const inBatch = waiting.get(p.id);
              const selectable = (p.can_pay || p.can_reject) && inBatch == null;
              return (
                <li key={p.id} className={cn("space-y-3 border-t border-line px-5 py-4 first:border-t-0", picked.has(p.id) && "bg-leaf-soft/40")}>
                  <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
                    <Tick checked={picked.has(p.id)} disabled={!selectable} onChange={(on) => toggle(p.id, on)} label={`Chọn yêu cầu #${p.id} của ${p.name}`} className="!min-h-0 pt-0.5" />
                    <div className="min-w-0 flex-1">
                      <p className="text-[16px] font-extrabold">{p.name} rút <span className="tnum">{vnd(p.amount)}</span></p>
                      <p className="text-[13.5px] text-muted">Yêu cầu #{p.id} · {p.bank} · {p.account_name} · gửi {whenIso(p.created_at)} · {p.status_label}</p>
                      {inBatch != null ? <p className="mt-1 text-[14px] font-bold text-warn">Đang nằm trong lô #{inBatch}, chờ anh bấm duyệt trên Telegram.</p> : null}
                    </div>
                    {p.can_pay && !locked.length ? (
                      <Button tone="soft" size="sm" onClick={() => setShown(shown === p.id ? null : p.id)} aria-expanded={shown === p.id}>
                        <QrCode size={16} aria-hidden /> {shown === p.id ? "Ẩn thông tin chuyển" : "Xem mã QR để chuyển"}
                      </Button>
                    ) : null}
                  </div>
                  <ul className="flex flex-wrap gap-1.5">
                    {p.conditions.map((c) => (
                      <li key={c.code}><Badge tone={c.ok ? "leaf" : "danger"}>{c.ok ? "Đạt" : "Chưa đạt"}: {c.label}</Badge></li>
                    ))}
                  </ul>
                  {shown === p.id ? <TransferBox p={p} /> : null}
                  {p.can_pay ? (
                    <div className="grid gap-x-5 gap-y-2 md:grid-cols-[minmax(0,340px)_minmax(0,1fr)] md:items-end">
                      <Field label="Mã giao dịch ngân hàng trả về" placeholder="Ví dụ: FT26121012345" value={refs[p.id] ?? ""} onChange={(e) => setRefs({ ...refs, [p.id]: e.target.value })} autoComplete="off" className="font-mono" />
                      {p.verified ? (
                        <p className="flex min-h-11 items-center gap-1.5 text-[14px] font-semibold text-leaf-deep"><CircleCheck size={16} aria-hidden /> Tài khoản này đã xác nhận tên từ lần trước</p>
                      ) : (
                        <Tick checked={Boolean(verify[p.id])} onChange={(on) => setVerify({ ...verify, [p.id]: on })}>App ngân hàng hiện đúng tên {p.account_name}</Tick>
                      )}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {past.length ? (
        <div className="space-y-2.5">
          <h2 className="text-[17px]">Các lô gần đây</h2>
          {past.map((b) => <BatchCard key={b.id} b={b} />)}
        </div>
      ) : null}

      <Card>
        <CardHead title="Lịch sử rút tiền" hint="Mọi yêu cầu từ trước tới nay." />
        {history.isPending ? (
          <Loading rows={4} />
        ) : history.isError ? (
          <Failed error={history.error} retry={() => history.refetch()} />
        ) : history.data.rows.length === 0 ? (
          <Empty title="Chưa có ai rút tiền" />
        ) : (
          <>
            <div className="border-b border-line px-5 py-3.5">
              <Segments label="Lọc theo tình trạng" value={group} onChange={setGroup} items={[{ value: "", label: "Tất cả", count: history.data.rows.length }, ...history.data.groups.map((g) => ({ value: g.status, label: g.label, count: g.count }))]} />
              {group ? <p className="mt-2 text-[14px] text-muted">Tổng nhóm này: <b className="tnum text-ink">{vnd(history.data.groups.find((g) => g.status === group)?.amount)}</b></p> : null}
            </div>
            <ul>
              {shownHistory.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-5 py-3 first:border-t-0">
                  <div className="min-w-0 flex-1 basis-56">
                    <p className="font-extrabold">{p.name}</p>
                    <p className="text-[13.5px] text-muted">Yêu cầu #{p.id} · {p.bank} · gửi {whenIso(p.created_at)}{p.decided_at ? ` · xử lý ${whenIso(p.decided_at)}` : ""}</p>
                  </div>
                  <Badge tone={p.open ? "warn" : p.status === "paid" ? "leaf" : "quiet"}>{p.status_label}</Badge>
                  <b className="tnum w-28 text-right text-[16px]">{vnd(p.amount)}</b>
                </li>
              ))}
            </ul>
          </>
        )}
      </Card>

      {chosen.length ? (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-navy-2 bg-navy px-4 py-3 text-white lg:left-[272px]" role="region" aria-label="Yêu cầu đã chọn">
          <div className="mx-auto max-w-[1180px] space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="font-bold">Đã chọn {chosen.length} yêu cầu · <span className="tnum">{vnd(total)}</span></p>
              <div className="flex flex-wrap gap-2">
                <Button tone="ghost" className="!text-[#d6ebe2] hover:!bg-navy-2" onClick={() => { setPicked(new Set()); setRejecting(false); }}>Bỏ chọn</Button>
                <Button tone="ghost" className="!text-[#ffc9cc] hover:!bg-navy-2" disabled={submit.isPending} onClick={() => setRejecting(!rejecting)} aria-expanded={rejecting}>
                  <X size={17} aria-hidden /> Từ chối
                </Button>
                <Button busy={submit.isPending} disabled={problems.length > 0} onClick={() => submit.mutate({ kind: "pay", items: chosen.map((p) => ({ id: p.id, version: p.version, ref: (refs[p.id] ?? "").trim(), verify: !p.verified && Boolean(verify[p.id]) })) })}>
                  <Send size={17} aria-hidden /> Báo «đã chuyển», gửi duyệt qua Telegram
                </Button>
              </div>
            </div>
            {problems.length && !rejecting ? <p className="text-[13.5px] text-[#ffe08a]">Chưa gửi «đã chuyển» được: {problems.join(" · ")}.</p> : null}
            {rejecting ? (
              <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
                <Field label="Lý do từ chối (khách sẽ đọc được). Tiền trở lại ví khách." hideLabel placeholder="Lý do từ chối, khách sẽ đọc được. Tiền trở lại ví khách." value={reason} onChange={(e) => setReason(e.target.value)} />
                <Button tone="danger" busy={submit.isPending} disabled={reason.trim().length < 3 || chosen.some((p) => !p.can_reject)} onClick={() => submit.mutate({ kind: "reject", items: chosen.map((p) => ({ id: p.id, version: p.version, reason: reason.trim() })) })}>
                  Gửi từ chối qua Telegram
                </Button>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
      {chosen.length ? <div className="h-28" aria-hidden /> : null}
    </>
  );
}

/* ───────────────────────── Ví khách ───────────────────────── */

const SORTS = [
  { value: "wallet", label: "Ví nhiều tiền nhất" },
  { value: "cashback", label: "Được hoàn nhiều nhất" },
  { value: "paid", label: "Đã rút nhiều nhất" },
  { value: "orders", label: "Nhiều đơn nhất" },
  { value: "recent", label: "Mới dùng gần đây" },
];
const PER_PAGE = 50;

function WalletDrawer({ id, onClose }: { id: number | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["cashbot", "wallet", id], queryFn: () => get<WalletDetail>(`${API}/wallets/${id}`), enabled: id != null });
  const d = q.data;
  return (
    <Drawer open={id != null} onClose={onClose} title={d ? d.customer.label : "Ví khách"}>
      {q.isPending ? (
        <Loading rows={5} />
      ) : q.isError ? (
        <Failed error={q.error} retry={() => q.refetch()} />
      ) : d ? (
        <>
          <div className="grid grid-cols-2 gap-3">
            <Tile label="Trong ví" value={vnd(d.customer.wallet)} />
            <Tile label="Đang chờ chuyển" value={vnd(d.customer.requested)} />
            <Tile label="Tổng được hoàn" value={vnd(d.customer.cashback)} />
            <Tile label="Đã rút" value={vnd(d.customer.paid)} />
          </div>
          <p className="text-[14.5px]">
            <b>Tài khoản nhận tiền:</b> {d.bank ?? "khách chưa khai"}{d.bank && d.bank_state ? ` (${BANK[d.bank_state] ?? d.bank_state})` : ""}
          </p>
          <section>
            <h3 className="mb-2 text-[15.5px]">Tiền hoàn theo từng đơn</h3>
            {d.entries.length === 0 ? <p className="text-[14.5px] text-muted">Chưa có đơn nào được hoàn.</p> : (
              <ul className="overflow-hidden rounded-xl border border-line bg-card">
                {d.entries.map((e, i) => (
                  <li key={`${e.order}-${i}`} className="flex items-start justify-between gap-3 border-t border-line px-3.5 py-2.5 first:border-t-0">
                    <div className="min-w-0">
                      <p className="truncate text-[14.5px] font-bold">{e.item || `Đơn ${e.order}`}</p>
                      <p className="text-[13px] text-muted">{ENTRY[(e.status || "").toLowerCase()] ?? e.label} · mua {whenIso(e.purchase_time)}{e.available_at ? ` · rút được từ ${whenIso(e.available_at)}` : ""}</p>
                    </div>
                    <b className="tnum shrink-0 text-[15px]">{vnd(e.cashback)}</b>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section>
            <h3 className="mb-2 text-[15.5px]">Các lần rút</h3>
            {d.payouts.length === 0 ? <p className="text-[14.5px] text-muted">Khách chưa rút lần nào.</p> : (
              <ul className="overflow-hidden rounded-xl border border-line bg-card">
                {d.payouts.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-3 border-t border-line px-3.5 py-2.5 first:border-t-0">
                    <div className="min-w-0">
                      <p className="text-[14.5px] font-bold">{p.status_label}</p>
                      <p className="text-[13px] text-muted">Yêu cầu #{p.id} · {p.bank} · {whenIso(p.created_at)}</p>
                    </div>
                    <b className="tnum shrink-0 text-[15px]">{vnd(p.amount)}</b>
                  </li>
                ))}
              </ul>
            )}
          </section>
          {d.timeline.length ? (
            <section>
              <h3 className="mb-2 text-[15.5px]">Diễn biến</h3>
              <ol className="space-y-2 border-l-2 border-line pl-4">
                {d.timeline.map((t, i) => (
                  <li key={i} className="text-[14.5px]">
                    <span className="block text-[13px] text-muted">{whenIso(t.at)}</span>
                    <span className="wrap-anywhere">{t.text}</span>
                  </li>
                ))}
              </ol>
            </section>
          ) : null}
        </>
      ) : null}
    </Drawer>
  );
}

function WalletList() {
  const f = useFilters();
  const text = f.get("tim");
  const sort = f.get("xep") || "wallet";
  const all = f.get("tatca") === "1";
  const [openId, setOpenId] = useState<number | null>(null);
  const q = useQuery({
    queryKey: ["cashbot", "wallets", text, sort, all, f.page],
    queryFn: () => get<Wallets>(`${API}/wallets?${new URLSearchParams({ q: text, sort, only_money: String(!all), page: String(f.page), per_page: String(PER_PAGE) })}`),
    placeholderData: keepPreviousData,
  });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  const d = q.data;

  return (
    <>
      {d ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Tile label="Đang nằm trong ví khách" value={vnd(d.totals.wallet)} note="Khách rút được ngay" />
          <Tile label="Khách đã yêu cầu rút" value={vnd(d.totals.requested)} note="Chờ anh chuyển" />
          <Tile label="Đã chuyển cho khách" value={vnd(d.totals.paid)} />
          <Tile label="Tổng tiền hoàn đã ghi" value={vnd(d.totals.cashback)} note={`${num(d.total)} khách${text ? " khớp chữ tìm" : ""}`} />
        </div>
      ) : null}
      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line px-5 py-4">
          <div className="flex flex-wrap items-end gap-3">
            <Pick label="Sắp xếp" hideLabel options={SORTS} value={sort} onChange={(v) => v && f.set({ xep: v === "wallet" ? null : v })} className="w-60" />
            <Tick checked={all} onChange={(on) => f.set({ tatca: on ? "1" : null })}>Hiện cả khách chưa có tiền</Tick>
          </div>
          <SearchBox label="Tìm khách" placeholder="Tìm theo tên hoặc mã khách" value={text} onSearch={onSearch} />
        </div>
        {q.isPending ? (
          <Loading rows={8} />
        ) : q.isError ? (
          <Failed error={q.error} retry={() => q.refetch()} />
        ) : d!.rows.length === 0 ? (
          <Empty title="Không có khách nào khớp">Thử đổi chữ tìm, hoặc tick «Hiện cả khách chưa có tiền».</Empty>
        ) : (
          <>
            <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
              {d!.rows.map((w) => (
                <li key={w.user_id} className="border-t border-line first:border-t-0">
                  <button type="button" onClick={() => setOpenId(w.user_id)} className="grid w-full gap-x-5 gap-y-1 px-5 py-3.5 text-left hover:bg-paper md:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,0.6fr))] md:items-center">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-[15.5px] font-extrabold">{w.label}</span>
                        <Badge tone="water">{w.channel}</Badge>
                        {w.blocked ? <Badge tone="danger">Đã chặn bot</Badge> : null}
                        {w.open_tickets ? <Badge tone="warn">{w.open_tickets} yêu cầu hỗ trợ</Badge> : null}
                        {w.flags.filter((flag) => !(w.blocked && flag.toLowerCase().includes("chặn"))).map((flag) => <Badge key={flag} tone="warn">{flag}</Badge>)}
                      </div>
                      <p className="mt-0.5 text-[13.5px] text-muted">{num(w.completed)} đơn xong / {num(w.orders)} đơn{w.cancelled ? ` · ${num(w.cancelled)} huỷ` : ""} · dùng gần nhất {agoIso(w.last_active)}</p>
                    </div>
                    {[["Trong ví", w.wallet], ["Chờ chuyển", w.requested], ["Đã rút", w.paid]].map(([k, v]) => (
                      <p key={k as string} className="flex items-baseline justify-between gap-2 text-[14px] md:block md:text-right">
                        <span className="text-muted md:block md:text-[12.5px]">{k}</span>
                        <b className="tnum text-[15.5px]">{vnd(v as number)}</b>
                      </p>
                    ))}
                  </button>
                </li>
              ))}
            </ul>
            <Pager total={d!.total} pageSize={PER_PAGE} page={f.page} onPage={(p) => f.set({ trang: p })} unit="khách" />
          </>
        )}
      </Card>
      <WalletDrawer id={openId} onClose={() => setOpenId(null)} />
    </>
  );
}

export function CashbotWallets() {
  const f = useFilters();
  const view = f.get("xem") === "vi" ? "vi" : "rut";
  const open = useQuery({ queryKey: ["cashbot", "open"], queryFn: () => get<OpenPayouts>(`${API}/payouts/open`) });
  return (
    <Page
      title="Ví khách & rút tiền"
      about="Tiền hoàn đang nằm trong ví từng khách, và các yêu cầu rút đang chờ anh chuyển khoản."
      action={
        <Segments
          label="Chọn phần xem"
          value={view}
          onChange={(v) => f.set({ xem: v === "vi" ? "vi" : null, tim: null, xep: null, tatca: null })}
          items={[{ value: "rut", label: "Yêu cầu rút", count: open.data?.rows.length }, { value: "vi", label: "Ví từng khách" }]}
        />
      }
    >
      {view === "vi" ? <WalletList /> : <Requests />}
    </Page>
  );
}
