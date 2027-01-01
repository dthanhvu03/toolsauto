import Link from "next/link";
import { BuyLink, shopeeLink } from "./CashbackLink";
import { Icon } from "./Icon";
import type { DealCardItem } from "@/lib/cards";
import { compact, short, vnd } from "@/lib/format";

// Một nút mua: có hoàn thì «Mua có hoàn» (tạo link ngay trên web), không thì mở thẳng sàn (PLAN-242).
// prefetch tắt: tải trước trang món kéo theo ảnh gốc 0,5–0,9 MB mỗi món (Lighthouse 18/12).
// Điện thoại (PLAN-236): thẻ gọn, bấm cả thẻ mở trang món (ở đó có thanh mua sát đáy).
// `h2`: trang danh mục (tiêu đề trang là h1, không có h2 ở giữa) — giữ đúng thứ tự tiêu đề.
export function DealCard({ deal, eager, h2 }: { deal: DealCardItem; eager?: boolean; h2?: boolean }) {
  const H = h2 ? "h2" : "h3";
  return (
    <article className="card tap" data-group={deal.group}>
      <div className="pic">
        <Link href={`/deal/${deal.slug}`} tabIndex={-1} aria-hidden="true" prefetch={false}>
          {deal.thumb ? <img src={deal.thumb} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} /> : null}
        </Link>
        {deal.drop > 0 ? <span className="off">-{deal.drop}%</span> : null}
        {deal.cashback > 0 ? <span className="cash-tag">Hoàn ≈{short(deal.cashback)}</span> : null}
      </div>
      <div className="body">
        <H title={deal.name}><Link href={`/deal/${deal.slug}`} className="stretch" prefetch={false}>{deal.name}</Link></H>
        <div className="prices"><strong>{vnd(deal.price)}</strong>{deal.usual > deal.price ? <s>{vnd(deal.usual)}</s> : null}</div>
        <p className="meta">
          {deal.rating ? <><Icon name="star" size={13} className="star" />{deal.rating.toFixed(1).replace(".", ",")} · </> : null}
          Bán {compact(deal.sold_30d)}<span className="long"> / 30 ngày{deal.lowest_30d ? " · Thấp nhất 30 ngày" : ""}</span>
        </p>
        <BuyLink className="btn main" cash={deal.cashback > 0} link={shopeeLink(deal.shop_id, deal.id)} direct={deal.buy_url} item={deal} amount={`≈${short(deal.cashback)}`}>
          {deal.cashback > 0 ? `Mua có hoàn ≈${short(deal.cashback)}` : "Mua trên Shopee"}</BuyLink>
      </div>
    </article>
  );
}
