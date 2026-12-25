import { useCallback, useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search, Send, X } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { agoIso, num, vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { BATCH_LIVE, BatchCard, type Batch } from "@/ui/BatchCard";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Drawer } from "@/ui/Drawer";
import { Field } from "@/ui/Field";
import { Pager } from "@/ui/Pager";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { Tile } from "@/ui/Tile";
import { say } from "@/ui/toast";

const API = "/bots/api/store";
const PAGE = 15;
const MAX_ADJUST = 10_000_000;
type Pending = { id: number; code: string; amount: number; user_id: number; user: string; created_at: string; product_id: number | null; quantity: number | null };
type Money = { topups: Pending[]; batches: Batch[] };
type Topup = { id: number; user_id: number; amount: number; credited: number | null; status: string; created_at: string; resolved_at: string | null };
type Detail = { stats: Record<string, number>; topups: Topup[] };
type Customer = { user_id: number; label: string; balance: number };
type Wallet = Customer & { name: string; topup: number; spent: number; adjusted: number; last_move: string | null; last_seen: string | null; blocked: boolean; ctv: boolean; admin: boolean };
type WalletDetail = { customer: Wallet; moves: { id: number; delta: number; after: number; kind: string; note: string; at: string | null }[] };
type Adjust = { user_id: number; label: string; delta: number; note: string };
type Change = { type: "topup" | "topup_cancel"; id: number } | { type: "adjust"; user_id: number; delta: number; note: string };

const TOPUP: Record<string, { label: string; tone: Tone }> = {
  paid: { label: "Đã cộng ví", tone: "leaf" }, pending: { label: "Đang chờ tiền về", tone: "warn" },
  cancelled: { label: "Đã huỷ, không cộng", tone: "quiet" }, expired: { label: "Hết hạn", tone: "quiet" },
};

const MOVE: Record<string, string> = { topup: "Nạp ví", order: "Mua hàng", refund: "Hoàn tiền", adjust: "Anh chỉnh ví" };

