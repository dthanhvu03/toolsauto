// Thẻ trưng bày (trang /tet, khu «Đánh giá cao» của /danh-muc — PLAN-241): món gì → giá (kèm giá thường ngày khi rẻ hơn hẳn)
// → sao, lượt bán 30 ngày → một nút mua có hoàn tiền (tạo link ngay trên web).
import type { ShelfCardItem } from "@/lib/cards";
import { compact, vnd } from "@/lib/format";
import { BuyLink, shopeeLink } from "./CashbackLink";
import { Icon } from "./Icon";

export function ShelfCard({ item, eager = false }: { item: ShelfCardItem; eager?: boolean }) {
  const buy = { cash: item.cash, link: shopeeLink(item.shop_id, item.id), direct: item.buy_url, item };
  const cheaper = item.change <= -5;
  return (
    <article className="card">
      <div className="pic">
        <BuyLink {...buy} hidden>
          {item.thumb ? <img src={item.thumb} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} /> : null}</BuyLink>
        {cheaper ? <span className="off">{item.change}%</span> : item.change >= 10 ? <span className="up">Đang cao hơn {item.change}%</span> : null}
      </div>
      <div className="body">
        {item.kw ? <p className="kw">{item.kw[0].toUpperCase() + item.kw.slice(1)}</p> : null}
        <h3 title={item.name}>{item.name}</h3>
        <div className="prices"><strong>{vnd(item.price)}</strong>{cheaper ? <s>{vnd(item.usual)}</s> : null}</div>
        <p className="meta">{item.rating ? <><Icon name="star" size={13} className="star" />{item.rating.toFixed(1).replace(".", ",")} · </> : null}
          Bán {compact(item.sold_30d)}<span className="long"> / 30 ngày</span></p>
        <BuyLink {...buy} className="btn main">{buy.cash ? "Mua có hoàn tiền" : "Mua trên Shopee"}</BuyLink>
      </div>
    </article>
  );
}
