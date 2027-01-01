import type { Metadata } from "next";
import { BadgeCheck } from "lucide-react";
import Link from "next/link";
import { InviteCodeForm, InviteShare } from "@/components/Invite";
import { WalletClosed } from "@/components/WalletClosed";
import { vnd } from "@/lib/format";
import { wallet, type Invite } from "@/lib/wallet";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Mời bạn", robots: { index: false, follow: false } };

export default async function InvitePage() {
  const i = await wallet<Invite>("invite");
  if (!i) return <WalletClosed />;
  if (!i.enabled) return <section className="panel"><h2>Mời bạn đang tạm nghỉ</h2><p className="hint">Thưởng đã ghi nhận vẫn được giữ trong ví của bạn.</p></section>;
  return (
    <>
      <h1 className="h1">Mời bạn</h1>
      <div className="vs-two">
        <div className="vs-col">
          <section className="panel inv">
            <h2>Nhận {i.percent}% hoa hồng mỗi đơn của bạn bè</h2>
            <p className="hint">Trong {i.months} tháng đầu. Bạn bè vẫn nhận đủ tiền hoàn, không bị trừ.</p>
            <InviteShare link={i.link} />
            <p className="inv-other">Bạn bè dùng bot? <a href={i.telegram} target="_blank" rel="noopener"><b>Link Telegram</b></a>, hoặc nhắn <code>ref {i.code}</code> cho bot Zalo.</p>
          </section>
          <dl className="o-sum">
            <div><dt>Đã mời</dt><dd>{i.invited} người</dd></div>
            <div><dt>Thưởng đang chờ</dt><dd>{vnd(i.waiting)}</dd></div>
            <div><dt>Đã vào ví</dt><dd>{vnd(i.in_wallet)}</dd></div>
          </dl>
        </div>
        <div className="vs-col">
          {i.joined ? <p className="form-note good inv-ok"><BadgeCheck size={18} aria-hidden="true" />Bạn đã nhận lời mời của bạn bè.</p>
            : i.can_join ? <section className="panel"><h2>Bạn được ai mời?</h2><p className="hint">Nhập mã trước khi tạo link mua đầu tiên.</p><InviteCodeForm /></section> : null}
          <section className="panel"><h2>Cách tính thưởng</h2>
            <ul className="dots">
              <li>Chỉ tính người mới: chưa tạo link nào và dùng chưa quá 7 ngày.</li>
              <li>Thưởng vào ví cùng lúc với đơn của bạn bè.</li>
              <li>Đơn huỷ hoặc trả hàng thì không có thưởng.</li>
              <li>Không tự mời mình, không mời chéo nhau.</li>
            </ul>
            <p className="hint"><Link href="/vi/dieu-khoan#moi_ban" prefetch={false}><b>Điều khoản mời bạn</b></Link></p></section>
        </div>
      </div>
    </>
  );
}
