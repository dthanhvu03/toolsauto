import type { ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, CircleAlert, CircleCheck } from "lucide-react";
import { get } from "@/lib/api";
import { cn } from "@/lib/cn";
import { PLATFORMS, asPlatform } from "@/lib/platform";
import { num, vnd } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Card, CardHead } from "@/ui/Card";
import { DayBars } from "@/ui/DayBars";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tile } from "@/ui/Tile";

type Period = "7d" | "30d" | "month" | "all";
type Cashbot = {
  period_label: string;
  money: { orders: number; customers: number; gmv: number; commission: number; cashback: number; reserve: number; margin: number; cancelled_orders: number; settled_commission: number; ops_cost: number | null; profit: number | null };
  by_platform?: { code: string; name: string; orders: number; commission: number; cashback: number; reserve: number; margin: number }[];
  previous: { commission: number; cashback: number; orders: number } | null;
  days: { day: string; commission: number; margin: number; orders: number }[];
  owed: { waiting_shopee: number; waiting_hold: number; in_wallet: number; owed_back: number; reserved: number; paid: number; open_requests: number };
  fund: { verified: boolean; batches: number; allocatable: number };
};
type Summary = { periods: Record<Period, string>; cashbot: Cashbot | null; errors: string[] };

const ORDER: Period[] = ["7d", "30d", "month", "all"];
const share = (part: number, whole: number) => (whole > 0 ? `${Math.round((part / whole) * 100)}%` : "—");

/** So với kỳ liền trước: mũi tên + phần trăm, có chữ chứ không chỉ dựa vào màu. */
function Versus({ now, before }: { now: number; before?: number }) {
  if (before == null) return null;
  if (before === 0) return <span className="text-muted">kỳ trước chưa có</span>;
  const pct = Math.round(((now - before) / before) * 100);
  if (pct === 0) return <span className="text-muted">bằng kỳ trước</span>;
  const up = pct > 0;
  return (
    <span className={cn("inline-flex items-center gap-0.5 font-bold", up ? "text-leaf-deep" : "text-danger")}>
      {up ? <ArrowUpRight size={15} aria-hidden /> : <ArrowDownRight size={15} aria-hidden />}
      {up ? "tăng" : "giảm"} {Math.abs(pct)}% so với kỳ trước
    </span>
  );
}

/** Một dòng của bảng tính: dấu, tên khoản, giải thích, số tiền. */
function Line({ sign, label, hint, amount, strong, tone }: { sign?: "−" | "="; label: string; hint?: ReactNode; amount: ReactNode; strong?: boolean; tone?: "good" | "bad" }) {
  return (
    <li className={cn("grid grid-cols-[22px_minmax(0,1fr)_auto] items-baseline gap-x-2 px-5 py-3", strong ? "border-t-2 border-navy bg-paper" : "border-t border-line first:border-t-0")}>
      <span className="tnum text-[17px] font-extrabold text-muted" aria-hidden>{sign ?? ""}</span>
      <div className="min-w-0">
        <p className={cn("text-[15px]", strong ? "font-extrabold" : "font-bold")}>{label}</p>
        {hint ? <p className="mt-0.5 text-[13.5px] text-muted">{hint}</p> : null}
      </div>
      <p className={cn("tnum text-right font-extrabold", strong ? "text-[20px]" : "text-[16px]", tone === "good" && "text-leaf-deep", tone === "bad" && "text-danger")}>{amount}</p>
    </li>
  );
}

