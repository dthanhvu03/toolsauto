import { useCallback, useState, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { CircleAlert, CircleCheck } from "lucide-react";
import { get } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Card, CardHead } from "@/ui/Card";
import { Drawer } from "@/ui/Drawer";
import { Pager } from "@/ui/Pager";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";

type Check = { code: string; label: string; value: string; ok: boolean };
type Ranked = { label: string; orders: number; net: number };
type Goal = { key: string; label: string; unit: "count" | "vnd" | "percent"; kind: "month" | "level" | "cap"; actual: number | null; target: number | null; forecast: number | null; per_day: number | null; status: "unset" | "nodata" | "done" | "on_track" | "behind" };
type Overview = {
  period: string; money: { orders: number; gmv: number; net: number; margin: number };
  goals: { month: string; day: number; days_in_month: number; placed: number; activation_size: number; activation_waiting: number; rows: Goal[]; milestones: { label: string; ok: boolean }[]; guards: Check[] };
  growth: { total: number; telegram: number; zalo: number; new: number; active_7d: number; active_30d: number };
  funnel: { linked: number; clicked: number; ordered: number; completed: number; settled: number; links: number; clicks: number; orders: number };
  timing: { purchase_to_complete: number | null; complete_to_settled: number | null; request_to_paid: number | null; samples: number[] };
  concentration: { top1_share: number; top10_share: number };
  channels: Record<"telegram" | "zalo", { customers: number; orders: number; net: number }>;
  categories: Ranked[]; shops: Ranked[]; cohorts: { week: string; size: number; next: string; week4: string }[]; checks: Check[];
  breakeven: { ops_cost_monthly: number | null; orders: number; net_per_order: number | null; net_30d: number; current_percent: number | null; rows: { share_percent: number; margin_rate: number; need_net_month: number | null; need_orders_month: number | null }[] };
};
type Person = {
  user_id: number; label: string; channel: string; joined: string | null; last_active: string | null; links: number; clicks: number; orders: number; completed: number; cancelled: number;
  gmv: number; net: number; cashback: number; reserve: number; margin: number; wallet: number; requested: number; paid: number; open_tickets: number; segment: string; flags: string[];
};
type PersonDetail = Person & {
  recent: { gmv: number; net: number }; settled: { net: number; margin: number }; lost: { net: number; orders: number };
  profile: { bank: string | null; bank_state: string; terms: string | null; prefs: Record<string, boolean> | null }; events: { at: string | null; kind: string; text: string }[];
};
type LinkInfo = {
  link_id: number; sub_id: string | null; user_id: number; user: string; product: string | null; price: number | null; cashback_estimate: number | null; created_at: string | null; link_status: string; delivery_status: string | null;
  clicks: number; last_click: string | null; orders: { order_sn: string; status: string; reported: number; cashback: number | null; owner: number | null; purchase_time: string | null; complete_time: string | null }[];
  entries: { status: string; cashback: number; clawback: boolean }[]; tickets: { id: number; status: string }[];
};
type Hit = { kind: string; ref: number; title: string };

const BASE = "/cashback/api";
const SEGMENT: Record<string, { text: string; tone: Tone }> = {
  attention: { text: "Cần xử lý", tone: "danger" }, top: { text: "Giá trị cao", tone: "navy" }, new: { text: "Mới", tone: "water" },
  active: { text: "Đang hoạt động", tone: "leaf" }, churn: { text: "Sắp rời", tone: "warn" }, dormant: { text: "Lâu không dùng", tone: "quiet" },
};
const GOAL: Record<Goal["status"], { text: string; tone: Tone }> = { done: { text: "Đạt", tone: "leaf" }, on_track: { text: "Kịp cuối tháng", tone: "leaf" }, behind: { text: "Chưa đạt", tone: "danger" }, unset: { text: "Chưa đặt", tone: "quiet" }, nodata: { text: "Chưa đủ số liệu", tone: "quiet" } };
const DELIVERY: Record<string, string> = { sent: "đã gửi tới khách", pending: "chưa gửi", retry: "đang gửi lại", failed: "gửi lỗi", needs_review: "cần kiểm tra" };
const KIND: Record<string, string> = { link: "Link", order: "Đơn", ticket: "Yêu cầu hỗ trợ", payout: "Lệnh rút", user: "Khách" };
const PERIODS = [{ value: "7d", label: "7 ngày" }, { value: "", label: "30 ngày" }, { value: "month", label: "Tháng này" }, { value: "all", label: "Từ đầu tới giờ" }];
const percent = (part: number, whole: number) => (whole ? `${Math.round((part * 100) / whole)}%` : "–");
const amount = (unit: Goal["unit"], v: number | null) => (v == null ? "–" : unit === "vnd" ? vnd(v) : unit === "percent" ? `${Math.round(v)}%` : num(Math.round(v)));

