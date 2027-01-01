import type { Metadata } from "next";
import { Check, Medal } from "lucide-react";
import Link from "next/link";
import { WalletClosed } from "@/components/WalletClosed";
import { vnd } from "@/lib/format";
import { wallet, type Rank } from "@/lib/wallet";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Hạng của tôi", robots: { index: false, follow: false } };

const lack = (orders: number, money: number) => [orders ? `${orders} đơn` : "", money ? `${vnd(money)} tiền hoàn` : ""].filter(Boolean).join(" và ");

function Goal({ label, have, goal, text }: { label: string; have: number; goal: number; text: string }) {
  return <div className="rk-goal"><span>{label}</span><b>{text}</b><progress aria-label={label} max={Math.max(1, goal)} value={goal ? Math.min(have, goal) : 1} /></div>;
}

export default async function RankPage() {
  const r = await wallet<Rank>("rank");
  if (!r) return <WalletClosed />;
  if (!r.enabled) return <section className="panel"><h2>Hạng thành viên chưa mở</h2><p className="hint">Hiện mọi khách dùng chung một cách tính.</p></section>;
  const name = (code: string) => r.tiers.find((t) => t.code === code)?.label ?? code;
  const next = r.tiers.find((t) => t.code === r.next);
  const keep = lack(r.keep_orders, r.keep_vnd);
  return (
    <>
      <h1 className="h1">Hạng của tôi</h1>
      <div className="vs-two">
        <section className="panel rk">
          <div className="rk-top"><span className={`rk-medal ${r.rank.toLowerCase()}`}><Medal size={30} aria-hidden="true" /></span>
            <p><small>Hạng hiện tại</small><b>{name(r.rank)}</b></p></div>
          {next ? <>
            <p>Còn <b>{lack(r.need_orders, r.need_vnd) || "rất ít"}</b> nữa là lên hạng <b>{next.label}</b>.</p>
            <Goal label="Đơn hoàn thành" have={r.orders} goal={next.orders} text={`${r.orders}/${next.orders} đơn`} />
            <Goal label="Tiền hoàn" have={r.cashback} goal={next.vnd} text={`${vnd(r.cashback)} / ${vnd(next.vnd)}`} />
          </> : <p>Bạn đang ở hạng cao nhất, mỗi đơn được hoàn mức cao nhất.</p>}
          <p className="fine">Tính đơn hoàn thành {r.window}{next ? "" : `: ${r.orders} đơn, ${vnd(r.cashback)} tiền hoàn`}.</p>
          {r.protected_until ? <p className="form-note good">Khách quen: bạn giữ hạng {name(r.rank)} tới hết {r.protected_until}.</p>
            : keep ? <p className="form-note">Cần thêm {keep} trước cuối tháng để giữ hạng {name(r.rank)}.</p> : null}
        </section>
        <div className="vs-col">
          <section className="panel"><h2>Ba hạng</h2>
            <ul className="rk-list">{r.tiers.map((t) => (
              <li key={t.code} aria-current={t.code === r.rank ? "true" : undefined}><span className={`rk-medal ${t.code.toLowerCase()}`}><Medal size={20} aria-hidden="true" /></span>
                <b>{t.label}</b><span>{t.orders || t.vnd ? lack(t.orders, t.vnd) : "Khi mới dùng"}</span>{t.code === r.rank ? <Check size={18} aria-label="Hạng của bạn" /> : null}</li>))}</ul>
            <p className="hint">Hạng càng cao, mỗi đơn được hoàn càng nhiều.</p></section>
          <section className="panel"><h2>Cách xét hạng</h2>
            <ul className="dots">
              <li>Đủ điều kiện là lên hạng ngay.</li>
              <li>Đầu tháng xét lại theo 2 tháng vừa qua, không đủ thì xuống một bậc.</li>
              <li>Đơn huỷ hoặc trả hàng không tính.</li>
              <li>Hạng mới áp dụng cho link tạo sau đó.</li>
            </ul>
            <p className="hint"><Link href="/vi/dieu-khoan#hang" prefetch={false}><b>Điều khoản hạng thành viên</b></Link></p></section>
        </div>
      </div>
    </>
  );
}
