import type { Metadata } from "next";
import Link from "next/link";
import { BotPanel } from "@/components/BotPanel";
import { LoginButtons } from "@/components/LoginButtons";
import { LogoutButton } from "@/components/LogoutButton";
import { getMe, type Me } from "@/lib/account";
import { getInfo } from "@/lib/api";
import { vnd } from "@/lib/format";
import { loginConfig } from "@/lib/login-config";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Ví hoàn tiền của bạn", robots: { index: false, follow: false }, alternates: { canonical: "/vi" } };
type Props = { searchParams: Promise<{ link?: string }> };

const STATUS: Record<string, string> = {
  pending: "Chờ đơn hoàn thành", holding: "Đơn xong, chờ vào ví", available: "Đã vào ví", cancelled: "Huỷ / trả hàng",
  requested: "Đang rút", paid: "Đã rút",
};
const CHANNEL: Record<Me["channel"], string> = { telegram: "Telegram", zalo: "Zalo", web_google: "Google" };
const REQUEST: Record<string, string> = { requested: "Đã gửi, chờ duyệt", approved_for_payment: "Đã duyệt, chờ chuyển", processing: "Đang chuyển",
  sent_unconfirmed: "Đã chuyển, chờ ngân hàng báo", under_review: "Đang kiểm tra", needs_review: "Đang kiểm tra" };
const day = (iso: string | null) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "");

export default async function WalletPage({ searchParams }: Props) {
  const [{ link = "" }, me, info] = await Promise.all([searchParams, getMe(), getInfo()]);
  if (me === null || me === "closed") {
    const { googleClientId, telegramBot, botUrl } = await loginConfig();
    return (
      <main>
        <section className="band"><div className="wrap band-row">
          <span className="eyebrow">Ví hoàn tiền</span>
          <h1>Ví hoàn tiền <em>ngay trên web</em></h1>
          <p>Xem tiền hoàn, đơn đang chờ và rút về ngân hàng. Chung ví với bot: đăng nhập cùng tài khoản là thấy số cũ.</p>
        </div></section>
        <div className="wrap page narrow"><section className="panel login-card">
          {me === "closed" ? (
            <><p className="hint bad">Ví trên web đang tạm đóng. Bạn vẫn xem ví và rút tiền trong bot như thường.</p>
              {botUrl ? <a className="btn main big" href={`${botUrl}?start=web`} target="_blank" rel="noopener">Mở ví trong bot</a> : null}</>
          ) : (
            <><LoginButtons googleClientId={googleClientId} telegramBot={telegramBot} next={link ? `/vi?link=${encodeURIComponent(link)}` : "/vi"} />
              <p className="fine">Dùng bot Zalo? Gõ <code>web</code> trong bot để nhận link đăng nhập. <Link href="/dang-nhap">Thêm cách đăng nhập</Link></p></>
          )}
        </section></div>
      </main>
    );
  }
  const w = me.wallet;
  return (
    <main>
      <section className="band"><div className="wrap band-row">
        <span className="eyebrow">Ví hoàn tiền · {CHANNEL[me.channel]}</span>
        <h1>Có thể rút <em>{vnd(w.withdrawable)}</em></h1>
        <p>{w.enabled ? `Rút từ ${vnd(w.min_withdraw)}, không thu phí. Chủ shop chuyển khoản tay, không có chuyển tự động.` : "Ví đang ở chế độ xem: đơn và tiền hoàn vẫn ghi đủ, rút tiền mở lại sau."}</p>
        <div className="wallet-stats">
          <span><b>{vnd(w.pending)}</b> đang chờ</span>
          <span><b>{vnd(w.requested)}</b> đang rút</span>
          <span><b>{vnd(w.paid)}</b> đã nhận</span>
        </div>
      </div></section>
      <div className="wrap page narrow">
        {me.notices.length ? (
          <section className="panel notices" aria-label="Thông báo"><h2>Thông báo mới</h2>
            {me.notices.map((n, i) => <div key={i} className="notice"><small>{day(n.at)}</small><div dangerouslySetInnerHTML={{ __html: n.html }} /></div>)}
          </section>
        ) : null}
        {me.open_request ? <p className="hint"><b>Yêu cầu rút {vnd(me.open_request.amount)}:</b> {REQUEST[me.open_request.status] ?? me.open_request.status}.</p> : null}
        <BotPanel start={link} />
        <section className="panel">
          <h2>Đơn gần đây</h2>
          {me.entries.length ? (
            <ul className="entries">{me.entries.map((e, i) => (
              <li key={i}><span className="e-name">{e.item || "Đơn hàng"}</span><span className={`e-st ${e.status}`}>{STATUS[e.status] ?? e.status}</span>
                <b>{vnd(e.cashback)}</b><small>{day(e.at)}</small></li>
            ))}</ul>
          ) : <p className="hint">Chưa có đơn. Dán link món vào ô phía trên để lấy link mua có hoàn.</p>}
          <p className="fine">{info?.wait} {info?.not_promise}</p>
        </section>
        <div className="account-row">
          {me.bank ? <span>Nhận tiền: {me.bank.name} {me.bank.masked}</span> : <span>Chưa có tài khoản nhận tiền: bấm «👛 Ví và rút tiền».</span>}
          <LogoutButton />
        </div>
      </div>
    </main>
  );
}
