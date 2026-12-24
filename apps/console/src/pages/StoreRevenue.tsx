import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Card, CardHead } from "@/ui/Card";
import { Pager } from "@/ui/Pager";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tile } from "@/ui/Tile";

type Period = "7d" | "30d" | "month" | "all";
type Totals = { orders: number; revenue: number; cost: number; cash_in: number; adjust: number; expense: number; profit: number; net: number };
type Sales = { orders: number; items: number; revenue: number; profit: number };
type Store = {
  from: string; to: string; total: Totals; previous: Totals | null; unit: "day" | "week" | "month"; buckets: (Totals & { key: string })[];
  top: { name: string; sold: number; revenue: number; profit: number }[]; ctv: Sales; retail: Sales; refunded: number; balances: number;
  admin: Totals | null; admin_balance: number; capital: number; capital_count: number; capital_used: number; waiting_orders: number; waiting_cost: number;
};
type Summary = { periods: Record<string, string>; store: Store | null; errors: string[] };
type Order = { id: number; user_id: number; product: string; quantity: number; total: number; refunded: number; status: string; cost: number | null; admin: boolean; created_at: string };

const ORDER: Period[] = ["7d", "30d", "month", "all"];
const PAGE = 15;
const dm = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
/** Khoá khoảng của máy chủ → chữ: ngày «24/12», tuần «18/12 – 24/12», tháng «Tháng 12/2026». */
const span = (key: string) => (key.includes("|") ? key.split("|").map(dm).join(" – ") : key.length === 7 ? `Tháng ${key.slice(5)}/${key.slice(0, 4)}` : dm(key));
const pct = (part: number, whole: number) => (whole > 0 ? `${String(Math.round((part * 1000) / whole) / 10).replace(".", ",")}%` : "—");
const STATUS: Record<string, { label: string; tone: Tone }> = {
  done: { label: "Đã giao", tone: "leaf" }, partial: { label: "Giao một phần", tone: "warn" },
  failed: { label: "Không giao được", tone: "danger" }, pending: { label: "Đang chờ giao", tone: "water" },
};

