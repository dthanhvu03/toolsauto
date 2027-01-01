import type { Metadata } from "next";
import { Banknote, Link2, ShoppingBag } from "lucide-react";
import Link from "next/link";
import { Steps } from "@/components/Info";
import { InviteJoin, InviteRemember } from "@/components/Invite";
import { LoginButtons } from "@/components/LoginButtons";
import { Toasts } from "@/components/Toasts";
import { channel, session } from "@/lib/account";
import { INVITE_CODE, INVITE_WHY } from "@/lib/invite";
import { loginConfig } from "@/lib/login-config";
import type { Invite } from "@/lib/wallet";

// Trang mở từ link mời «/vi/moi?ma=ABC234». Mã nằm ở tham số (không ở đường dẫn) để GA không nhận được mã (lib/track.ts).
export const dynamic = "force-dynamic";
const TITLE = "Bạn bè mời bạn mua hàng có hoàn tiền";
const LEAD = "Mua Shopee, TikTok Shop như bình thường, nhận lại một phần tiền.";
export const metadata: Metadata = { title: TITLE, description: LEAD, robots: { index: false, follow: false },
  openGraph: { title: TITLE, description: LEAD, images: [{ url: "/pwa/icon-512.png", width: 512, height: 512 }] } };
type Props = { searchParams: Promise<{ ma?: string | string[] }> };

function Member({ i, code }: { i: Invite | null; code: string }) {
  if (!i) return <><h2>Chưa kiểm tra được lời mời</h2><p className="hint">Bạn tải lại trang sau ít phút nhé.</p></>;
  if (!i.enabled) return <><h2>Mời bạn đang tạm nghỉ</h2><p className="hint">Bạn vẫn mua và nhận hoàn tiền như thường.</p></>;
  if (i.code === code) return <><h2>Đây là link mời của bạn</h2><p className="hint">Gửi link này cho bạn bè nhé.</p><Link className="btn main big" href="/vi/moi-ban" prefetch={false}>Xem trang Mời bạn</Link></>;
  if (i.joined) return <><h2>Đã nhận lời mời</h2><p className="hint">Giờ bạn dán link món để lấy link mua có hoàn.</p><Link className="btn main big" href="/vi" prefetch={false}>Tạo link mua có hoàn</Link></>;
  if (i.can_join) return <><h2>Nhận lời mời của bạn bè</h2><p className="hint">Bạn nhận đủ tiền hoàn, không bị trừ gì.</p><InviteJoin code={code} /></>;
  return <><h2>Bạn đã là khách của Mộc Deal</h2><p className="hint">{INVITE_WHY.old_user} Bạn vẫn được hoàn tiền như thường.</p><Link className="btn main big" href="/vi" prefetch={false}>Mở ví của tôi</Link></>;
}

export default async function InviteLanding({ searchParams }: Props) {
  const [{ ma }, token] = await Promise.all([searchParams, session()]);
  const code = typeof ma === "string" && INVITE_CODE.test(ma) ? ma.toUpperCase() : "";
  const res = token ? await channel("GET", "/wallet/invite", undefined, token) : null;
  const guest = !res || res.status === 401;
  const { googleClientId, telegramBot, telegramBotId } = await loginConfig();
  return (
    <main className="login-split">
      <section className="band"><div className="wrap band-row">
        <span className="eyebrow">{code ? "Lời mời từ bạn bè" : "Link mời chưa đúng"}</span>
        <h1>Mua Shopee, TikTok Shop <em>được hoàn tiền</em></h1>
        <p>{code ? "Mua như bình thường, nhận lại một phần tiền." : "Bạn nhờ người gửi chép lại link. Trong lúc chờ, bạn vẫn dùng được như thường."}</p>
      </div></section>
      <div className="wrap page narrow">
        {code ? <InviteRemember code={code} /> : null}
        <section className="panel login-card">
          {guest ? <><h2>Đăng nhập để bắt đầu</h2>
            <LoginButtons googleClientId={googleClientId} telegramBot={telegramBot} telegramBotId={telegramBotId} next={code ? `/vi/moi?ma=${code}` : "/vi"} /></>
            : code ? <Member i={res.status === 200 ? (res.data as Invite) : null} code={code} />
            : <><h2>Bạn đang đăng nhập</h2><Link className="btn main big" href="/vi" prefetch={false}>Mở ví của tôi</Link></>}
        </section>
        <Steps rows={[
          ["Dán link món", "Web báo số hoàn dự kiến."],
          ["Mua bằng link web tạo", "Món có sẵn trong giỏ: xoá, mở lại bằng link đó, rồi thêm lại."],
          ["Nhận tiền hoàn", "Vào ví khi sàn trả hoa hồng, rút về ngân hàng không phí."],
        ]} icons={[Link2, ShoppingBag, Banknote]} />
        <Link className="btn ghost" href="/">Xem deal hôm nay trước</Link>
      </div>
      <Toasts />
    </main>
  );
}
