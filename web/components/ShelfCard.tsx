// Thẻ trưng bày (trang /tet, khu «Đánh giá cao» của /danh-muc — PLAN-241): món gì → giá (kèm giá thường ngày khi rẻ hơn hẳn)
// → sao, lượt bán 30 ngày → mua thẳng / mua có hoàn tiền (tạo link ngay trên web).
import type { ShelfItem } from "@/lib/api";
import { compact, vnd } from "@/lib/format";
import { CashbackLink, shopeeLink } from "./CashbackLink";
import { Icon } from "./Icon";

export function ShelfCard({ item, eager }: { item: ShelfItem; eager: boolean }) {
  const cheaper = item.change <= -5;
  return (
    <article className="card">
      <div className="pic">
        <a href={item.buy_url} target="_blank" rel="nofollow sponsored noopener" tabIndex={-1} aria-hidden="true">
          {item.thumb ? <img src={item.thumb} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} /> : null}</a>
        {cheaper ? <span className="off">{item.change}%</span> : item.change >= 10 ? <span className="up">Đang cao hơn {item.change}%</span> : null}
      </div>
      <div className="body">
        {item.kw ? <p className="kw">{item.kw[0].toUpperCase() + item.kw.slice(1)}</p> : null}
        <h3 title={item.name}>{item.name}</h3>
        <div className="prices"><strong>{vnd(item.price)}</strong>{cheaper ? <s>{vnd(item.usual)}</s> : null}</div>
        <p className="meta">{item.rating ? <><Icon name="star" size={13} className="star" />{item.rating.toFixed(1).replace(".", ",")} · </> : null}
          Bán {compact(item.sold_30d)} / 30 ngày</p>
        <a className="btn main" href={item.buy_url} target="_blank" rel="nofollow sponsored noopener">Mua trên Shopee</a>
        {item.cashback_url ? <CashbackLink className="btn soft" link={shopeeLink(item.shop_id, item.id)}>Mua có hoàn tiền</CashbackLink> : null}
      </div>
    </article>
  );
}
