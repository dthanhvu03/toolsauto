import type { Metadata } from "next";
import Link from "next/link";
import { FoundItem } from "@/components/FoundItem";
import { Rules } from "@/components/Info";
import { VoucherFeed } from "@/components/VoucherFeed";
import { VoucherOpened } from "@/components/VoucherOpened";
import { VoucherTools } from "@/components/VoucherTools";
import { getInfo } from "@/lib/api";
import { needBySlug, type Need } from "@/lib/needs";
import { searchNeed } from "@/lib/search";
import { getVouchers, nextDrop, pickTop, shelvesOf, toTickets, voucherStamp } from "@/lib/vouchers";

export const dynamic = "force-dynamic"; // PLAN-240: khu «Mã mới» phải kịp thời (kênh web đệm 10 giây)
const TITLE = "Mã giảm giá Shopee Facebook, Instagram";
type Props = { searchParams: Promise<{ need?: string | string[]; bai?: string | string[] }> };
// `?need=` lạ thì bỏ qua, trang vẫn là trang mã chung.
const needIn = async (p: Props["searchParams"]) => { const { need } = await p; return needBySlug(Array.isArray(need) ? need[0] : need); };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const [info, need] = await Promise.all([getInfo(), needIn(searchParams)]);
  const lead = `Dán link món để lấy mã ${info?.offers.both ?? "Facebook / Instagram"}. Mã lấy trên web không kèm hoàn tiền.`;
  // Mọi `?need=` chung một canonical: không sinh trang trùng cho Google.
  return { title: need ? `Mã giảm giá cho ${need.label}` : TITLE, description: lead, alternates: { canonical: "/ma-giam-gia" } };
}

async function NeedItems({ need }: { need: Need }) {
  const { hits, near } = await searchNeed(need, 6);
  const list = hits.length ? hits : near;
  if (!list.length) return null;
  return (
    <section className="block need" aria-labelledby="need-h">
      <div className="block-head"><h2 id="need-h">{hits.length ? `Món ${need.label} đánh giá tốt` : `Chưa có ${need.label}, xem món gần đúng`}</h2></div>
      <ul className="found">{list.map((h) => <FoundItem key={h.id} hit={h} />)}</ul>
      <Link className="more" href={`/tim-kiem?q=${encodeURIComponent(need.label)}`} data-search={need.label} prefetch={false}>Xem thêm {need.label} →</Link>
    </section>
  );
}

export default async function VoucherPage({ searchParams }: Props) {
  const [info, vouchers, need, { bai }] = await Promise.all([getInfo(), getVouchers(), needIn(searchParams), searchParams]);
  const both = info?.offers.both ?? "Facebook / Instagram";
  const caps = info?.offers.caps ?? [];
  const now = Date.now();
  const tickets = (vouchers?.items ?? []).flatMap(toTickets);
  const best = pickTop(tickets, need ? need.groups ?? [] : undefined, 1);
  const shelves = shelvesOf(tickets, need?.groups, best);
  return (
    <main>
      <div className="wrap page narrow vpage">
        <header className="vhead">
          <h1>{need ? `Mã giảm giá cho ${need.label}` : "Mã giảm giá Shopee hôm nay"}</h1>
          <p>Sàn thường thêm lượt khoảng <b>0h, 9h, 15h, 20h</b>. Có link món rồi? <a href="#dan-link">Tìm mã cho món đó</a></p>
        </header>
        {vouchers && typeof bai === "string" && /^\d+$/.test(bai) ? <VoucherOpened post={vouchers.items.find((x) => x.id === bai)} now={now} /> : null}
        {vouchers && shelves.length ? <VoucherFeed tickets={tickets} shelves={shelves} best={best} now={now} pushKey={vouchers.push_key} stamp={voucherStamp(vouchers)} /> : (
          <div className="panel vempty" id="ma-moi">
            <b>Lúc này chưa có mã mới</b>
            <p>Đợt sàn thường thêm lượt gần nhất: khoảng {nextDrop(now)}. Có món định mua rồi thì dán link để kiểm tra trước.</p>
            <Link className="btn main big" href="/kiem-tra">Dán link kiểm tra món</Link>
          </div>
        )}
        <p className="vtrust">Muốn được <b>hoàn tiền</b>? Lưu mã xong, mua bằng link vừa tạo ở <Link href="/vi" prefetch={false}>Mua có hoàn</Link>.
          Món đã có trong giỏ thì xoá đi, mở lại bằng link đó.</p>
        {need ? <NeedItems need={need} /> : null}
        <div className="vlow">
        <VoucherTools offers={{ fb: info?.offers.fb ?? "", ig: info?.offers.ig ?? "" }} />
        <div className="vlow-side">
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
        </div>
      </div>
    </main>
  );
}
