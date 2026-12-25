import type { Metadata } from "next";
import Link from "next/link";
import { BankForm } from "@/components/BankForm";
import { PayoutSteps } from "@/components/PayoutSteps";
import { WalletClosed } from "@/components/WalletClosed";
import { WithdrawForm } from "@/components/WithdrawForm";
import { vnd } from "@/lib/format";
import { day, wallet, type Withdraw } from "@/lib/wallet";
import { PAYOUT_PAID, PAYOUT_STATUS, WITHDRAW_WHY } from "@/lib/wallet-text";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Rút tiền hoàn", robots: { index: false, follow: false } };

export default async function WithdrawPage() {
  const w = await wallet<Withdraw>("withdraw");
  if (!w) return <WalletClosed />;
  const open = w.history.find((h) => h.open);
  const lack = Math.max(0, w.min_withdraw - w.withdrawable);
  return (
    <>
      <h1 className="h1">Rút tiền</h1>
      <div className="vs-two">
        <div className="vs-col">
          <section className="panel wd-card" aria-label="Rút tiền">
            <span className="wd-label">Có thể rút</span>
            <p className="wd-amount">{vnd(Math.max(0, w.withdrawable))}</p>
            {w.withdrawable < 0 ? <p className="form-note">Sàn đã giảm hoặc huỷ hoa hồng của đơn bạn rút trước đó, còn {vnd(-w.withdrawable)}. Đơn sau bù vào trước.</p> : null}
            {open ? (
              <div className="wd-open"><b>Yêu cầu rút {vnd(open.amount)}: {(PAYOUT_STATUS[open.status] ?? "đang xử lý").toLowerCase()}</b>
                <PayoutSteps status={open.status} />
                <span>Về {open.bank}. Shop kiểm tra tên người nhận rồi chuyển khoản tay, thường 3 đến 7 ngày làm việc.</span>
                {open.note ? <span>Nội dung chuyển khoản: <b>{open.note}</b></span> : null}</div>
            ) : !w.blocked && w.bank ? <WithdrawForm amount={w.amount} withdrawable={w.withdrawable} bank={w.bank} /> : (
              <div className="wd-why">
                <p>{w.blocked === "below_min" ? `Còn ${vnd(lack)} nữa là rút được (rút từ ${vnd(w.min_withdraw)}). Tiền hoàn cộng dần khi sàn trả hoa hồng các đơn sau.` : WITHDRAW_WHY[w.blocked ?? ""] ?? WITHDRAW_WHY.disabled}</p>
                {w.wait_until ? <p>Rút được từ <b>{day(w.wait_until)}</b>. Cần sớm hơn thì <Link href="/vi/ho-tro?loai=other" prefetch={false}>nhắn hỗ trợ</Link> để xác minh.</p> : null}
                {w.blocked === "terms" ? <Link className="btn main" href="/vi/dieu-khoan" prefetch={false}>Đọc và đồng ý điều khoản</Link> : null}
                {w.blocked === "below_min" ? <Link className="btn soft" href="/vi/don-hang" prefetch={false}>Xem đơn đang chờ</Link> : null}
              </div>
            )}
          </section>
          {w.enabled ? <section className="panel" id="tai-khoan"><h2>Tài khoản nhận tiền</h2><BankForm banks={w.banks} saved={w.bank} open={!!open} /></section> : null}
        </div>
        <div className="vs-col">
          <section className="panel"><h2>Lịch sử rút</h2>
            {w.history.length ? <ul className="entries">{w.history.map((h, i) => (
              <li key={i}><span className="e-name">{h.bank}</span><b>{vnd(h.amount)}</b>
                <span className={`e-st${PAYOUT_PAID.includes(h.status) ? " available" : ""}`}>{PAYOUT_STATUS[h.status] ?? h.status}</span><small>{day(h.at)}</small></li>))}</ul>
              : <p className="hint">Bạn chưa rút lần nào.</p>}
          </section>
          <section className="panel"><h2>Quy định rút</h2>
            <ul className="dots">
              <li>Rút từ {vnd(w.min_withdraw)}, không thu phí.</li>
              {w.limits ? <li>Tối đa {vnd(w.limits.once)} mỗi lần, {vnd(w.limits.day)} mỗi ngày, {vnd(w.limits.month)} mỗi tháng.</li> : null}
              <li>Tiền vào «Có thể rút» khi sàn trả hoa hồng của đơn, thường vài tuần sau khi đơn hoàn thành.</li>
              <li>Mỗi lần chỉ có một yêu cầu rút đang chờ.</li>
            </ul></section>
        </div>
      </div>
    </>
  );
}
