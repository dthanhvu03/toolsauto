import type { Metadata } from "next";
import { Banknote, CircleX, Clock, Hourglass, Link2, ListChecks, Route, ShoppingBag } from "lucide-react";
import Link from "next/link";
import { Band, Rules, Steps } from "@/components/Info";
import { getInfo } from "@/lib/api";
import { vnd } from "@/lib/format";

export const revalidate = 60;
const BAD = ["lost", "cancelled"]; // kết cục không có tiền hoàn: đã nêu ở mục «Khi nào không được hoàn»
const TITLE = "Mua Shopee, TikTok Shop được hoàn tiền";
const LEAD = "Mua như bình thường, nhận lại một phần tiền.";
export const metadata: Metadata = { title: TITLE, description: LEAD, alternates: { canonical: "/hoan-tien" } };

export default async function CashbackPage() {
  const info = await getInfo();
  return (
    <main>
      <Band eyebrow="Hoàn tiền" title={TITLE} lead={LEAD} />
      <div className="wrap page narrow info">
        <Steps title="4 bước nhận tiền" icons={[Link2, ShoppingBag, Hourglass, Banknote]} rows={[
          ["Dán link món", "Web báo số hoàn dự kiến."],
          ["Mua bằng link đó", "Giá không đổi."],
          ["Chờ sàn trả hoa hồng", "Thường 3–7 ngày sau khi đơn hoàn thành, có thể lâu hơn."],
          ["Rút về ngân hàng", `Từ ${vnd(info?.min_withdraw ?? 10000)}, không phí.`],
        ]} />
        <Link className="btn main big inline" href="/vi" prefetch={false}>Tạo link mua có hoàn</Link>
        <Rules icon={ListChecks} title="Trước khi đặt hàng" rows={[
          "Món có sẵn trong giỏ: xoá, mở lại bằng link vừa tạo, rồi thêm lại.",
          "Mỗi lần mua tạo một link mới.",
          "Mở link rồi thì đừng bấm sang quảng cáo, livestream hay link khác.",
        ]} />
        <Rules no icon={CircleX} title="Khi nào không được hoàn" rows={[
          "Đơn huỷ, trả hàng, hoặc sàn không trả hoa hồng.",
          "Mua ngoài link có hoàn, kể cả link lấy mã.",
        ]} />
        <p className="hint wide">Số hoàn là dự kiến, số thật theo hoa hồng sàn trả.</p>
        <section className="panel wide"><h2><span className="td-ic"><Route size={20} aria-hidden="true" /></span>Các bước của đơn</h2>
          <ol className="flow-list">{(info?.statuses ?? []).filter((s) => !BAD.includes(s.key)).map((s) => (
            <li key={s.key}><b>{s.label}</b>{s.eta ? <small><Clock size={14} aria-hidden="true" />{s.eta}</small> : null}</li>
          ))}</ol>
          <div className="links"><Link className="btn main" href="/vi/don-hang" prefetch={false}>Xem đơn của tôi</Link><Link className="btn ghost" href="/tra-cuu">Tra bằng mã</Link></div>
        </section>
      </div>
    </main>
  );
}
