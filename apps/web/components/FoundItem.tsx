// Một món trong kết quả tìm kiếm / món theo nhu cầu (PLAN-244).
import Link from "next/link";
import { compact, short, vnd } from "@/lib/format";
import type { Hit } from "@/lib/search";
import { Icon } from "./Icon";

export function FoundItem({ hit }: { hit: Hit }) {
  return (
    <li><Link href={hit.href} className="found-item" prefetch={false} rel="nofollow">
      {hit.thumb ? <img src={hit.thumb} alt="" width={84} height={84} loading="lazy" referrerPolicy="no-referrer" /> : <span className="ph" />}
      <span className="found-body"><b>{hit.name}</b>
        <span className="found-price"><strong>{vnd(hit.price)}</strong>{hit.usual > hit.price ? <s>{vnd(hit.usual)}</s> : null}</span>
        <small>{hit.rating ? <><Icon name="star" size={12} className="star" />{hit.rating.toFixed(1).replace(".", ",")} · </> : null}
          {hit.market === "tiktok" ? "TikTok Shop · đã bán" : "Shopee · bán"} {compact(hit.sold)}{hit.market === "tiktok" ? "" : " / 30 ngày"}</small>
        <em className={hit.cashback > 0 ? undefined : "found-go"}>{hit.cashback > 0 ? `Hoàn ≈${short(hit.cashback)}` : "Xem số hoàn ›"}</em></span></Link></li>
  );
}
