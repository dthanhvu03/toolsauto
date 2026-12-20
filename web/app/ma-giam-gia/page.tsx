import type { Metadata } from "next";
import Link from "next/link";
import { Band, Rules } from "@/components/Info";
import { VoucherBox } from "@/components/VoucherBox";
import { VoucherFeed } from "@/components/VoucherFeed";
import { VoucherFinder } from "@/components/VoucherFinder";
import { getInfo } from "@/lib/api";
import { getVouchers } from "@/lib/vouchers";

export const dynamic = "force-dynamic"; // PLAN-240: khu «Mã mới» phải kịp thời (kênh web đệm 10 giây)
const TITLE = "Mã giảm giá Shopee Facebook, Instagram";

export async function generateMetadata(): Promise<Metadata> {
  const info = await getInfo();
  const lead = `Dán link món để lấy mã ${info?.offers.both ?? "Facebook / Instagram"}. Mã lấy trên web không kèm hoàn tiền.`;
  return { title: TITLE, description: lead, alternates: { canonical: "/ma-giam-gia" } };
}

export default async function VoucherPage() {
  const [info, vouchers] = await Promise.all([getInfo(), getVouchers()]);
  const both = info?.offers.both ?? "Facebook / Instagram";
  const caps = info?.offers.caps ?? [];
  return (
    <main>
      <Band eyebrow="Mã giảm giá" title={TITLE} lead={`Mã Shopee mới cập nhật trực tiếp từ các nhóm săn sale. Dán link món để lấy thêm mã ${both}.`} />
      <div className="wrap page narrow">
        <VoucherFinder />
        {vouchers ? <VoucherFeed items={vouchers.items} pushKey={vouchers.push_key} /> : null}
        <VoucherBox offers={{ fb: info?.offers.fb ?? "", ig: info?.offers.ig ?? "" }} />
        <section className="how">
          <div><h2>Chọn cách nào?</h2></div>
          <ol>
            <li><b>1</b><strong>Lấy mã trên web</strong><span>Giảm ngay lúc thanh toán: {both}, khi mã còn lượt và món được áp mã. <span className="must">Đơn này không được hoàn tiền.</span></span></li>
            <li><b>2</b><strong>Mua có hoàn</strong><span>Dán link vào ví web, chọn mã {both}, và đơn hợp lệ được hoàn thêm tiền sau. {info?.wait} Dùng mã thì tiền hoàn giảm theo số bạn thực trả.</span></li>
          </ol>
        </section>
        <Link className="btn main big inline" href="/vi" prefetch={false}>Tạo link mua có hoàn</Link>
        <Rules title="Điều kiện dùng mã" rows={[
          "Mỗi kênh là một chương trình riêng của Shopee nên mức giảm khác nhau.",
          caps.length ? `Mức tối đa: ${caps.join("; ")}.` : "Mức giảm tối đa và đơn tối thiểu: xem trên mã lúc thanh toán ở Shopee.",
          "Mã có giới hạn lượt. Sàn thường thêm lượt khoảng 0h, 9h, 15h, 20h.",
          "Món đã có trong giỏ: xoá đi, mở lại bằng link vừa lấy rồi mới thêm vào giỏ.",
        ]} />
      </div>
    </main>
  );
}
