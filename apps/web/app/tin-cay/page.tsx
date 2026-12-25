import { BadgeCheck, ChartNoAxesColumn, ClipboardList, Coins, Hourglass, MessageCircle, ShieldCheck, Store } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Band, Facts, Rules, Steps } from "@/components/Info";
import { getInfo } from "@/lib/api";
import { vnd } from "@/lib/format";

export const revalidate = 600; // số liệu chi trả cập nhật 10 phút một lần
const TITLE = "Có đáng tin không?";
const LEAD = "Số liệu thật, cập nhật 10 phút một lần.";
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
    ...(t ? [["Khách đã nhận tiền", String(t.paid_users)], ["Thời gian chuyển thường gặp", span(t.median_seconds)],
      ...(t.last_paid ? [[`Lần chuyển gần nhất (${t.last_paid.slice(0, 4)})`, `${t.last_paid.slice(8, 10)}/${t.last_paid.slice(5, 7)}`]] : [])] as [string, string][] : []),
    ...(info?.proof ? [["Đơn đã ghi nhận", vn(info.proof.orders)]] as [string, string][] : []),
  ];
  const note = t ? `Tính trên ${t.payouts} lần rút, lâu nhất ${span(t.max_seconds)}.${t.payouts < 10 ? " Số lần còn ít nên chưa đại diện." : ""} Điều khoản ghi 3–7 ngày làm việc.`
    : "Chưa đọc được số liệu, bạn quay lại sau ít phút nhé.";
  return (
    <main>
      <Band eyebrow="Tin cậy" title={TITLE} lead={LEAD} />
      <div className="wrap page narrow info">
        <section className="panel wide"><h2><span className="td-ic"><ChartNoAxesColumn size={20} aria-hidden="true" /></span>Số liệu chi trả</h2>
          {facts.length ? <Facts rows={facts} /> : null}
          <p className="fine">{note}</p></section>
        <Rules icon={Coins} title="Tiền hoàn từ đâu" rows={[
          "Sàn trả hoa hồng, shop chia lại một phần cho bạn.",
          "Đơn huỷ, trả hàng thì không có tiền hoàn.",
          `Rút từ ${vnd(info?.min_withdraw ?? 10000)}, không phí, về tài khoản đứng tên bạn.`,
        ]} />
        <Steps title="Thiếu đơn hoặc sai số tiền?" icons={[Hourglass, ClipboardList, MessageCircle, BadgeCheck]} rows={[
          ["Chờ khoảng 1 ngày", "Sàn báo đơn về chậm."],
          ["Chuẩn bị mã đơn", "Kèm ngày đặt. Đừng gửi mật khẩu, OTP."],
          ["Gửi ở trang Hỗ trợ", "Càng sớm càng dễ kiểm tra."],
          ["Nhận trả lời", "Hiện ngay ở trang đó."],
        ]} />
        <div className="links wide"><Link className="btn main" href="/vi/ho-tro" prefetch={false}>Gửi yêu cầu hỗ trợ</Link>{info?.links.support ? <a className="btn ghost" href={info.links.support} target="_blank" rel="noopener">Gửi trong bot Telegram</a> : null}</div>
        <Rules icon={ShieldCheck} title="Dữ liệu cá nhân" rows={[
          "Lưu tài khoản đăng nhập, link, đơn; tài khoản ngân hàng khi bạn rút.",
          "Chỉ người vận hành xem được, không bán dữ liệu.",
          <>Xem, sửa, xoá: <Link href="/vi/ho-tro?loai=privacy" prefetch={false}><b>trang Hỗ trợ</b></Link>.</>,
          <>Chi tiết: <Link href="/vi/dieu-khoan" prefetch={false}><b>trang Điều khoản</b></Link>.</>,
        ]} />
        <Rules icon={Store} title="Ai vận hành" rows={[
          ...(info?.contact ?? []).map((c) => <>{c.label}: <b>{c.value}</b></>),
          "Không thuộc Shopee hay TikTok.",
          <>Cần liên hệ: <Link href="/vi/ho-tro" prefetch={false}><b>trang Hỗ trợ</b></Link>.</>,
        ]} />
      </div>
    </main>
  );
}