function WalletDrawer({ id, onClose }: { id: number | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["store", "wallet", id], queryFn: () => get<WalletDetail>(`${API}/wallets/${id}`), enabled: id != null });
  const d = q.data;
  return (
    <Drawer open={id != null} onClose={onClose} title={d ? d.customer.label : "Ví khách"}>
      {q.isPending ? <Loading rows={5} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : d ? (
        <>
          <div className="grid grid-cols-2 gap-3">
            <Tile label="Còn trong ví" value={vnd(d.customer.balance)} />
            <Tile label="Tổng đã nạp" value={vnd(d.customer.topup)} />
            <Tile label="Đã mua hàng" value={vnd(d.customer.spent)} note="Đã trừ tiền hoàn" />
            <Tile label="Anh cộng, trừ tay" value={vnd(d.customer.adjusted)} />
          </div>
          <p className="text-[14.5px] wrap-anywhere">{d.customer.name ? `${d.customer.name} · ` : ""}ID Telegram <b className="tnum">{d.customer.user_id}</b> · mở bot gần nhất {agoIso(d.customer.last_seen)}</p>
          <section>
            <h3 className="mb-2 text-[15.5px]">Tiền vào, ra ví</h3>
            {d.moves.length === 0 ? <p className="text-[14.5px] text-muted">Ví này chưa có giao dịch nào.</p> : (
              <ul className="overflow-hidden rounded-xl border border-line bg-card">
                {d.moves.map((m) => (
                  <li key={m.id} className="flex items-start justify-between gap-3 border-t border-line px-3.5 py-2.5 first:border-t-0">
                    <div className="min-w-0">
                      <p className="text-[14.5px] font-bold wrap-anywhere">{MOVE[m.kind] ?? m.kind}{m.note ? <span className="font-normal"> · {m.note}</span> : null}</p>
                      <p className="tnum text-[13px] text-muted">{whenIso(m.at)}</p>
                    </div>
                    <p className="tnum shrink-0 text-right text-[15px] font-bold">
                      <span className={m.delta > 0 ? "text-leaf-deep" : undefined}>{m.delta > 0 ? "+" : "−"}{vnd(Math.abs(m.delta))}</span>
                      <span className="block text-[12.5px] font-normal text-muted">còn {vnd(m.after)}</span>
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      ) : null}
    </Drawer>
  );
}

/** Ai đang giữ tiền trong ví. Số khách ít nên tải hết một lần, lọc ngay trên máy. */
function Holders() {
  const [text, setText] = useState("");
  const [all, setAll] = useState(false);
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["store", "wallets"], queryFn: () => get<{ rows: Wallet[] }>(`${API}/wallets`) });
  const onSearch = useCallback((v: string) => { setText(v); setPage(1); }, []);
  const wallets = q.data?.rows ?? [];
  const customers = wallets.filter((w) => !w.admin);
  const total = customers.reduce((n, w) => n + w.balance, 0);
  const own = wallets.filter((w) => w.admin).reduce((n, w) => n + w.balance, 0);
  const word = text.toLowerCase().replace(/^@/, "");
  // Đang tìm thì tìm trong mọi khách, kể cả ví đã hết tiền.
  const rows = customers.filter((w) => (word ? `${w.label} ${w.name} ${w.user_id}`.toLowerCase().includes(word) : all || w.balance > 0));
  return (
    <Card>
      <CardHead title="Ai đang giữ tiền trong ví" hint={q.data ? `${num(customers.filter((w) => w.balance > 0).length)} khách còn tiền, tổng ${vnd(total)}.${own ? ` Ví của anh (admin) có ${vnd(own)}, không tính vào đây.` : ""}` : undefined} />
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3">
        <Tick checked={all} onChange={(on) => { setAll(on); setPage(1); }}>Hiện cả ví đã hết tiền</Tick>
        <SearchBox label="Tìm ví khách" placeholder="Tìm @username, tên hoặc ID" value={text} onSearch={onSearch} />
      </div>
      {q.isPending ? <Loading rows={5} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : rows.length === 0 ? <Empty title={text ? "Không có khách nào khớp" : "Không khách nào còn tiền trong ví"} /> : (
        <>
          <ul>
            {rows.slice((page - 1) * PAGE, page * PAGE).map((w) => (
              <li key={w.user_id} className="border-t border-line first:border-t-0">
                <button type="button" onClick={() => setOpenId(w.user_id)} className="flex w-full items-center justify-between gap-4 px-5 py-3.5 text-left hover:bg-paper">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-[15.5px] font-extrabold">{w.label}</span>
                      {w.ctv ? <Badge tone="water">Cộng tác viên</Badge> : null}
                      {w.blocked ? <Badge tone="danger">Đã chặn bot</Badge> : null}
                    </div>
                    <p className="tnum mt-0.5 text-[13.5px] text-muted">
                      {w.label.startsWith("@") ? "" : `ID ${w.user_id} · `}Đã nạp {vnd(w.topup)} · đã mua {vnd(w.spent)}{w.last_move ? ` · tiền vào, ra gần nhất ${agoIso(w.last_move)}` : ""}
                    </p>
                  </div>
                  <p className="tnum shrink-0 text-right text-[17px] font-extrabold">
                    {vnd(w.balance)}
                    {total > 0 && w.balance > 0 ? <span className="block text-[12.5px] font-normal text-muted">{w.balance / total < 0.01 ? "dưới 1" : num(Math.round((w.balance / total) * 100))}% tổng</span> : null}
                  </p>
                </button>
              </li>
            ))}
          </ul>
          <Pager total={rows.length} pageSize={PAGE} page={page} onPage={setPage} unit="khách" />
        </>
      )}
      <WalletDrawer id={openId} onClose={() => setOpenId(null)} />
    </Card>
  );
}

function AdjustForm({ onAdd, disabled }: { onAdd: (a: Adjust) => void; disabled: boolean }) {
  const [ref, setRef] = useState("");
  const [who, setWho] = useState<Customer | null>(null);
  const [dir, setDir] = useState("plus");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const find = useMutation({
    // Tìm khách là lệnh đọc (GET), chỉ chạy khi anh bấm.
    mutationFn: () => get<Customer>(`${API}/customer?q=${encodeURIComponent(ref.trim())}`),
    onSuccess: setWho,
    onError: (e) => { setWho(null); say.fail(e); },
  });
  const value = /^\d+$/.test(amount.replace(/\./g, "")) ? Number(amount.replace(/\./g, "")) : 0;
  const reason = note.trim().replace(/\s+/g, " ");
  const problem = !who ? "" : value < 1 || value > MAX_ADJUST ? `Số tiền từ 1đ đến ${vnd(MAX_ADJUST)}.` : dir === "minus" && value > who.balance ? `Ví chỉ còn ${vnd(who.balance)}, không trừ được ${vnd(value)}.` : reason.length < 3 ? "Ghi lý do ít nhất 3 ký tự (khách sẽ thấy)." : "";
  return (
    <div className="grid gap-4 px-5 pb-5 pt-4">
      <form className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-3 sm:max-w-xl" onSubmit={(e) => { e.preventDefault(); if (ref.trim()) find.mutate(); }}>
        <Field label="Khách nào (gõ @username hoặc ID Telegram)" value={ref} onChange={(e) => { setRef(e.target.value); setWho(null); }} disabled={disabled} />
        <Button type="submit" tone="soft" busy={find.isPending} disabled={disabled || !ref.trim()}><Search size={17} aria-hidden /> Tìm khách</Button>
      </form>
      {who ? (
        <>
          <p className="rounded-xl bg-paper px-4 py-3 text-[14.5px]">
            <b>{who.label}</b> · ID {who.user_id} · ví đang có <b className="tnum">{vnd(who.balance)}</b>
            {value > 0 && !problem ? <> · sau khi duyệt còn <b className="tnum">{vnd(who.balance + (dir === "plus" ? value : -value))}</b></> : null}
          </p>
          <div className="grid items-end gap-3 lg:grid-cols-[auto_12rem_minmax(0,1fr)_auto]">
            <Segments label="Cộng hay trừ" value={dir} onChange={(v) => setDir(v || "plus")} items={[{ value: "plus", label: "Cộng vào ví" }, { value: "minus", label: "Trừ khỏi ví" }]} />
            <Field label="Số tiền (đồng)" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value)} className="tnum font-bold" />
            <Field label="Lý do (khách sẽ thấy)" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} />
            <Button tone="soft" disabled={disabled || !!problem || value < 1} onClick={() => { onAdd({ user_id: who.user_id, label: who.label, delta: dir === "plus" ? value : -value, note: reason }); setAmount(""); setNote(""); setWho(null); setRef(""); }}>
              <Plus size={17} aria-hidden /> Thêm vào lô
            </Button>
          </div>
          {problem && (amount || note) ? <p className="text-[14px] font-semibold text-danger" role="alert">{problem}</p> : null}
        </>
      ) : null}
    </div>
  );
}