function Rows({ items }: { items: [ReactNode, ReactNode][] }) {
  return <dl>{items.map(([k, v], i) => <div key={i} className="flex flex-wrap items-baseline justify-between gap-x-4 border-t border-line px-5 py-2.5 text-[14.5px] first:border-t-0"><dt className="min-w-0 text-muted wrap-anywhere">{k}</dt><dd className="tnum min-w-0 font-bold wrap-anywhere">{v}</dd></div>)}</dl>;
}
function Checks({ items }: { items: { label: string; value?: string; ok: boolean }[] }) {
  return <ul>{items.map((c) => (
    <li key={c.label} className="flex items-start gap-2.5 border-t border-line px-5 py-2.5 text-[14.5px] first:border-t-0">
      {c.ok ? <CircleCheck size={18} className="mt-0.5 shrink-0 text-leaf" aria-label="Ổn" /> : <CircleAlert size={18} className="mt-0.5 shrink-0 text-danger" aria-label="Chưa ổn" />}
      <div className="flex min-w-0 flex-1 flex-col sm:flex-row sm:justify-between sm:gap-x-4"><span className="sm:shrink-0">{c.label}</span>{c.value ? <span className={cn("tnum min-w-0 text-[13.5px] wrap-anywhere sm:text-right", c.ok ? "text-muted" : "font-bold text-danger")}>{c.value}</span> : null}</div>
    </li>
  ))}</ul>;
}

function Goals({ g }: { g: Overview["goals"] }) {
  const note = (r: Goal) => (r.key === "completed" ? `${num(g.placed)} đơn đặt trong tháng` : r.key === "activation" ? `tính trên ${num(g.activation_size)} khách, ${num(g.activation_waiting)} khách chưa đủ 7 ngày` : r.kind === "cap" ? "mức không được vượt" : "");
  return (
    <Card>
      <CardHead title={`Mục tiêu tháng ${g.month}`} hint={`Ngày ${g.day} trên ${g.days_in_month}. Đặt mục tiêu ở /admin trong Cashbot, mục Mục tiêu.`} />
      <ul>{g.rows.map((r) => (
        <li key={r.key} className="grid gap-x-4 gap-y-1 border-t border-line px-5 py-3 first:border-t-0 justify-items-start md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_8.5rem] md:items-center md:[&>:last-child]:justify-self-end">
          <div className="min-w-0"><p className="text-[15px] font-extrabold">{r.label}</p>{note(r) ? <p className="text-[13px] text-muted">{note(r)}</p> : null}</div>
          <p className="tnum text-[14.5px]"><b>{amount(r.unit, r.actual)}</b>{r.target != null ? ` / ${amount(r.unit, r.target)}` : ""}{r.forecast != null ? <span className="block text-[13px] text-muted">dự báo cuối tháng {amount(r.unit, r.forecast)}{r.per_day ? `, cần ${amount(r.unit, r.per_day)} mỗi ngày` : ""}</span> : null}</p>
          <Badge tone={GOAL[r.status].tone}>{r.kind === "cap" && r.status === "behind" ? "Vượt mức" : GOAL[r.status].text}</Badge>
        </li>
      ))}</ul>
    </Card>
  );
}