function Statement({ c, one }: { c: Cashbot; one: boolean }) {
  const m = c.money;
  const waiting = m.commission - m.settled_commission;
  return (
    <Card>
      <CardHead title={`Hoa hồng đi đâu · ${c.period_label.toLowerCase()}`} hint="Tính theo ngày khách đặt đơn. Đơn huỷ không tính." />
      <ul>
        <Line label="Hoa hồng sàn tính cho các đơn qua bot" hint={<>Sàn đã trả <b className="tnum text-ink">{vnd(m.settled_commission)}</b> · còn chờ sàn trả <b className="tnum text-ink">{vnd(waiting)}</b>. Phần còn chờ có thể giảm nếu khách huỷ hoặc trả hàng.</>} amount={vnd(m.commission)} />
        <Line sign="−" label="Chia lại cho khách (tiền hoàn)" hint={`${share(m.cashback, m.commission)} hoa hồng`} amount={vnd(m.cashback)} />
        <Line sign="−" label="Để dành trả phí sàn và thuế" hint={`${share(m.reserve, m.commission)} hoa hồng`} amount={vnd(m.reserve)} />
        <Line sign="=" strong label="Phần anh giữ lại" hint={`${share(m.margin, m.commission)} hoa hồng`} amount={vnd(m.margin)} tone={m.margin < 0 ? "bad" : undefined} />
        {one ? null : m.ops_cost == null ? (
          <Line sign="−" label="Chi phí vận hành" hint="Chưa nhập chi phí hằng tháng trong bot nên chưa tính được lãi." amount="chưa có" />
        ) : (
          <>
            <Line sign="−" label="Chi phí vận hành của kỳ" hint="Chia theo số ngày của kỳ, từ mức chi phí hằng tháng anh đã nhập trong bot." amount={vnd(m.ops_cost)} />
            <Line sign="=" strong label={m.profit != null && m.profit < 0 ? "Lỗ sau chi phí" : "Lãi sau chi phí"} amount={vnd(m.profit)} tone={m.profit != null && m.profit < 0 ? "bad" : "good"} />
          </>
        )}
      </ul>
    </Card>
  );
}

/** Cùng kỳ đang chọn, tách theo sàn. */
function BySite({ c }: { c: Cashbot }) {
  if (!c.by_platform?.length) return null;
  return (
    <Card>
      <CardHead title="Tách theo sàn" hint="Chọn sàn ở đầu trang để xem riêng." />
      <ul>
        {c.by_platform.map((p) => (
          <Line key={p.code} label={p.name} hint={p.orders ? `${num(p.orders)} đơn · khách ${vnd(p.cashback)} · anh giữ ${vnd(p.margin)}` : "Kỳ này chưa có đơn"} amount={vnd(p.commission)} />
        ))}
      </ul>
    </Card>
  );
}

/** Tiền của khách tính tới lúc này, không theo kỳ đang chọn. */
function Owed({ c }: { c: Cashbot }) {
  const o = c.owed;
  const left = c.fund.allocatable - o.paid - o.reserved;
  const need = o.in_wallet + o.reserved;
  const enough = left >= o.in_wallet;
  return (
    <Card>
      <CardHead title="Tiền hoàn của khách, tính tới lúc này" hint="Không phụ thuộc kỳ đang chọn ở trên." />
      <ul>
        <Line label="Chờ sàn trả" hint="Đơn đã ghi nhận nhưng sàn chưa trả hoa hồng." amount={vnd(o.waiting_shopee)} />
        <Line label="Chờ đủ ngày giữ" hint="Sàn đã trả, còn trong thời gian giữ trước khi vào ví." amount={vnd(o.waiting_hold)} />
        <Line label="Trong ví, khách rút được ngay" amount={vnd(o.in_wallet)} />
        <Line label="Khách đã yêu cầu rút, chờ anh chuyển" hint={o.open_requests ? `${num(o.open_requests)} yêu cầu đang mở` : "Không có yêu cầu nào đang mở"} amount={vnd(o.reserved)} />
        <Line sign="=" strong label="Còn nợ khách" hint={`Trong đó ${vnd(need)} khách đòi được ngay.`} amount={vnd(o.waiting_shopee + o.waiting_hold + need)} />
        <Line label="Đã chuyển cho khách từ trước tới nay" amount={vnd(o.paid)} />
        {o.owed_back ? <Line label="Khách đang âm ví" hint="Sàn trừ lại hoa hồng sau khi khách đã rút." amount={vnd(o.owed_back)} tone="bad" /> : null}
      </ul>
      <div className={cn("flex items-start gap-2.5 border-t border-line px-5 py-3.5 text-[14.5px]", enough ? "bg-leaf-soft text-leaf-deep" : "bg-warn-soft text-warn")}>
        {enough ? <CircleCheck size={19} className="mt-0.5 shrink-0" aria-hidden /> : <CircleAlert size={19} className="mt-0.5 shrink-0" aria-hidden />}
        <p>
          {c.fund.verified ? (
            <>
              Tiền sàn đã trả về qua {num(c.fund.batches)} kỳ đã khớp, sau khi trừ phần đã chuyển khách, còn <b className="tnum">{vnd(left)}</b> được phép chi.{" "}
              {enough ? "Đủ trả hết số khách rút được ngay." : <>Thiếu <b className="tnum">{vnd(o.in_wallet - left)}</b> nếu mọi khách cùng rút.</>}
            </>
          ) : (
            "Chưa có kỳ sàn trả nào được đối soát khớp, nên chưa có khoản nào được phép chi cho khách."
          )}
        </p>
      </div>
    </Card>
  );
}

