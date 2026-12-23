import type { Metadata } from "next";
import { Band, BotButton, Rules, Steps } from "@/components/Info";
import { getInfo } from "@/lib/api";
import { vnd } from "@/lib/format";

export const revalidate = 600; // số liệu chi trả cập nhật 10 phút một lần
const TITLE = "Có đáng tin không?";
const LEAD = "Tình hình chi trả, cách khiếu nại, và cách giữ dữ liệu của bạn.";
export const metadata: Metadata = { title: TITLE, description: LEAD, alternates: { canonical: "/tin-cay" } };

function span(seconds: number): string {
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} phút`;
  return minutes < 48 * 60 ? `${Math.round(minutes / 60)} giờ` : `${Math.round(minutes / 1440)} ngày`;
}

export default async function TrustPage() {
  const info = await getInfo();
  const t = info?.trust;
  const facts: React.ReactNode[] = t ? [
    <>Đã chuyển tiền hoàn cho <b>{t.paid_users}</b> khách, qua {t.payouts} lần rút.</>,
    ...(t.last_paid ? [<>Lần chuyển gần nhất: <b>{t.last_paid.split("-").reverse().join("/")}</b>.</>] : []),
    <>Từ lúc gửi yêu cầu rút tới khi chuyển xong: trung vị <b>{span(t.median_seconds)}</b>, lâu nhất <b>{span(t.max_seconds)}</b>. Điều khoản ghi 3–7 ngày làm việc.</>,
    ...(t.payouts < 10 ? ["Số lần rút còn ít nên thời gian trên chưa đại diện cho mọi lần sau."] : []),
  ] : ["Chưa đọc được số liệu chi trả, bạn quay lại sau ít phút nhé."];
  facts.push(`Thời gian từ lúc đơn hoàn thành tới khi tiền vào ví: chưa đủ số liệu để công bố. ${info?.wait ?? ""}`);
  if (info?.proof) facts.push(`${info.proof.users} người đã dùng bot, ${info.proof.links} link mua đã tạo, ${info.proof.orders} đơn hợp lệ đã ghi nhận.`);
  return (
    <main>
      <Band eyebrow="Tin cậy" title={TITLE} lead={LEAD} />
      <div className="wrap page narrow">
        <Rules title="Số liệu chi trả" rows={facts} />
        <p className="hint">Số lấy từ dữ liệu của bot, cập nhật 10 phút một lần.</p>
        <Rules title="Tiền hoàn từ đâu" rows={[
          "Bạn mua qua link có hoàn (tạo trên web hoặc trong bot), sàn trả hoa hồng giới thiệu cho người vận hành, shop chia lại một phần cho bạn.",
          `Đơn huỷ, trả hàng hoặc không có hoa hồng thì không có tiền hoàn. ${info?.not_promise ?? ""}`,
          `Rút từ ${vnd(info?.min_withdraw ?? 10000)}, không thu phí. Tài khoản nhận tiền phải đứng tên bạn.`,
        ]} />
        <Steps title="Không thấy đơn, hoặc số hoàn chưa đúng?" rows={[
          ["Chờ khoảng 1 ngày", "Sàn thường báo đơn về sau khoảng 1 ngày kể từ lúc đặt."],
          ["Chuẩn bị thông tin", "Mã đơn, ngày đặt và Mã link bot đã gửi. Đừng gửi mật khẩu, OTP hay số thẻ."],
          ["Gửi yêu cầu trong bot", "Nên gửi sớm, khi sàn còn giữ dữ liệu đơn. Mỗi yêu cầu có số để theo dõi."],
          ["Nhận trả lời trong bot", "Việc cần sàn kiểm tra có thể lâu hơn nên chưa hứa được số ngày cụ thể."],
        ]} />
        <BotButton href={info?.links.support ?? ""} label="Gửi khiếu nại trong bot" />
        <Rules title="Dữ liệu cá nhân" rows={[
          "Bot lưu tài khoản chat, link món, trạng thái đơn; khi rút tiền thì thêm ngân hàng, số tài khoản và tên chủ tài khoản.",
          "Chỉ người vận hành xem được, dùng để tính và chuyển tiền hoàn. Không bán dữ liệu.",
          "Bạn có thể yêu cầu xem, sửa hoặc xoá dữ liệu ở mục Hỗ trợ trong bot.",
          "Điều khoản đầy đủ: gõ /dieukien trong bot.",
        ]} />
        <Rules title="Ai vận hành" rows={[
          ...(info?.contact ?? []).map((c) => <>{c.label}: <b>{c.value}</b></>),
          "Bot không phải dịch vụ của Shopee hay TikTok và không đại diện hai sàn này.",
          "Hỗ trợ: mục Hỗ trợ trong bot.",
        ]} />
      </div>
    </main>
  );
}