function OverviewTab() {
  const f = useFilters();
  const period = PERIODS.some((p) => p.value === f.get("ky")) ? f.get("ky") : "";
  const q = useQuery({ queryKey: ["cashbot-khach", "tong-quan", period], queryFn: () => get<Overview>(`${BASE}/overview?period=${period || "30d"}`), placeholderData: keepPreviousData });
  if (q.isPending) return <Card><Loading rows={8} /></Card>;
  if (q.isError) return <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>;
  const { goals, funnel: u, timing: t, growth: g, money: m, breakeven: b, ...d } = q.data;
  const days = (v: number | null, n: number) => (v == null ? "chưa có số liệu" : `${num(Math.round(v * 10) / 10)} ngày (${n} lần)`);
  return (<>
    <Goals g={goals} />
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <Card><CardHead title="Tình trạng vận hành" /><Checks items={d.checks} /></Card>
      <Card><CardHead title="Các mốc và giới hạn an toàn" /><Checks items={[...goals.milestones, ...goals.guards]} /></Card>
    </div>
    <Segments label="Khoảng thời gian" items={PERIODS} value={period} onChange={(v) => f.set({ ky: v })} />
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <Card>
        <CardHead title="Từ tạo link tới sàn trả tiền" hint={`Đếm theo khách tạo link trong kỳ. ${num(u.links)} link, ${num(u.clicks)} lượt bấm, ${num(u.orders)} đơn.`} />
        <ul className="space-y-3 p-5">{([["Tạo link", u.linked], ["Có bấm link", u.clicked], ["Có đơn", u.ordered], ["Đơn hoàn thành", u.completed], ["Sàn đã trả", u.settled]] as const).map(([k, v]) => (
          <li key={k}><p className="flex justify-between text-[14.5px]"><span>{k}</span><span className="tnum"><b>{num(v)}</b> khách · {percent(v, u.linked)}</span></p><span className="mt-1 block h-2 overflow-hidden rounded-full bg-soft" aria-hidden><span className="block h-full rounded-full bg-leaf" style={{ width: `${u.linked ? (v / u.linked) * 100 : 0}%` }} /></span></li>
        ))}</ul>
        <p className="border-t border-line bg-paper px-5 py-3 text-[13.5px] text-muted">Lượt bấm lấy từ báo cáo Shopee, về trễ khoảng một ngày.</p>
      </Card>
      <Card>
        <CardHead title="Khách và giá trị mỗi khách" />
        <Rows items={[
          ["Tổng khách", `${num(g.total)} (Telegram ${num(g.telegram)}, Zalo ${num(g.zalo)})`], ["Mới trong kỳ", num(g.new)], ["Còn dùng trong 7 ngày, 30 ngày", `${num(g.active_7d)}, ${num(g.active_30d)}`],
          ["Phần mình giữ trên mỗi khách còn dùng", vnd(m.margin / Math.max(1, g.active_30d))], ["Giá trị mỗi đơn", m.orders ? vnd(m.gmv / m.orders) : "–"], ["Hoa hồng mỗi đơn", m.orders ? vnd(m.net / m.orders) : "–"],
          ["Khách lớn nhất chiếm", `${Math.round(d.concentration.top1_share * 100)}% phần mình giữ`],
          ...(["telegram", "zalo"] as const).map((k): [string, string] => [k === "zalo" ? "Zalo" : "Telegram", `${num(d.channels[k]?.customers ?? 0)} khách, ${num(d.channels[k]?.orders ?? 0)} đơn, ${vnd(d.channels[k]?.net ?? 0)}`]),
        ]} />
      </Card>
      <Card>
        <CardHead title="Bao lâu thì ra tiền" hint="Số ở giữa: một nửa số lần nhanh hơn, một nửa chậm hơn." />
        <Rows items={[["Khách mua tới đơn hoàn thành", days(t.purchase_to_complete, t.samples[0])], ["Hoàn thành tới sàn trả", days(t.complete_to_settled, t.samples[1])], ["Khách xin rút tới nhận tiền", days(t.request_to_paid, t.samples[2])]]} />
      </Card>
      <Card>
        <CardHead title="Khách có quay lại không" hint="Khách vào tuần đó, bao nhiêu người còn tạo link sau này." />
        <div className="overflow-x-auto"><table className="w-full text-left text-[14px]">
          <thead className="bg-paper text-muted"><tr>{["Tuần vào", "Khách", "Tuần sau", "Tuần thứ 4"].map((h) => <th key={h} scope="col" className="px-2.5 py-2 font-bold first:pl-5 last:pr-5 sm:px-5">{h}</th>)}</tr></thead>
          <tbody>{d.cohorts.map((c) => <tr key={c.week} className="tnum border-t border-line"><td className="px-2.5 py-2 first:pl-5 last:pr-5 sm:px-5">{c.week}</td><td className="px-2.5 py-2 font-bold first:pl-5 last:pr-5 sm:px-5">{num(c.size)}</td><td className="px-2.5 py-2 first:pl-5 last:pr-5 sm:px-5">{c.next}</td><td className="px-2.5 py-2 first:pl-5 last:pr-5 sm:px-5">{c.week4}</td></tr>)}</tbody>
        </table></div>
      </Card>
      {([["Ngành hàng ra hoa hồng nhiều nhất", d.categories], ["Shop ra hoa hồng nhiều nhất", d.shops]] as const).map(([title, rows]) => <Card key={title}><CardHead title={title} />{rows.length ? <Rows items={rows.map((r) => [r.label, `${num(r.orders)} đơn, ${vnd(r.net)}`])} /> : <Empty title="Chưa có số liệu" />}</Card>)}
    </div>
    <Card>
      <CardHead title="Cần bao nhiêu đơn để đủ chi phí" hint={b.ops_cost_monthly == null ? "Chưa nhập chi phí vận hành. Nhập ở /admin trong Cashbot, mục Dòng tiền." : `Chi phí ${vnd(b.ops_cost_monthly)} mỗi tháng, hoa hồng trung bình ${vnd(b.net_per_order)} mỗi đơn (${num(b.orders)} đơn). 30 ngày qua được ${vnd(b.net_30d)}.`} />
      {b.ops_cost_monthly != null ? <div className="overflow-x-auto"><table className="w-full text-left text-[14px]">
        <thead className="bg-paper text-muted"><tr>{["Chia khách", "Mình giữ", "Hoa hồng cần / tháng", "Đơn cần / tháng"].map((h) => <th key={h} scope="col" className="px-2.5 py-2 font-bold first:pl-5 last:pr-5 sm:px-5">{h}</th>)}</tr></thead>
        <tbody>{b.rows.map((r) => <tr key={r.share_percent} className={cn("tnum border-t border-line", r.share_percent === b.current_percent && "bg-leaf-soft font-bold")}><td className="px-2.5 py-2 first:pl-5 last:pr-5 sm:px-5">{r.share_percent}%{r.share_percent === b.current_percent ? " (đang dùng)" : ""}</td><td className="px-2.5 py-2 first:pl-5 last:pr-5 sm:px-5">{Math.round(r.margin_rate * 100)}%</td><td className="px-2.5 py-2 first:pl-5 last:pr-5 sm:px-5">{vnd(r.need_net_month)}</td><td className="px-2.5 py-2 first:pl-5 last:pr-5 sm:px-5">{r.need_orders_month == null ? "–" : num(r.need_orders_month)}</td></tr>)}</tbody>
      </table></div> : null}
    </Card>
  </>);
}

