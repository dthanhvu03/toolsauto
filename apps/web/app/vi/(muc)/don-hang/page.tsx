import type { Metadata } from "next";
import Link from "next/link";
import { Folds } from "@/components/Folds";
import { Icon } from "@/components/Icon";
import { Pager } from "@/components/Pager";
import { WalletClosed } from "@/components/WalletClosed";
import { vnd } from "@/lib/format";
import { wallet, type Order, type Orders } from "@/lib/wallet";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Đơn hàng có hoàn tiền", robots: { index: false, follow: false } };

const STATUS: Record<Order["status"], string> = { bad: "Không được hoàn", in_wallet: "Đã vào ví", waiting: "Đang chờ" };

function fold(o: Order) {
  const now = o.steps.findIndex((s) => s.state === "wait"); // các bước chờ sau đó chưa tới lượt
  return (
    { id: o.id, head: <span className="o-head">
        <span className="o-name">{o.title}</span>
        <span className="o-money">{o.status === "bad" ? "0đ" : o.cashback === null ? "Chưa rõ" : vnd(o.cashback)}</span>
        <small>Mua {o.date}</small><span className={`o-st ${o.status}`}>{STATUS[o.status]}</span>
        <span className="o-bar" aria-hidden="true">{o.steps.map((s, i) => <i key={i} className={s.state === "wait" && i > now ? "later" : s.state} />)}</span>
      </span>, body: <>
      <ol className="o-steps">{o.steps.map((s, i) => <li key={i} className={s.state === "wait" && i > now ? "later" : s.state}><i aria-hidden="true">{s.state === "done" ? <Icon name="check" size={13} /> : s.state === "stop" ? <Icon name="close" size={13} /> : null}</i>{s.text}</li>)}</ol>
      {o.status === "waiting" ? <p className="fine">Đây là số tạm tính. Sàn điều chỉnh hoa hồng, hoặc đơn bị huỷ, trả hàng thì số này đổi theo.</p> : null}
      <p className="fine">Mã đơn {o.code}{o.link_code ? <> · Mã link <b>{o.link_code}</b></> : null}</p>
      <Link className="btn soft inline" href={`/vi/ho-tro?loai=amount${o.link_code ? `&ma=${encodeURIComponent(o.link_code)}` : ""}`} prefetch={false}>Nhờ kiểm tra đơn này</Link>
      </> }
  );
}

export default async function OrdersPage({ searchParams }: { searchParams: Promise<{ trang?: string }> }) {
  const { trang } = await searchParams;
  const data = await wallet<Orders>("orders", Math.min(1000, Math.max(1, Number.parseInt(trang ?? "1", 10) || 1)));
  if (!data) return <WalletClosed />;
  const { stats } = data;
  return (
    <>
      <h1 className="h1">Đơn hàng</h1>
      {stats.total ? (
        <>
          <dl className="o-sum">
            <div><dt>Đơn đã ghi nhận</dt><dd>{stats.total}</dd></div>
            <div><dt>Hoàn tạm tính</dt><dd>{vnd(stats.estimated)}</dd></div>
            <div><dt>Đã vào ví</dt><dd>{vnd(stats.in_wallet)}</dd></div>
          </dl>
          <Folds key={data.page} items={data.orders.map(fold)} />
          <Pager page={data.page} total={stats.total} per={data.per} path="/vi/don-hang" />
          <p className="hint">Bấm vào đơn để xem tiến trình. Đơn mới thường hiện sau khoảng 1 ngày. Quá 2 ngày chưa thấy thì <Link href="/vi/ho-tro?loai=missing" prefetch={false}><b>báo cho shop</b></Link>.</p>
        </>
      ) : (
        <section className="panel"><h2>Chưa có đơn nào</h2>
          <p className="hint">Đơn mua qua link có hoàn sẽ hiện ở đây sau khoảng 1 ngày. Món đã có trong giỏ thì xoá đi, mở lại bằng link vừa tạo rồi mới thêm vào giỏ.</p>
          <Link className="btn main inline" href="/vi" prefetch={false}>Tạo link mua có hoàn</Link></section>
      )}
    </>
  );
}
