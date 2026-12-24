import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, RotateCcw, Send, SkipForward, Star, X } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tile } from "@/ui/Tile";
import { Toggle } from "@/ui/Toggle";
import { say } from "@/ui/toast";

const API = "/bots/api/engage";
type Deal = { item_id: number; category: string; name: string; price: number | null; usual: number | null; drop_pct: number | null; rating: number | null; cashback: number | null; removed: boolean };
type Slot = { id: string; label: string; tier: string; stage: string; at: string; status: string; can_change: boolean; text: string };
type Announcement = { key: string; title: string; text: string; buttons: string[]; sent: number; waiting: number; telegram: number; zalo: number };
type Engage = {
  switches: Record<string, boolean>;
  deals: { subscribers: number; inferred: number; per_category: { label: string; count: number }[]; scan: string; sent_today: number; sent_people: number; items: Deal[] };
  sale: {
    recipients: number; dormant: number; dormant_opener: string; nudge: { total: number; sent: number }; price_drop: string;
    watch: { items: number; sent: number }; voucher: { bound: boolean; on: number; posts: number; sent: number }; slots: Slot[];
  };
  announcements: Announcement[];
};

/** «🏠 Nhà cửa» → «Nhà cửa»: bỏ biểu tượng đầu dòng của Telegram. */
const bare = (text: string) => text.replace(/^[^\p{L}\p{N}]+/u, "").trim();
const SLOT: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Chờ anh duyệt", tone: "warn" },
  approved: { label: "Đã duyệt, tới giờ sẽ gửi", tone: "leaf" },
  skipped: { label: "Bỏ qua, không gửi", tone: "quiet" },
  sent: { label: "Đã gửi", tone: "water" },
  missed: { label: "Lỡ giờ, không gửi", tone: "quiet" },
};
const VIEWS = [{ value: "sale", label: "Nhắc mùa sale" }, { value: "tu-dong", label: "Tin tự động" }, { value: "deal", label: "Deal hời" }, { value: "tin", label: "Tin giới thiệu" }];

