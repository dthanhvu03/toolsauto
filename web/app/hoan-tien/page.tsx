import type { Metadata } from "next";
import Link from "next/link";
import { Band, BotButton, Rules, Steps } from "@/components/Info";
import { getInfo } from "@/lib/api";
import { vnd } from "@/lib/format";

export const revalidate = 60;
const TITLE = "Mua Shopee, TikTok Shop được hoàn tiền";
const LEAD = "Cách nhận tiền hoàn, thời gian chờ, và các trường hợp không được hoàn.";
export const metadata: Metadata = { title: TITLE, description: LEAD, alternates: { canonical: "/hoan-tien" } };

export default async function CashbackPage() {
  const info = await getInfo();
  const wait = info?.wait ?? "";
  return (
    <main>
      <Band eyebrow="Hoàn tiền" title={TITLE} lead={LEAD} />
      <div className="wrap page narrow">
        <Steps title="4 bước nhận tiền" rows={[
          ["Gửi link món cho bot", "Bot báo tên món và số hoàn dự kiến."],
          ["Mua bằng link bot gửi", "Giá món không đổi, thanh toán trên sàn như bình thường."],
          ["Chờ sàn trả hoa hồng", wait],
          ["Rút về ngân hàng", `Ví có từ ${vnd(info?.min_withdraw ?? 10000)} là gửi được yêu cầu rút. Không thu phí.`],
        ]} />
        <BotButton href={info?.links.bot ?? ""} label="Mở bot" />
        <Rules title="Trước khi đặt hàng" rows={[
          "Món đã có trong giỏ: xoá đi, mở lại bằng link bot rồi mới thêm vào giỏ.",
          "Mỗi lần mua, lấy link mới từ bot.",
          "Sau khi mở link bot, đừng bấm sang quảng cáo, livestream hay link giới thiệu khác.",
        ]} />
        <Rules title="Khi nào không được hoàn" rows={[
          "Đơn huỷ, trả hàng, hoặc sàn không trả hoa hồng cho đơn.",
          "Mua ngoài link bot, gồm cả link lấy mã trên web và nút «Mua trên Shopee».",
          info?.not_promise ?? "",
        ].filter(Boolean)} />
        <section className="panel"><h2>Các trạng thái của đơn</h2>
          <div className="faq">{(info?.statuses ?? []).map((s) => (
            <details key={s.key}><summary>{s.label}</summary><p>{s.next}{s.eta ? ` ${s.eta}.` : ""}</p></details>
          ))}</div>
          <Link className="btn ghost inline" href="/tra-cuu">Tra cứu đơn</Link>
        </section>
      </div>
    </main>
  );
}
