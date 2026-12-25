import { BadgeCheck, ChartNoAxesColumn, ClipboardList, Coins, Hourglass, MessageCircle, ShieldCheck, Store } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Band, Facts, Rules, Steps } from "@/components/Info";
import { getInfo } from "@/lib/api";
import { vnd } from "@/lib/format";

export const revalidate = 600; // số liệu chi trả cập nhật 10 phút một lần
const TITLE = "Có đáng tin không?";
const LEAD = "Tình hình chi trả, cách khiếu nại, và cách giữ dữ liệu của bạn.";
export const metadata: Metadata = { title: TITLE, description: LEAD, alternates: { canonical: "/tin-cay" } };

const vn = (n: number) => n.toLocaleString("vi-VN");
function span(seconds: number): string {
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} phút`;
  return minutes < 48 * 60 ? `${Math.round(minutes / 60)} giờ` : `${Math.round(minutes / 1440)} ngày`;
}

export default async function TrustPage() {
  const info = await getInfo();
  const t = info?.trust;
  const facts: [string, string][] = [
    ...(t ? [["Khách đã nhận tiền", String(t.paid_users)], ["Thời gian chuyển thường gặp", span(t.median_seconds)], ["Lâu nhất", span(t.max_seconds)],
      ...(t.last_paid ? [[`Lần chuyển gần nhất (${t.last_paid.slice(0, 4)})`, `${t.last_paid.slice(8, 10)}/${t.last_paid.slice(5, 7)}`]] : [])] as [string, string][] : []),
    ...(info?.proof ? [["Người đã dùng", vn(info.proof.users)], ["Link mua đã tạo", vn(info.proof.links)], ["Đơn đã ghi nhận", vn(info.proof.orders)]] as [string, string][] : []),
  ];
  const notes: string[] = [
    ...(t ? [`Thời gian chuyển tính từ lúc gửi yêu cầu rút, trên ${t.payouts} lần rút.${t.payouts < 10 ? " Số lần còn ít nên chưa đại diện cho mọi lần sau." : ""} Điều khoản ghi 3–7 ngày làm việc.`]
      : ["Chưa đọc được số liệu chi trả, bạn quay lại sau ít phút nhé."]),
    `Thời gian từ lúc đơn hoàn thành tới khi tiền vào ví: chưa đủ số liệu để công bố. ${info?.wait ?? ""}`,
    "Số lấy từ dữ liệu của shop, cập nhật 10 phút một lần.",
  ];
  return (
    <main>
      <Band eyebrow="Tin cậy" title={TITLE} lead={LEAD} />
      <div className="wrap page narrow info">
        <section className="panel wide"><h2><span className="td-ic"><ChartNoAxesColumn size={20} aria-hidden="true" /></span>Số liệu chi trả</h2>
          {facts.length ? <Facts rows={facts} /> : null}
          {notes.map((n) => <p key={n} className="fine">{n}</p>)}</section>
        <Rules icon={Coins} title="Tiền hoàn từ đâu" rows={[
          "Bạn mua qua link có hoàn (tạo trên web hoặc trong bot), sàn trả hoa hồng giới thiệu cho người vận hành, shop chia lại một phần cho bạn.",
          `Đơn huỷ, trả hàng hoặc không có hoa hồng thì không có tiền hoàn. ${info?.not_promise ?? ""}`,
          `Rút từ ${vnd(info?.min_withdraw ?? 10000)}, không thu phí. Tài khoản nhận tiền phải đứng tên bạn.`,
        ]} />
        <Steps title="Không thấy đơn, hoặc số hoàn chưa đúng?" icons={[Hourglass, ClipboardList, MessageCircle, BadgeCheck]} rows={[
          ["Chờ khoảng 1 ngày", "Sàn thường báo đơn về sau khoảng 1 ngày kể từ lúc đặt."],
          ["Chuẩn bị thông tin", "Mã đơn, ngày đặt và mã link (xem trong trang Đơn hàng). Đừng gửi mật khẩu, OTP hay số thẻ."],
          ["Gửi yêu cầu ở trang Hỗ trợ", "Nên gửi sớm, khi sàn còn giữ dữ liệu đơn. Mỗi yêu cầu có số để theo dõi."],
          ["Nhận trả lời ngay ở đó", "Việc cần sàn kiểm tra có thể lâu hơn nên chưa hứa được số ngày cụ thể."],
        ]} />
        <div className="links wide"><Link className="btn main" href="/vi/ho-tro" prefetch={false}>Gửi yêu cầu hỗ trợ</Link>{info?.links.support ? <a className="btn ghost" href={info.links.support} target="_blank" rel="noopener">Gửi trong bot Telegram</a> : null}</div>
        <Rules icon={ShieldCheck} title="Dữ liệu cá nhân" rows={[
          "Shop lưu tài khoản đăng nhập, link món, trạng thái đơn; khi rút tiền thì thêm ngân hàng, số tài khoản và tên chủ tài khoản.",
          "Chỉ người vận hành xem được, dùng để tính và chuyển tiền hoàn. Không bán dữ liệu.",
          <>Bạn có thể yêu cầu xem, sửa hoặc xoá dữ liệu ở <Link href="/vi/ho-tro?loai=privacy" prefetch={false}><b>trang Hỗ trợ</b></Link>.</>,
          <>Xem đầy đủ ở <Link href="/vi/dieu-khoan" prefetch={false}><b>trang Điều khoản</b></Link>.</>,
        ]} />
        <Rules icon={Store} title="Ai vận hành" rows={[
          ...(info?.contact ?? []).map((c) => <>{c.label}: <b>{c.value}</b></>),
          "Bot không phải dịch vụ của Shopee hay TikTok và không đại diện hai sàn này.",
          <>Cần liên hệ: <Link href="/vi/ho-tro" prefetch={false}><b>trang Hỗ trợ</b></Link>.</>,
        ]} />
      </div>
    </main>
  );
}