function History() {
  const f = useFilters();
  const only = f.get("loc");
  const q = useQuery({ queryKey: ["store", "detail"], queryFn: () => get<Detail>("/bots/api/store") });
  const all = q.data?.topups ?? [];
  const count = (s: string) => all.filter((t) => t.status === s).length;
  const rows = only ? all.filter((t) => t.status === only) : all;
  return (
    <Card>
      <CardHead title="Mã nạp gần đây" hint="100 mã mới nhất. Mã đã huỷ thì không cộng tiền vào ví." />
      {q.isPending ? <Loading rows={5} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : all.length === 0 ? <Empty title="Chưa có mã nạp nào" /> : (
        <>
          <div className="px-5 py-3">
            <Segments label="Lọc mã nạp" value={only} onChange={(v) => f.set({ loc: v || null })} items={[{ value: "", label: "Tất cả", count: all.length }, ...Object.entries(TOPUP).filter(([s]) => count(s)).map(([s, v]) => ({ value: s, label: v.label, count: count(s) }))]} />
          </div>
          <ul>
            {rows.slice((f.page - 1) * PAGE, f.page * PAGE).map((t) => {
              const st = TOPUP[t.status] ?? { label: t.status, tone: "quiet" as Tone };
              return (
                <li key={t.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 border-t border-line px-5 py-3 text-[14.5px]">
                  <div className="min-w-0">
                    <p className="tnum font-bold">Mã nạp #{t.id} · khách {t.user_id}</p>
                    <p className="tnum text-[13.5px] text-muted">Tạo {whenIso(t.created_at)}{t.resolved_at ? ` · xong ${whenIso(t.resolved_at)}` : ""}</p>
                  </div>
                  <div className="flex items-center gap-3">
                    <Badge tone={st.tone}>{st.label}</Badge>
                    <p className="tnum w-28 text-right font-extrabold">
                      {vnd(t.amount)}
                      {t.status === "paid" && t.credited != null && t.credited !== t.amount ? <span className="block text-[12.5px] font-normal text-muted">cộng ví {vnd(t.credited)}</span> : null}
                    </p>
                  </div>
                </li>
              );
            })}
          </ul>
          <Pager total={rows.length} pageSize={PAGE} page={f.page} onPage={(p) => f.set({ trang: p })} unit="mã" />
        </>
      )}
    </Card>
  );
}

export function StoreWallets() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["store", "money"], queryFn: () => get<Money>(`${API}/money`) });
  const stats = useQuery({ queryKey: ["store", "detail"], queryFn: () => get<Detail>("/bots/api/store") }).data?.stats;
  const [picks, setPicks] = useState<Record<number, string>>({});
  const [adjusts, setAdjusts] = useState<Adjust[]>([]);
  const [active, setActive] = useState<number | null>(null);

  const watch = useQuery({
    queryKey: ["store", "batch", active],
    queryFn: () => get<Batch>(`${API}/batch/${active}`),
    enabled: active != null,
    refetchInterval: (s) => (s.state.data && !BATCH_LIVE.includes(s.state.data.status) ? false : 3000),
  });
  const settled = watch.data && !BATCH_LIVE.includes(watch.data.status) ? watch.data.id : null;
  useEffect(() => {
    if (settled != null) qc.invalidateQueries({ queryKey: ["store"] });
  }, [settled, qc]);

  const d = q.data;
  const pending = d?.topups ?? [];
  const waiting = (watch.data ? BATCH_LIVE.includes(watch.data.status) : false) || (d?.batches ?? []).some((b) => BATCH_LIVE.includes(b.status));
  const changes: Change[] = [
    ...pending.filter((t) => picks[t.id]).map((t) => ({ type: picks[t.id] as "topup" | "topup_cancel", id: t.id })),
    ...adjusts.map((a) => ({ type: "adjust" as const, user_id: a.user_id, delta: a.delta, note: a.note })),
  ];
  const submit = useMutation({
    mutationFn: () => send<{ id: number }>(`${API}/batch`, "POST", { changes }),
    onSuccess: (r) => {
      setActive(r.id); setPicks({}); setAdjusts([]);
      say.ok(`Đã tạo lô #${r.id}. Mở Telegram bấm duyệt thì bot mới đổi ví.`);
      qc.invalidateQueries({ queryKey: ["store", "money"] });
    },
    onError: say.fail,
  });
  const older = (d?.batches ?? []).filter((b) => b.id !== active).slice(0, 5);

  return (
    <Page title="Nạp ví & chỉnh ví" about="Tiền khách nạp vào ví AI Store và các lần anh cộng, trừ ví bằng tay. Việc nào đổi số dư ví cũng gom thành một lô, anh bấm duyệt trên Telegram thì bot mới làm.">
      {q.isPending ? (
        <Card><Loading rows={6} /></Card>
      ) : q.isError || !d ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Tile label="Mã nạp đang chờ tiền về" value={num(pending.length)} note={pending.length ? `Tổng ${vnd(pending.reduce((n, t) => n + t.amount, 0))}` : "Không có mã nào chờ"} />
            <Tile label="Khách nạp hôm nay" value={stats ? vnd(stats.topup_today) : "…"} />
            <Tile label="Khách nạp 7 ngày qua" value={stats ? vnd(stats.topup_7d) : "…"} />
            <Tile label="Số dư ví của mọi khách" value={stats ? vnd(stats.balances) : "…"} note="Tiền của khách, anh đang giữ hộ" />
          </div>

          <Holders />

          {active != null && watch.data ? <BatchCard b={watch.data} bot="AI Store" /> : null}
          {waiting ? <p className="rounded-xl bg-warn-soft px-4 py-3 text-[14.5px] font-semibold text-warn">Đang có một lô chờ anh bấm trên Telegram. Xử lý xong lô đó rồi mới gửi lô mới được.</p> : null}

          <Card>
            <CardHead title="Mã nạp đang chờ tiền về" hint="Bình thường ngân hàng báo tiền về là bot tự cộng ví. Chỉ xác nhận tay khi anh thấy tiền đã vào tài khoản mà bot chưa cộng." />
            {pending.length === 0 ? <Empty title="Không có mã nạp nào đang chờ" /> : (
              <ul>
                {pending.map((t) => (
                  <li key={t.id} className={cn("flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-line px-5 py-3.5 first:border-t-0", picks[t.id] && "bg-leaf-soft/40")}>
                    <div className="min-w-0 flex-1 basis-64">
                      <p className="text-[15.5px] font-extrabold"><span className="tnum">{vnd(t.amount)}</span> · {t.user}</p>
                      <p className="tnum text-[13.5px] text-muted wrap-anywhere">Mã #{t.id} · nội dung chuyển khoản {t.code} · tạo {whenIso(t.created_at)}{t.product_id ? ` · nạp để mua ${num(t.quantity ?? 1)} món #${t.product_id}` : ""}</p>
                    </div>
                    <Segments label={`Làm gì với mã #${t.id}`} value={picks[t.id] ?? ""} onChange={(v) => !waiting && setPicks((p) => ({ ...p, [t.id]: v }))} items={[{ value: "", label: "Để yên" }, { value: "topup", label: "Tiền đã về, cộng ví" }, { value: "topup_cancel", label: "Huỷ mã" }]} />
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <CardHead title="Cộng hoặc trừ ví một khách" hint="Dùng khi bù tiền, đền đơn lỗi hoặc sửa nhầm. Lý do anh ghi sẽ hiện cho khách." />
            <AdjustForm disabled={waiting} onAdd={(a) => setAdjusts((list) => [...list, a])} />
            {adjusts.length ? (
              <ul className="border-t border-line">
                {adjusts.map((a, i) => (
                  <li key={i} className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-leaf-soft/40 px-5 py-2.5 text-[14.5px] last:border-b-0">
                    <span className="min-w-0 wrap-anywhere"><b>{a.delta > 0 ? "Cộng" : "Trừ"} {vnd(Math.abs(a.delta))}</b> · {a.label} · {a.note}</span>
                    <Button size="sm" tone="ghost" onClick={() => setAdjusts((list) => list.filter((_, n) => n !== i))}><X size={15} aria-hidden /> Bỏ</Button>
                  </li>
                ))}
              </ul>
            ) : null}
          </Card>

          {older.length ? (
            <Card>
              <CardHead title="Các lô gần đây" hint="Lô hết hạn sau 30 phút nếu anh chưa bấm duyệt." />
              <div className="grid gap-3 p-5">{older.map((b) => <BatchCard key={b.id} b={b} bot="AI Store" />)}</div>
            </Card>
          ) : null}

          <History />
        </>
      )}

      {changes.length ? (
        <>
          <div className="h-24" aria-hidden />
          <div className="fixed inset-x-0 bottom-[var(--tab)] z-30 border-t border-navy-2 bg-navy px-4 py-3 text-white lg:left-[272px]" role="region" aria-label="Việc đã chọn">
            <div className="mx-auto flex max-w-[1180px] flex-wrap items-center justify-between gap-3">
              <p className="font-bold">Đã chọn {changes.length} việc</p>
              <div className="flex gap-2">
                <Button tone="ghost" className="!text-[#d6ebe2] hover:!bg-navy-2" onClick={() => { setPicks({}); setAdjusts([]); }}>Bỏ chọn</Button>
                <Button busy={submit.isPending} disabled={waiting} onClick={() => submit.mutate()}><Send size={17} aria-hidden /> Gửi duyệt qua Telegram</Button>
              </div>
            </div>
          </div>
        </>
      ) : null}
    </Page>
  );
}