export function CashbotEngage() {
  const qc = useQueryClient();
  const f = useFilters();
  const view = VIEWS.some((v) => v.value === f.get("xem")) ? f.get("xem") : "sale";
  const group = f.get("nhom");
  const q = useQuery({ queryKey: ["engage"], queryFn: () => get<Engage>(API) });
  const [asking, setAsking] = useState<Announcement | null>(null);
  const done = () => qc.invalidateQueries({ queryKey: ["engage"] });

  const flip = useMutation({
    mutationFn: (v: { key: string; on: boolean }) => send(`${API}/switch/${v.key}`, "POST", { on: v.on }),
    onSuccess: (_r, v) => { say.ok(v.on ? "Đã bật." : "Đã tắt."); done(); },
    onError: say.fail,
  });
  const slotAct = useMutation({
    mutationFn: (v: { id: string; action: "approve" | "skip" | "undo" }) => send(`${API}/sale/${encodeURIComponent(v.id)}`, "POST", { action: v.action }),
    onSuccess: (_r, v) => { say.ok(v.action === "approve" ? "Đã duyệt, tới giờ bot sẽ gửi." : v.action === "skip" ? "Đã bỏ qua lượt này." : "Đã đưa về chờ duyệt."); done(); },
    onError: say.fail,
  });
  const dealAct = useMutation({
    mutationFn: (v: { id: number; on: boolean }) => send(`${API}/deals/${v.id}`, "POST", { on: v.on }),
    onSuccess: (_r, v) => { say.ok(v.on ? "Đã lấy lại món, bot gửi tiếp." : "Đã bỏ món, bot không gửi nữa."); done(); },
    onError: say.fail,
  });
  const announce = useMutation({
    mutationFn: (key: string) => send<{ queued: number; total: number }>(`${API}/announce/${key}`, "POST", {}),
    onSuccess: (r) => { say.ok(`Đã xếp hàng gửi ${num(r.queued)} khách.`); setAsking(null); done(); },
    onError: say.fail,
  });

  const d = q.data;
  const sw = (key: string, title: string, about: string) => (
    <Toggle key={key} title={title} checked={d?.switches[key] ?? false} disabled={flip.isPending} onChange={(on) => flip.mutate({ key, on })}>{about}</Toggle>
  );
  const pendingSlots = d?.sale.slots.filter((s) => s.status === "pending" && s.can_change).length ?? 0;
  const waitingNews = d?.announcements.reduce((n, a) => n + a.waiting, 0) ?? 0;
  const live = d?.deals.items.filter((i) => !i.removed) ?? [];
  const removed = d?.deals.items.filter((i) => i.removed) ?? [];
  const groups = [...new Set(live.map((i) => i.category))];
  const shown = group ? live.filter((i) => bare(i.category) === group) : live;

  return (
    <Page title="Nhắc khách & deal" about="Những tin Cashbot chủ động nhắn khách: nhắc trước ngày sale, tin tự động, deal hời mỗi tối và tin giới thiệu tính năng. Không đụng tiền nên làm thẳng ở đây.">
      {q.isPending ? (
        <Card><Loading rows={6} /></Card>
      ) : q.isError || !d ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Tile label="Khách nhận tin nhắc sale" value={num(d.sale.recipients)} note={`${num(d.sale.dormant)} khách đã lâu không dùng`} />
            <Tile label="Lượt nhắc sale chờ anh duyệt" value={num(pendingSlots)} note={pendingSlots ? "Không duyệt trước giờ thì lượt đó không gửi" : "Không còn lượt nào chờ"} />
            <Tile label="Khách đăng ký deal hời" value={num(d.deals.subscribers)} note={`Hôm nay đã gửi ${num(d.deals.sent_today)} tin`} />
            <Tile label="Lượt tin giới thiệu chưa gửi" value={num(waitingNews)} note={`${num(d.announcements.filter((a) => a.waiting).length)} trên ${num(d.announcements.length)} tin còn khách chưa nhận`} />
          </div>

          <Segments label="Chọn phần xem" items={VIEWS} value={view} onChange={(v) => f.set({ xem: v === "sale" ? null : v, nhom: null })} />

          {view === "sale" ? (
            <>
              <Card>
                <div className="p-5">{sw("sale", "Nhắc mùa sale", "Trước mỗi ngày sale bot nhắn khách gửi link để được hoàn tiền. Mỗi lượt phải được anh duyệt mới gửi.")}</div>
              </Card>
              <Card>
                <CardHead title="Các lượt nhắc sắp tới" hint={`Khách đã lâu không dùng nhận thêm câu mở đầu «${d.sale.dormant_opener}».`} />
                {d.sale.slots.length === 0 ? <Empty title="Chưa có dịp sale nào trong lịch" /> : (
                  <ul>
                    {d.sale.slots.map((s) => {
                      const st = SLOT[s.status] ?? { label: s.status, tone: "quiet" as Tone };
                      const busy = slotAct.isPending && slotAct.variables?.id === s.id;
                      return (
                        <li key={s.id} className="grid gap-x-6 gap-y-3 border-t border-line px-5 py-4 lg:grid-cols-[minmax(0,15rem)_minmax(0,1fr)_auto]">
                          <div>
                            <p className="text-[16px] font-extrabold">Sale {s.label}</p>
                            <p className="text-[13.5px] text-muted">{s.tier} · gửi {s.stage}</p>
                            <p className="tnum mt-1 text-[14px] font-bold">Giờ gửi {whenIso(s.at)}</p>
                            <Badge tone={st.tone} className="mt-2">{st.label}</Badge>
                          </div>
                          <p className="whitespace-pre-line rounded-xl bg-paper px-4 py-3 text-[14.5px] wrap-anywhere">{s.text}</p>
                          {s.can_change ? (
                            <div className="flex flex-wrap content-start gap-2 lg:w-40 lg:flex-col">
                              {s.status === "pending" ? (
                                <>
                                  <Button size="sm" busy={busy} disabled={!d.switches.sale} onClick={() => slotAct.mutate({ id: s.id, action: "approve" })}><Check size={16} aria-hidden /> Duyệt gửi</Button>
                                  <Button size="sm" tone="soft" busy={busy} onClick={() => slotAct.mutate({ id: s.id, action: "skip" })}><SkipForward size={16} aria-hidden /> Bỏ qua lượt này</Button>
                                </>
                              ) : (
                                <Button size="sm" tone="soft" busy={busy} onClick={() => slotAct.mutate({ id: s.id, action: "undo" })}><RotateCcw size={16} aria-hidden /> Đưa về chờ duyệt</Button>
                              )}
                            </div>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                )}
                {!d.switches.sale ? <p className="border-t border-line bg-warn-soft px-5 py-2.5 text-[14px] font-semibold text-warn">Nhắc mùa sale đang tắt: bật lại thì mới duyệt được lượt.</p> : null}
              </Card>
            </>
          ) : null}

          {view === "tu-dong" ? (
            <Card>
              <CardHead title="Tin bot tự gửi, không cần duyệt từng tin" hint="Số liệu là của 7 ngày qua." />
              <ul className="[&>li]:border-t [&>li]:border-line [&>li]:px-5 [&>li]:py-4">
                <li>
                  {sw("nudge", "Nhắc link chưa dùng", "Khách tạo link rồi mà chưa mua thì bot nhắc một lần.")}
                  <p className="mt-2 pl-[62px] text-[14px]"><b className="tnum">{num(d.sale.nudge.total)}</b> tin đã tạo, <b className="tnum">{num(d.sale.nudge.sent)}</b> tin tới khách.</p>
                </li>
                <li>
                  {sw("price_drop", "Báo món từng xem giảm giá", "Món khách từng lấy link mà giảm giá thì bot báo.")}
                  <p className="mt-2 pl-[62px] text-[14px]">Lượt gần nhất: {d.sale.price_drop.replace(/^lượt\s*/i, "").replace(/(\d{4})-(\d{2})-(\d{2})/, "$3/$2") || "chưa chạy"}.</p>
                </li>
                <li>
                  {sw("watchlist", "Theo dõi giá theo yêu cầu", "Khách bấm «Báo khi giảm giá» trên một món, có giảm là bot nhắn.")}
                  <p className="mt-2 pl-[62px] text-[14px]"><b className="tnum">{num(d.sale.watch.items)}</b> món đang được theo dõi, đã gửi <b className="tnum">{num(d.sale.watch.sent)}</b> tin.</p>
                </li>
                <li>
                  {sw("voucher", "Báo mã giảm giá", "Tin mã giảm giá từ kênh trung gian được chuyển cho khách đã bật nhận.")}
                  <p className="mt-2 pl-[62px] text-[14px]">
                    {d.sale.voucher.bound ? "Đã gắn kênh lấy mã." : <span className="font-bold text-warn">Chưa gắn kênh lấy mã (gắn trong Telegram của Cashbot).</span>}{" "}
                    <b className="tnum">{num(d.sale.voucher.on)}</b> khách bật nhận, kênh có <b className="tnum">{num(d.sale.voucher.posts)}</b> tin, bot đã gửi <b className="tnum">{num(d.sale.voucher.sent)}</b> tin.
                  </p>
                  <div className="mt-3 pl-[62px]">{sw("voucher_customers", "Gửi mã cho khách", "Tắt thì về chế độ thử: tin báo mã chỉ gửi cho anh.")}</div>
                </li>
              </ul>
            </Card>
          ) : null}

          {view === "deal" ? (
            <>
              <Card>
                <CardHead title="Deal hời mỗi tối" hint={bare(d.deals.scan)} />
                <div className="grid gap-x-8 gap-y-4 px-5 pb-5 pt-4 lg:grid-cols-2">
                  {sw("deals", "Gửi deal hời", "Mỗi tối bot gửi món đang rẻ hơn thường ngày cho khách đã chọn danh mục.")}
                  {sw("deals_infer", "Gửi cả khách chưa chọn danh mục", `Bot đoán gu từ món khách từng xem. Đang đoán được cho ${num(d.deals.inferred)} khách.`)}
                  {sw("deals_xtra_note", "Nhắc mua đúng món", "Món có phần hoa hồng shop góp thì thẻ deal nhắc khách mua đúng món đó.")}
                  {sw("deals_saving_rank", "Xếp theo tổng tiết kiệm", "Bật: món tiết kiệm nhiều tiền nhất lên trước. Tắt: món giảm sâu nhất lên trước.")}
                </div>
                {d.deals.per_category.length ? (
                  <p className="border-t border-line px-5 py-3 text-[14px] text-muted">
                    Khách đăng ký theo danh mục: {d.deals.per_category.map((c) => `${bare(c.label)} ${num(c.count)}`).join(" · ")}
                  </p>
                ) : null}
              </Card>
              <Card>
                <CardHead title={`Món đang hời trong kho (${num(live.length)})`} hint="Món nào không muốn gửi thì bỏ; bỏ rồi vẫn lấy lại được." />
                {groups.length > 1 ? (
                  <div className="px-5 pb-3">
                    <Segments label="Lọc theo danh mục" value={group} onChange={(v) => f.set({ nhom: v || null })} items={[{ value: "", label: "Tất cả", count: live.length }, ...groups.map((g) => ({ value: bare(g), label: bare(g), count: live.filter((i) => i.category === g).length }))]} />
                  </div>
                ) : null}
                {shown.length === 0 ? <Empty title="Chưa có món hời nào" /> : (
                  <ul>{shown.map((i) => <DealRow key={i.item_id} item={i} busy={dealAct.isPending && dealAct.variables?.id === i.item_id} onFlip={(on) => dealAct.mutate({ id: i.item_id, on })} />)}</ul>
                )}
              </Card>
              {removed.length ? (
                <Card>
                  <CardHead title={`Món anh đã bỏ (${num(removed.length)})`} hint="Bot không gửi các món này." />
                  <ul>{removed.map((i) => <DealRow key={i.item_id} item={i} busy={dealAct.isPending && dealAct.variables?.id === i.item_id} onFlip={(on) => dealAct.mutate({ id: i.item_id, on })} />)}</ul>
                </Card>
              ) : null}
            </>
          ) : null}

          {view === "tin" ? (
            <div className="grid gap-4 xl:grid-cols-2">
              {d.announcements.map((a) => (
                <Card key={a.key} className="flex flex-col">
                  <CardHead title={a.title} hint={`Đã gửi ${num(a.sent)} khách. Mỗi khách chỉ nhận một lần.`} />
                  <div className="flex flex-1 flex-col gap-3 px-5 pb-5 pt-4">
                    <p className="max-h-56 overflow-y-auto whitespace-pre-line rounded-xl bg-paper px-4 py-3 text-[14.5px] wrap-anywhere" tabIndex={0}>{a.text}</p>
                    {a.buttons.length ? <p className="text-[13.5px] text-muted">Nút kèm theo: {a.buttons.map(bare).join(" · ")}</p> : null}
                    <div className="mt-auto flex flex-wrap items-center justify-between gap-3">
                      <p className="text-[14px]">
                        {a.waiting ? <><b className="tnum">{num(a.waiting)}</b> khách chưa nhận ({num(a.telegram)} Telegram, {num(a.zalo)} Zalo)</> : "Mọi khách phù hợp đã nhận."}
                      </p>
                      <Button size="sm" disabled={!a.waiting} onClick={() => setAsking(a)}><Send size={16} aria-hidden /> Gửi {num(a.waiting)} khách chưa nhận</Button>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          ) : null}
        </>
      )}

      <Confirm open={asking != null} onClose={() => setAsking(null)} title={`Gửi tin cho ${num(asking?.waiting ?? 0)} khách?`} action="Gửi tin" cancel="Chưa gửi" tone="leaf" busy={announce.isPending} onConfirm={() => asking && announce.mutate(asking.key)}>
        Tin «{asking?.title}» sẽ được xếp hàng gửi tới {num(asking?.telegram ?? 0)} khách Telegram và {num(asking?.zalo ?? 0)} khách Zalo chưa nhận. Tin đã gửi thì không thu lại được.
      </Confirm>
    </Page>
  );
}

function DealRow({ item: i, busy, onFlip }: { item: Deal; busy: boolean; onFlip: (on: boolean) => void }) {
  return (
    <li className={cn("flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line px-5 py-3", i.removed && "bg-paper")}>
      <div className="min-w-0 flex-1 basis-72">
        <p className={cn("font-bold wrap-anywhere", i.removed && "text-muted")}>{i.name}</p>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[13.5px] text-muted">
          {i.category ? <span>{bare(i.category)}</span> : null}
          {i.rating != null ? <span className="inline-flex items-center gap-1"><Star size={13} aria-hidden /> {String(i.rating).replace(".", ",")}</span> : null}
          {i.cashback != null ? <span>Khách được hoàn khoảng <b className="tnum text-ink">{vnd(i.cashback)}</b></span> : null}
        </p>
      </div>
      <p className="tnum text-right">
        {i.price != null ? <b className="text-[15.5px]">{vnd(i.price)}</b> : null}
        {i.usual != null ? <span className="ml-2 text-[13.5px] text-muted line-through">{vnd(i.usual)}</span> : null}
        {i.drop_pct != null ? <Badge tone="leaf" className="ml-2">−{i.drop_pct}%</Badge> : null}
      </p>
      {i.removed
        ? <Button size="sm" tone="soft" busy={busy} onClick={() => onFlip(true)}><RotateCcw size={16} aria-hidden /> Lấy lại</Button>
        : <Button size="sm" tone="ghost" busy={busy} onClick={() => onFlip(false)}><X size={16} aria-hidden /> Bỏ món</Button>}
    </li>
  );
}
