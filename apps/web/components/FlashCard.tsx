import type { FlashCardItem } from "@/lib/cards";
import { vnd } from "@/lib/format";
import { BuyLink, shopeeLink } from "./CashbackLink";

export function FlashCard({ item, eager = false }: { item: FlashCardItem; eager?: boolean }) {
  const q = item.quote, soon = item.soon;
  const buy = { cash: item.cash, link: shopeeLink(item.shop_id, item.id), direct: item.buy_url, item: { name: item.name, price: q?.price } };
  const off = q && q.in_stock && q.strike > q.price ? Math.round(((q.strike - q.price) * 100) / q.strike) : 0;
  return (
    <article className="card">
      <div className="pic">
        <BuyLink {...buy} hidden>
          {item.thumb ? <img src={item.thumb} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} /> : null}</BuyLink>
        {off ? <span className="off">-{off}%</span> : null}
        {item.cash_pct > 0 && !soon ? <span className="cash-tag">Hoàn ≈{item.cash_pct}%</span> : null}
      </div>
      <div className="body">
        <h3 title={item.name}>{item.name}</h3>
        {q ? q.in_stock ? (
          <><div className="prices"><strong>{vnd(q.price)}</strong>{q.strike > q.price ? <s>{vnd(q.strike)}</s> : null}</div>
            <p className="meta">Giá lúc {q.at}</p></>
        ) : <p className="meta sold">Hết suất lúc {q.at}</p> : <p className="meta">Giá Flash xem trên Shopee</p>}
        {soon && item.remind_url ? (
          <><a className="btn main" href={item.remind_url} target="_blank" rel="noopener">Nhắc tôi trước giờ mở</a>
            <BuyLink {...buy} className="btn soft">Xem trước trên Shopee</BuyLink></>
        ) : (
          <BuyLink {...buy} className="btn main">
            {buy.cash ? `Mua có hoàn${item.cash_pct ? ` ≈${item.cash_pct}%` : ""}` : "Mua trên Shopee"}</BuyLink>
        )}
      </div>
    </article>
  );
}
