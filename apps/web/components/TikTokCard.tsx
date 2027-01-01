// Thẻ món TikTok Shop: 20 món đầu dựng ở máy chủ, phần còn lại dựng trên máy khách (TikTokMore).
import { BuyLink, tiktokLink } from "@/components/CashbackLink";
import { Icon } from "@/components/Icon";
import type { TikTokCardItem } from "@/lib/tiktok";
import { compact, short, vnd } from "@/lib/format";

export function TikTokCard({ item, eager = false }: { item: TikTokCardItem; eager?: boolean }) {
  const buy = { cash: item.cash, link: tiktokLink(item.id), direct: `/tiktok/mua/${item.id}`, item,
    amount: item.cashback > 0 ? `≈${short(item.cashback)}` : "" };
  return (
    <article className="card">
      <div className="pic">
        <BuyLink {...buy} hidden>
          {item.image ? <img src={item.image} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} /> : null}</BuyLink>
        {item.cashback > 0 ? <span className="cash-tag">Hoàn ≈{short(item.cashback)}</span> : null}
      </div>
      <div className="body">
        <h3 title={item.name}>{item.name}</h3>
        <div className="prices"><strong>{item.ceiling > item.price ? <small>từ </small> : null}{vnd(item.price)}</strong></div>
        <p className="meta">
          {item.reviews ? <><Icon name="star" size={13} className="star" />{item.score.toFixed(1).replace(".", ",")}<span className="long"> ({compact(item.reviews)})</span> · </> : null}
          Đã bán {compact(item.sold)}{item.shop ? <span className="long"> · {item.shop}</span> : null}</p>
        <BuyLink {...buy} className="btn main">
          {buy.cash ? `Mua có hoàn${item.cashback > 0 ? ` ≈${short(item.cashback)}` : ""}` : "Mua trên TikTok"}</BuyLink>
      </div>
    </article>
  );
}