function PersonView({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["cashbot-khach", "mot", id], queryFn: () => get<PersonDetail>(`${BASE}/users/${id}`) });
  if (q.isPending) return <Loading rows={8} />;
  if (q.isError) return <Failed error={q.error} retry={() => q.refetch()} />;
  const c = q.data;
  const off = Object.entries(c.profile.prefs ?? {}).filter(([, on]) => !on).map(([k]) => k);
  return (<>
    <div className="flex flex-wrap items-center gap-2"><Badge tone={SEGMENT[c.segment]?.tone}>{SEGMENT[c.segment]?.text ?? c.segment}</Badge>{c.flags.map((x) => <Badge key={x} tone="warn">{x}</Badge>)}<span className="text-[13.5px] text-muted">vào {whenIso(c.joined)}, dùng gần nhất {whenIso(c.last_active)}</span></div>
    <Card><CardHead title="Mua hàng" /><Rows items={[["Link, lượt bấm", `${num(c.links)}, ${num(c.clicks)}`], ["Đơn", `${num(c.orders)} (${num(c.completed)} hoàn thành, ${num(c.cancelled)} huỷ)`], ["Giá trị hàng mua", `${vnd(c.gmv)}, 30 ngày ${vnd(c.recent.gmv)}`], ["Hoa hồng", `${vnd(c.net)}, 30 ngày ${vnd(c.recent.net)}`], ["Chia cho khách", vnd(c.cashback)], ["Để dành phí, thuế", vnd(c.reserve)], ["Mình giữ", vnd(c.margin)], ["Sàn đã trả", vnd(c.settled.net)], ["Mất vì huỷ đơn", `${vnd(c.lost.net)} (${num(c.lost.orders)} đơn)`]]} /></Card>
    <Card><CardHead title="Ví và hồ sơ" hint="Số tài khoản chỉ hiện 4 số cuối." /><Rows items={[["Trong ví", vnd(c.wallet)], ["Đang chờ chuyển", vnd(c.requested)], ["Đã nhận", vnd(c.paid)], ["Tài khoản nhận tiền", c.profile.bank ? `${c.profile.bank}, ${c.profile.bank_state}` : "chưa khai"], ["Điều khoản đã đồng ý", c.profile.terms ?? "chưa"], ["Thông báo đang tắt", off.join(", ") || "không có"], ["Yêu cầu hỗ trợ đang mở", num(c.open_tickets)]]} /></Card>
    <Card><CardHead title="Hoạt động gần đây" />{c.events.length ? <ul>{c.events.map((e, i) => <li key={i} className="border-t border-line px-5 py-2.5 first:border-t-0"><p className="text-[13px] text-muted">{whenIso(e.at)} · {e.kind}</p><p className="text-[14.5px] wrap-anywhere">{e.text}</p></li>)}</ul> : <Empty title="Chưa có hoạt động" />}</Card>
  </>);
}

