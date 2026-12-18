import type { Metadata } from "next";
import Link from "next/link";
import { ActButton } from "@/components/ActButton";
import { BotPanel } from "@/components/BotPanel";
import { Icon } from "@/components/Icon";
import { InstallItem } from "@/components/Install";
import { PushToggle } from "@/components/PushToggle";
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
  const short = w.withdrawable > 0 && w.withdrawable < w.min_withdraw ? w.min_withdraw - w.withdrawable : 0;
  return (
    <main className="vi">
      <section className="band vi-band"><div className="wrap vi-head">
        <div className="vi-bal">
          <span className="eyebrow">Ví hoàn tiền</span>
          <p className="vi-label">Có thể rút</p>
          <h1>{vnd(w.withdrawable)}</h1>
          <p className="vi-sub">{!w.enabled ? "Ví đang ở chế độ xem: đơn và tiền hoàn vẫn ghi đủ, rút tiền mở lại sau."
            : short ? `Còn ${vnd(short)} nữa là rút được (rút từ ${vnd(w.min_withdraw)}).`
            : `Rút từ ${vnd(w.min_withdraw)}, không thu phí. Chủ shop chuyển khoản tay, không có chuyển tự động.`}</p>
          <div className="vi-cta">
            {w.enabled ? <ActButton data="u:p:wallet" label="Ví và rút tiền" className="btn mint big"><Icon name="wallet" />Rút tiền</ActButton> : null}
            <ActButton data="u:p:orders" label="Đơn hàng" className="btn onnavy big"><Icon name="bag" />Xem đơn</ActButton>
          </div>
        </div>
        <div className="vi-side-head">
          <dl className="vi-stats">
            <div><dt>Đang chờ</dt><dd>{vnd(w.pending)}</dd><small>đơn chưa hoàn thành</small></div>
            <div><dt>Đang rút</dt><dd>{vnd(w.requested)}</dd><small>chờ chuyển khoản</small></div>
            <div><dt>Đã nhận</dt><dd>{vnd(w.paid)}</dd><small>đã về tài khoản</small></div>
          </dl>
          <div className="vi-acct">
            <span className="vi-chan">Đăng nhập bằng {CHANNEL[me.channel]}</span>
            <span>{me.bank ? <>Nhận tiền: <b>{me.bank.name} {me.bank.masked}</b></> : "Chưa có tài khoản nhận tiền"}</span>
            <LogoutButton />
          </div>
        </div>
      </div></section>

      <div className="wrap vi-grid">
        <div className="vi-main">
          {me.open_request ? (
            <p className="vi-alert"><Icon name="check" /><span><b>Yêu cầu rút {vnd(me.open_request.amount)}:</b> {REQUEST[me.open_request.status] ?? me.open_request.status}.</span></p>
          ) : null}
          {me.notices.length ? (
            <section className="panel notices" aria-label="Thông báo"><h2>Thông báo mới</h2>
              {me.notices.map((n, i) => <div key={i} className="notice"><small>{day(n.at)}</small><div dangerouslySetInnerHTML={{ __html: n.html }} /></div>)}
            </section>
          ) : null}
          <BotPanel start={link} />
        </div>

        <aside className="vi-aside">
          <section className="panel">
            <h2>Đơn gần đây</h2>
            {me.entries.length ? (
              <ul className="entries">{me.entries.map((e, i) => (
                <li key={i}><span className="e-name">{e.item || "Đơn hàng"}</span><span className={`e-st ${e.status}`}>{STATUS[e.status] ?? e.status}</span>
                  <b>{vnd(e.cashback)}</b><small>{day(e.at)}</small></li>
              ))}</ul>
            ) : <p className="hint">Chưa có đơn. Đơn mua qua link bot sẽ hiện ở đây sau khi sàn ghi nhận.</p>}
          </section>
          {me.push_key ? <PushToggle vapidKey={me.push_key} /> : null}
          <InstallItem panel />
          <section className="panel vi-how">
            <h2>Tiền hoàn đi thế nào</h2>
            <ol>
              <li><b>Mua qua link bot</b><span>Đơn hiện ở «Đang chờ».</span></li>
              <li><b>Nhận hàng, không trả hàng</b><span>Sàn trả hoa hồng, tiền vào «Có thể rút».</span></li>
              <li><b>Rút về ngân hàng</b><span>Từ {vnd(w.min_withdraw)}, không phí.</span></li>
            </ol>
            <p className="fine">{info?.wait} {info?.not_promise}</p>
          </section>
        </aside>
      </div>
    </main>
  );
}