export function CashbotRevenue() {
  const f = useFilters();
  const period = (ORDER.find((p) => p === f.get("ky")) ?? "30d") as Period;
  const platform = asPlatform(f.get("san"));
  const q = useQuery({ queryKey: ["cashbot-revenue", period, platform], queryFn: () => get<Summary>(`/bots/api/summary?period=${period}&platform=${platform}`), placeholderData: keepPreviousData });
  const c = q.data?.cashbot;
  const labels = q.data?.periods;

  return (
    <Page
      title="Doanh thu hoa hồng Cashbot"
      about="Sàn tính cho mình bao nhiêu hoa hồng, chia lại khách bao nhiêu, mình giữ được bao nhiêu."
      action={
        <div className="flex flex-wrap gap-2">
          <Segments label="Chọn sàn" value={platform} onChange={(v) => f.set({ san: v || null })} items={PLATFORMS} />
          <Segments label="Chọn kỳ xem" value={period} onChange={(v) => f.set({ ky: v === "30d" ? null : v })} items={ORDER.map((p) => ({ value: p, label: labels?.[p] ?? p }))} />
        </div>
      }
    >
      {q.isPending ? (
        <Card><Loading rows={8} /></Card>
      ) : q.isError ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : !c ? (
        <Card><Empty title="Chưa đọc được dữ liệu Cashbot">{q.data.errors.join(" · ") || "Máy chủ không trả số liệu của Cashbot."}</Empty></Card>
      ) : (
        <div className={cn("space-y-5", q.isPlaceholderData && "opacity-60")}>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Tile label="Hoa hồng sàn tính" value={vnd(c.money.commission)} note={<Versus now={c.money.commission} before={c.previous?.commission} />} />
            <Tile label="Phần anh giữ lại" value={vnd(c.money.margin)} note={`${share(c.money.margin, c.money.commission)} hoa hồng, trước chi phí vận hành`} tone={c.money.margin < 0 ? "bad" : undefined} />
            <Tile label="Đơn thành công" value={num(c.money.orders)} note={<>{num(c.money.customers)} khách · {num(c.money.cancelled_orders)} đơn huỷ{c.previous ? <> · <Versus now={c.money.orders} before={c.previous.orders} /></> : null}</>} />
            <Tile label="Khách mua qua bot" value={vnd(c.money.gmv)} note={c.money.gmv ? `Hoa hồng bằng ${((c.money.commission / c.money.gmv) * 100).toFixed(1).replace(".", ",")}% giá trị đơn` : undefined} />
          </div>

          <div className="grid gap-5 xl:grid-cols-2 xl:items-start">
            <Statement c={c} one={platform !== ""} />
            {platform ? null : <div className="space-y-5"><BySite c={c} /><Owed c={c} /></div>}
          </div>

          <Card>
            <CardHead title="Hoa hồng theo ngày đặt đơn" hint={period === "all" ? "Hiện 92 ngày gần nhất." : undefined} />
            <div className="p-5">
              {c.days.some((d) => d.commission) ? (
                <DayBars unit="hoa hồng" format={vnd} rows={c.days.map((d) => ({ day: d.day, value: d.commission, note: `${num(d.orders)} đơn, anh giữ ${vnd(d.margin)}` }))} />
              ) : (
                <p className="text-[14.5px] text-muted">Kỳ này chưa có đơn nào.</p>
              )}
            </div>
          </Card>
        </div>
      )}
    </Page>
  );
}