function LinkView({ id, onPerson }: { id: number; onPerson: (id: number) => void }) {
  const q = useQuery({ queryKey: ["cashbot-khach", "link", id], queryFn: () => get<LinkInfo>(`${BASE}/links/${id}`) });
  if (q.isPending) return <Loading rows={6} />;
  if (q.isError) return <Failed error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  return (<>
    <Card><CardHead title="Link" /><Rows items={[["Khách", <button type="button" className="font-bold text-water hover:underline" onClick={() => onPerson(d.user_id)}>{d.user}</button>], ["Sản phẩm", d.product ?? "–"], ["Giá tham khảo", vnd(d.price)], ["Hoàn dự kiến", d.cashback_estimate ? vnd(d.cashback_estimate) : "–"], ["Tạo lúc", whenIso(d.created_at)], ["Tình trạng", d.link_status === "created" ? DELIVERY[d.delivery_status ?? ""] ?? d.delivery_status ?? "–" : `không tạo được (${d.link_status})`], ["Lượt bấm", `${num(d.clicks)}${d.last_click ? `, gần nhất ${whenIso(d.last_click)}` : ""}`], ...d.tickets.map((t): [string, string] => [`Yêu cầu hỗ trợ #${t.id}`, t.status])]} /></Card>
    <Card><CardHead title={`Đơn (${d.orders.length})`} />{d.orders.length ? d.orders.map((o) => <div key={o.order_sn} className="border-t border-line first:border-t-0"><p className="px-5 pt-3 text-[15px] font-extrabold wrap-anywhere">…{o.order_sn.slice(-8)} · {o.status}</p><Rows items={[["Sàn báo", vnd(o.reported)], ["Khách nhận", o.cashback == null ? "chưa ghi sổ" : vnd(o.cashback)], ["Mình giữ", vnd(o.owner)], ["Đặt, hoàn thành", `${whenIso(o.purchase_time)}, ${whenIso(o.complete_time)}`]]} /></div>) : <Empty title="Chưa có đơn" />}</Card>
    <Card><CardHead title="Sổ ví" />{d.entries.length ? <Rows items={d.entries.map((e) => [`${e.clawback ? "Thu hồi" : "Phần khách"}, ${e.status}`, vnd(e.cashback)])} /> : <Empty title="Chưa có dòng nào" />}</Card>
  </>);
}

