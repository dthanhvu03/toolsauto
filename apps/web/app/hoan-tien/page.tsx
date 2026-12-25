import type { Metadata } from "next";
import { Banknote, CircleX, Clock, Hourglass, Link2, ListChecks, Route, ShoppingBag } from "lucide-react";
import Link from "next/link";
import { Band, Rules, Steps } from "@/components/Info";
import { getInfo } from "@/lib/api";
import { onWeb, vnd } from "@/lib/format";

export const revalidate = 60;
const BAD = ["lost", "cancelled"]; // hai kết cục không có tiền hoàn, tách khỏi dòng chảy của đơn
const TITLE = "Mua Shopee, TikTok Shop được hoàn tiền";
const LEAD = "Cách nhận tiền hoàn, thời gian chờ, và các trường hợp không được hoàn.";
export const metadata: Metadata = { title: TITLE, description: LEAD, alternates: { canonical: "/hoan-tien" } };

export default async function CashbackPage() {
  const info = await getInfo();
  const wait = info?.wait ?? "";
  return (
    <main>
      <Band eyebrow="Hoàn tiền" title={TITLE} lead={LEAD} />
      <div className="wrap page narrow info">
        <Steps title="4 bước nhận tiền" icons={[Link2, ShoppingBag, Hourglass, Banknote]} rows={[
          ["Dán link món, hoặc bấm «Mua có hoàn»", "Đăng nhập Google hoặc Telegram một lần. Web báo tên món và số hoàn dự kiến."],
          ["Mua bằng link vừa tạo", "Giá món không đổi, thanh toán trên sàn như bình thường."],
          ["Chờ sàn trả hoa hồng", wait],
          ["Rút về ngân hàng", `Ví có từ ${vnd(info?.min_withdraw ?? 10000)} là gửi được yêu cầu rút. Không thu phí.`],
        ]} />
        <Link className="btn main big inline" href="/vi" prefetch={false}>Tạo link mua có hoàn</Link>
        <Rules icon={ListChecks} title="Trước khi đặt hàng" rows={[
          "Món đã có trong giỏ: xoá đi, mở lại bằng link vừa tạo rồi mới thêm vào giỏ.",
          "Mỗi lần mua, tạo link mới.",
          "Sau khi mở link có hoàn, đừng bấm sang quảng cáo, livestream hay link giới thiệu khác.",
        ]} />
        <Rules no icon={CircleX} title="Khi nào không được hoàn" rows={[
          "Đơn huỷ, trả hàng, hoặc sàn không trả hoa hồng cho đơn.",
          "Mua ngoài link có hoàn, gồm cả link lấy mã trên web và dòng «Mua luôn, không nhận hoàn tiền».",
        ]} />
        {info?.not_promise ? <p className="hint wide">{info.not_promise}</p> : null}
        <section className="panel wide"><h2><span className="td-ic"><Route size={20} aria-hidden="true" /></span>Đơn của bạn đi qua các bước nào</h2>
          <ol className="flow-list">{(info?.statuses ?? []).filter((s) => !BAD.includes(s.key)).map((s) => (
            <li key={s.key}><b>{s.label}</b><p>{onWeb(s.next)}</p>{s.eta ? <small><Clock size={14} aria-hidden="true" />{s.eta}</small> : null}</li>
          ))}</ol>
          {(info?.statuses ?? []).some((s) => BAD.includes(s.key)) ? <ul className="flow-bad">{(info?.statuses ?? []).filter((s) => BAD.includes(s.key)).map((s) => (
            <li key={s.key}><CircleX size={20} aria-hidden="true" /><div><b>{s.label}</b><p>{onWeb(s.next)}</p></div></li>
          ))}</ul> : null}
          <div className="links"><Link className="btn main" href="/vi/don-hang" prefetch={false}>Xem đơn của tôi</Link><Link className="btn ghost" href="/tra-cuu">Tra bằng mã</Link></div>
        </section>
      </div>
    </main>
  );
}