function Lines({ rows }: { rows: [string, string, ("sum" | "minus")?][] }) {
  return (
    <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-2 px-5 pb-5 pt-4 text-[15px]">
      {rows.map(([k, v, kind]) => (
        <div key={k} className="contents">
          <dt className={cn(kind === "sum" ? "border-t border-line pt-2 font-bold" : "text-muted")}>{k}</dt>
          <dd className={cn("tnum text-right font-bold", kind === "sum" && "border-t border-line pt-2 font-extrabold")}>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Orders() {
  const f = useFilters();
  const only = f.get("loc");
  const q = useQuery({ queryKey: ["store", "detail"], queryFn: () => get<{ orders: Order[] }>("/bots/api/store") });
  const all = q.data?.orders ?? [];
  const count = (s: string) => all.filter((o) => o.status === s).length;
  const rows = only ? all.filter((o) => o.status === only) : all;
  const page = rows.slice((f.page - 1) * PAGE, f.page * PAGE);
  return (
    <Card>
      <CardHead title="Đơn gần đây" hint="100 đơn mới nhất của mọi kỳ. Khách trả là số đã trừ phần hoàn; lãi = khách trả − giá vốn." />
      {q.isPending ? <Loading rows={5} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : all.length === 0 ? <Empty title="Chưa có đơn nào" /> : (
        <>
          <div className="px-5 py-3">
            <Segments label="Lọc đơn theo trạng thái" value={only} onChange={(v) => f.set({ loc: v || null })} items={[{ value: "", label: "Tất cả", count: all.length }, ...Object.entries(STATUS).filter(([s]) => count(s)).map(([s, v]) => ({ value: s, label: v.label, count: count(s) }))]} />
          </div>
          <ul>
            {page.map((o) => {
              const st = STATUS[o.status] ?? { label: o.status, tone: "quiet" as Tone };
              const kept = o.total - o.refunded;
              const sold = o.status === "done" || o.status === "partial";
              return (
                <li key={o.id} className="flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-line px-5 py-3">
                  <div className="min-w-0 flex-1 basis-72">
                    <p className="font-bold wrap-anywhere">{o.product} <span className="tnum text-muted">× {num(o.quantity)}</span></p>
                    <p className="mt-0.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[13.5px] text-muted">
                      <span className="tnum">Đơn #{o.id} · {whenIso(o.created_at)} · khách {o.user_id}</span>
                      <Badge tone={st.tone}>{st.label}</Badge>
                      {o.admin ? <Badge tone="navy">anh tự mua, không tính doanh thu</Badge> : null}
                    </p>
                  </div>
                  <dl className="tnum grid grid-cols-3 gap-x-6 text-right text-[14px]">
                    <div><dt className="text-[12.5px] text-muted">Khách trả</dt><dd className="font-bold">{sold ? vnd(kept) : o.status === "pending" ? vnd(o.total) : "0đ"}{o.refunded ? <span className="block text-[12.5px] font-normal text-muted">đã hoàn {vnd(o.refunded)}</span> : o.status === "failed" ? <span className="block text-[12.5px] font-normal text-muted">chưa thu tiền</span> : null}</dd></div>
                    <div><dt className="text-[12.5px] text-muted">Giá vốn</dt><dd className="font-bold">{!sold ? "—" : o.cost == null ? "chưa có" : vnd(o.cost)}</dd></div>
                    <div><dt className="text-[12.5px] text-muted">Lãi</dt><dd className="font-extrabold">{sold && o.cost != null ? vnd(kept - o.cost) : "—"}</dd></div>
                  </dl>
                </li>
              );
            })}
          </ul>
          <Pager total={rows.length} pageSize={PAGE} page={f.page} onPage={(p) => f.set({ trang: p })} unit="đơn" />
        </>
      )}
    </Card>
  );
}

export function StoreRevenue() {
  const f = useFilters();
  const period = (ORDER.find((p) => p === f.get("ky")) ?? "30d") as Period;
  const q = useQuery({ queryKey: ["store-revenue", period], queryFn: () => get<Summary>(`/bots/api/summary?period=${period}`), placeholderData: keepPreviousData });
  const s = q.data?.store;
  const labels = q.data?.periods;
  const t = s?.total;
  const prev = s?.previous;
  const was = (n: number | undefined) => (prev && n !== undefined ? `Kỳ liền trước ${vnd(n)}` : undefined);
  const left = s ? s.capital - s.capital_used : 0;

  return (
    <Page
      title="Doanh thu & lãi AI Store"
      about="Bán được bao nhiêu, vốn nhập hết bao nhiêu, còn lãi bao nhiêu. Chỉ tính đơn đã giao cho khách; đơn anh tự mua tách riêng."
      action={<Segments label="Chọn kỳ xem" value={period} onChange={(v) => f.set({ ky: v === "30d" ? null : v })} items={ORDER.map((p) => ({ value: p, label: labels?.[p] ?? p }))} />}
    >
      {q.isPending ? (
        <Card><Loading rows={8} /></Card>
      ) : q.isError ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : !s || !t ? (
        <Card><Empty title="Chưa đọc được dữ liệu AI Store">{q.data.errors.join(" · ") || "Máy chủ không trả số liệu của AI Store."}</Empty></Card>
      ) : (
        <div className={cn("grid gap-5", q.isPlaceholderData && "opacity-60")}>
          <p className="text-[14px] text-muted">Kỳ đang xem: {dm(s.from)} tới {dm(s.to)}.</p>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Tile label="Doanh thu (đơn đã giao)" value={vnd(t.revenue)} note={`${num(t.orders)} đơn${prev ? ` · kỳ liền trước ${vnd(prev.revenue)}` : ""}`} />
            <Tile label="Giá vốn hàng đã giao" value={vnd(t.cost)} note={was(prev?.cost)} />
            <Tile label="Lãi sau giá vốn" value={vnd(t.profit)} note={`Biên lãi ${pct(t.profit, t.revenue)}${prev ? ` · kỳ liền trước ${vnd(prev.profit)}` : ""}`} tone={t.profit >= 0 ? "good" : "bad"} />
            <Tile label="Lãi sau cả chi phí khác" value={vnd(t.net)} note={t.expense ? `Đã trừ ${vnd(t.expense)} chi phí` : "Kỳ này không ghi khoản chi nào"} tone={t.net >= 0 ? "good" : "bad"} />
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <Card>
              <CardHead title="Lãi kỳ này tính thế nào" hint="Doanh thu là tiền đơn đã giao, đã trừ phần hoàn lại khách." />
              <Lines rows={[
                ["Khách trả cho đơn đã giao", vnd(t.revenue)],
                ["Giá vốn nhập hàng", `−${vnd(t.cost)}`],
                ["Lãi sau giá vốn", vnd(t.profit), "sum"],
                ["Chi phí khác anh đã ghi", `−${vnd(t.expense)}`],
                ["Lãi còn lại", vnd(t.net), "sum"],
              ]} />
            </Card>
            <Card>
              <CardHead title="Tiền khách nạp và tiền đang giữ hộ" hint="Tiền nạp ví chưa phải doanh thu: khách mua hàng thì mới thành doanh thu." />
              <Lines rows={[
                ["Khách nạp ví trong kỳ", vnd(t.cash_in)],
                ...(t.adjust ? [["Anh chỉnh ví tay trong kỳ", vnd(t.adjust)] as [string, string]] : []),
                ["Đã hoàn lại ví khách cho đơn trong kỳ", vnd(s.refunded)],
                ["Số dư ví của mọi khách lúc này", vnd(s.balances), "sum"],
              ]} />
              <p className="border-t border-line bg-paper px-5 py-3 text-[14px] text-muted">Số dư ví là tiền của khách, anh đang giữ hộ: khách mua thì trừ dần, không rút ra làm lãi được.</p>
            </Card>
          </div>

          <Card>
            <CardHead title={s.unit === "day" ? "Từng ngày trong kỳ" : s.unit === "week" ? "Từng tuần trong kỳ" : "Từng tháng"} hint="Mới nhất ở trên." />
            {s.buckets.length === 0 ? <p className="p-5 text-[14.5px] text-muted">Kỳ một ngày không chia nhỏ thêm.</p> : (
              <>
              <ul className="sm:hidden">
                {s.buckets.map((b) => (
                  <li key={b.key} className="tnum flex items-start justify-between gap-4 border-t border-line px-5 py-3 first:border-t-0">
                    <div className="min-w-0"><p className="font-bold">{span(b.key)} · {num(b.orders)} đơn</p><p className="text-[13.5px] text-muted">thu {vnd(b.revenue)} · vốn {vnd(b.cost)}{b.expense ? ` · chi ${vnd(b.expense)}` : ""}</p></div>
                    <p className={cn("shrink-0 text-[15.5px] font-extrabold", b.net < 0 ? "text-danger" : "text-leaf-deep")}>{b.net < 0 ? "lỗ" : "lãi"} {vnd(Math.abs(b.net))}</p>
                  </li>
                ))}
              </ul>
              <div className="hidden overflow-x-auto sm:block">
                <table className="w-full min-w-[640px] text-[14.5px]">
                  <thead>
                    <tr className="border-b border-line bg-paper text-left text-[13px] text-muted">
                      <th className="px-5 py-2.5 font-bold">Khoảng</th>
                      {["Đơn", "Doanh thu", "Giá vốn", "Chi phí", "Lãi còn lại"].map((h) => <th key={h} className="px-3 py-2.5 text-right font-bold last:pr-5">{h}</th>)}
                    </tr>
                  </thead>
                  <tbody className="tnum">
                    {s.buckets.map((b) => (
                      <tr key={b.key} className="border-b border-line last:border-b-0">
                        <th scope="row" className="px-5 py-2.5 text-left font-bold">{span(b.key)}</th>
                        <td className="px-3 py-2.5 text-right">{num(b.orders)}</td>
                        <td className="px-3 py-2.5 text-right">{vnd(b.revenue)}</td>
                        <td className="px-3 py-2.5 text-right">{vnd(b.cost)}</td>
                        <td className="px-3 py-2.5 text-right">{vnd(b.expense)}</td>
                        <td className={cn("px-3 py-2.5 pr-5 text-right font-extrabold", b.net < 0 && "text-danger")}>{vnd(b.net)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              </>
            )}
          </Card>

          <div className="grid gap-5 xl:grid-cols-2">
            <Card>
              <CardHead title="Món lãi nhất trong kỳ" hint="Xếp theo tiền lãi, không theo số lượng bán." />
              {s.top.length === 0 ? <Empty title="Kỳ này chưa bán món nào" /> : (
                <ul>
                  {s.top.map((p) => (
                    <li key={p.name} className="flex items-baseline justify-between gap-x-4 border-t border-line px-5 py-3 first:border-t-0">
                      <div className="min-w-0 flex-1">
                        <p className="font-bold wrap-anywhere">{p.name}</p>
                        <p className="tnum text-[13.5px] text-muted">Bán {num(p.sold)} món · thu {vnd(p.revenue)} · biên lãi {pct(p.profit, p.revenue)}</p>
                      </div>
                      <p className="tnum shrink-0 text-[15.5px] font-extrabold text-leaf-deep">lãi {vnd(p.profit)}</p>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <div className="grid content-start gap-5">
              <Card>
                <CardHead title="Bán lẻ và bán qua cộng tác viên" />
                <div className="overflow-x-auto">
                  <table className="tnum w-full text-[13.5px] sm:text-[14.5px]">
                    <thead><tr className="border-b border-line bg-paper text-[13px] text-muted"><th className="py-2.5 pl-5 text-left font-bold">Kênh</th>{["Đơn", "Món", "Doanh thu", "Lãi"].map((h) => <th key={h} className="px-2 py-2.5 sm:px-3 text-right font-bold last:pr-5">{h}</th>)}</tr></thead>
                    <tbody>
                      {([["Khách lẻ", s.retail], ["Cộng tác viên", s.ctv]] as const).map(([name, v]) => (
                        <tr key={name} className="border-b border-line last:border-b-0">
                          <th scope="row" className="py-2.5 pl-5 text-left font-bold">{name}</th>
                          <td className="px-2 py-2.5 sm:px-3 text-right">{num(v.orders)}</td><td className="px-2 py-2.5 sm:px-3 text-right">{num(v.items)}</td>
                          <td className="px-2 py-2.5 sm:px-3 text-right">{vnd(v.revenue)}</td><td className="px-2 py-2.5 sm:px-3 pr-5 text-right font-extrabold">{vnd(v.profit)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
              <Card>
                <CardHead title="Vốn đã nạp ở FatCat" hint="Cộng từ đầu tới giờ, không theo kỳ đang xem." />
                <Lines rows={[
                  [`Anh đã ghi nạp (${num(s.capital_count)} lần)`, vnd(s.capital)],
                  ["Đã dùng cho đơn đã giao", `−${vnd(s.capital_used)}`],
                  ["Ước còn ở FatCat", vnd(left), "sum"],
                  ...(s.waiting_orders ? [[`Đang treo ở ${num(s.waiting_orders)} đơn chờ giao`, vnd(s.waiting_cost)] as [string, string]] : []),
                ]} />
              </Card>
              {s.admin ? (
                <Card>
                  <CardHead title="Đơn anh tự mua trong kỳ" hint="Tách riêng, không cộng vào các số ở trên." />
                  <Lines rows={[
                    [`Anh tự mua (${num(s.admin.orders)} đơn)`, vnd(s.admin.revenue)],
                    ["Giá vốn", `−${vnd(s.admin.cost)}`],
                    ["Anh tự nạp ví trong kỳ", vnd(s.admin.cash_in)],
                    ["Số dư ví của anh lúc này", vnd(s.admin_balance)],
                  ]} />
                </Card>
              ) : null}
            </div>
          </div>

          <Orders />
        </div>
      )}
    </Page>
  );
}