function PeopleTab({ onPerson }: { onPerson: (id: number) => void }) {
  const f = useFilters();
  const [text, channel, segment, sort] = [f.get("tim"), f.get("bot"), f.get("nhom"), f.get("xep") || "margin"];
  const q = useQuery({ queryKey: ["cashbot-khach", "danh-sach", text, channel, segment, sort, f.page], queryFn: () => get<{ total: number; matched: number; page: number; per_page: number; counts: Record<string, number>; people: Person[] }>(`${BASE}/users?${new URLSearchParams({ q: text, channel, segment, sort, page: String(f.page) })}`), placeholderData: keepPreviousData });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  if (q.isPending) return <Card><Loading rows={8} /></Card>;
  if (q.isError) return <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>;
  const d = q.data;
  return (<>
    <Segments label="Nhóm khách" value={segment} onChange={(v) => f.set({ nhom: v })} items={[{ value: "", label: "Tất cả", count: d.total }, ...Object.entries(SEGMENT).map(([value, s]) => ({ value, label: s.text, count: d.counts[value] ?? 0 }))]} />
    <Card>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-5 py-4">
        <SearchBox label="Tìm khách" placeholder="Tìm theo tên hoặc mã khách" value={text} onSearch={onSearch} />
        <Pick label="Kênh" hideLabel className="w-40" value={channel || "-"} onChange={(v) => f.set({ bot: v === "-" ? "" : v })} options={[{ value: "-", label: "Mọi kênh" }, { value: "telegram", label: "Telegram" }, { value: "zalo", label: "Zalo" }]} />
        <Pick label="Xếp theo" hideLabel className="w-56" value={sort} onChange={(v) => f.set({ xep: v === "margin" ? "" : v })} options={[{ value: "margin", label: "Mình giữ nhiều nhất" }, { value: "orders", label: "Nhiều đơn nhất" }, { value: "wallet", label: "Ví nhiều nhất" }, { value: "recent", label: "Dùng gần đây" }, { value: "new", label: "Mới vào" }]} />
      </div>
      {d.people.length === 0 ? <Empty title="Không có khách nào khớp" /> : (<>
        <ul>{d.people.map((c) => (
          <li key={c.user_id} className="border-t border-line first:border-t-0">
            <button type="button" onClick={() => onPerson(c.user_id)} className="grid w-full gap-x-4 gap-y-1 px-5 py-3 text-left hover:bg-soft md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)] md:items-center">
              <span className="min-w-0"><span className="flex flex-wrap items-center gap-2"><b className="text-[15.5px] wrap-anywhere">{c.label}</b><Badge tone={SEGMENT[c.segment]?.tone}>{SEGMENT[c.segment]?.text ?? c.segment}</Badge></span>{c.flags.length ? <span className="block text-[13px] text-warn">{c.flags.join(", ")}</span> : null}</span>
              <span className="tnum text-[14px] text-navy-2">{num(c.links)} link · {num(c.orders)} đơn</span>
              <span className="tnum text-[14px] text-navy-2 md:text-right">Mình giữ <b>{vnd(c.margin)}</b> · ví <b>{vnd(c.wallet)}</b></span>
            </button>
          </li>
        ))}</ul>
        <Pager total={d.matched} pageSize={d.per_page} page={d.page} onPage={(p) => f.set({ trang: p })} unit="khách" />
      </>)}
    </Card>
  </>);
}

function SearchTab({ onOpen }: { onOpen: (h: Hit) => void }) {
  const f = useFilters();
  const text = f.get("tim");
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  const q = useQuery({ queryKey: ["cashbot-khach", "tim", text], queryFn: () => get<{ hits: Hit[]; limit: number }>(`${BASE}/search?q=${encodeURIComponent(text)}`), enabled: !!text });
  const where: Record<string, string> = { ticket: "xem ở màn Hỗ trợ khách", payout: "xem ở màn Ví khách & rút tiền" };
  return (
    <Card>
      <CardHead title="Tìm theo mã" hint="Mã link hoặc cả đường link, mã đơn, #số yêu cầu hỗ trợ, «Hoan tien 000012», mã khách, @tên, tên Zalo, tên sản phẩm." />
      <div className="px-5 py-4"><SearchBox label="Tìm mã" placeholder="Dán mã cần tìm" value={text} onSearch={onSearch} wrapClass="w-full sm:max-w-lg" /></div>
      {!text ? null : q.isPending ? <Loading /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : q.data.hits.length === 0 ? <Empty title={`Không thấy gì khớp «${text}»`} /> : (
        <ul>{q.data.hits.map((h, i) => {
          const open = h.ref > 0 && ["link", "order", "user"].includes(h.kind) || (h.kind === "user" && h.ref !== 0);
          return <li key={i} className="border-t border-line"><button type="button" disabled={!open} onClick={() => onOpen(h)} className="flex min-h-12 w-full flex-wrap items-center gap-2.5 px-5 py-2.5 text-left enabled:hover:bg-soft"><Badge tone="water">{KIND[h.kind] ?? h.kind}</Badge><span className={cn("min-w-0 flex-1 text-[14.5px] wrap-anywhere", open && "font-bold text-water")}>{h.title}</span>{where[h.kind] ? <span className="text-[13px] text-muted">{where[h.kind]}</span> : null}</button></li>;
        })}{q.data.hits.length >= q.data.limit ? <li className="border-t border-line px-5 py-3 text-[13.5px] text-muted">Chỉ hiện {q.data.limit} kết quả đầu.</li> : null}</ul>
      )}
    </Card>
  );
}

const VIEWS = [{ value: "", label: "Mục tiêu & vận hành" }, { value: "khach", label: "Từng khách" }, { value: "tim-ma", label: "Tìm mã" }];

export function CashbotCustomers() {
  const f = useFilters();
  const view = VIEWS.some((v) => v.value === f.get("xem")) ? f.get("xem") : "";
  const [open, setOpen] = useState<{ kind: "link" | "user"; id: number } | null>(null);
  const person = (id: number) => setOpen({ kind: "user", id });
  return (
    <Page title="Khách & mục tiêu Cashbot" about="Tháng này đạt tới đâu, khách mua và quay lại thế nào, và tra một khách hoặc một mã đơn. Chỉ xem, không đổi gì.">
      <Segments label="Phần đang xem" items={VIEWS} value={view} onChange={(v) => f.set({ xem: v, tim: "" })} />
      {view === "khach" ? <PeopleTab onPerson={person} /> : view === "tim-ma" ? <SearchTab onOpen={(h) => setOpen({ kind: h.kind === "user" ? "user" : "link", id: h.ref })} /> : <OverviewTab />}
      <Drawer open={!!open} onClose={() => setOpen(null)} title={open?.kind === "link" ? "Chi tiết link" : "Hồ sơ khách"}>
        {open?.kind === "user" ? <PersonView id={open.id} /> : open ? <LinkView id={open.id} onPerson={person} /> : null}
      </Drawer>
    </Page>
  );
}
