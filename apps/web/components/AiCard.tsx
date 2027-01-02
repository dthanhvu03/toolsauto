import Link from "next/link";
import { Icon } from "./Icon";
import { warrantyLine, type AiItem } from "@/lib/api";
import { vnd } from "@/lib/format";
import type { AiClick, AiTag } from "@/lib/track";
import { ZaloBuy } from "./ZaloBuy";

export const AI_STATE: Record<AiItem["state"], string> = { in: "Còn hàng", ask: "Hỏi shop", out: "Hết hàng" };

const STOCK: Record<AiItem["state"], AiTag["stock_status"]> = { in: "in_stock", ask: "ask_shop", out: "out_of_stock" };
const CTA: Record<AiItem["state"], AiTag["cta_type"]> = { in: "buy_now", ask: "ask_shop", out: "ask_restock" };

/** PLAN-260: thông tin công khai của món cho GA (xem món). */
export const aiTag = (item: AiItem): AiTag => ({ item_id: item.slug, item_category: item.group ?? "", price_vnd: item.price,
  stock_status: STOCK[item.state], cta_type: CTA[item.state] });

/** PLAN-278: bấm nút Zalo → `buy_via_zalo`, món hết hàng → `zalo_stock_inquiry`. Trang nguồn + UTM do `track` thêm. */
export const aiClick = (item: AiItem): AiClick => ({ event: item.state === "out" ? "zalo_stock_inquiry" : "buy_via_zalo",
  item_id: item.slug, item_name: item.name, item_category: item.group ?? "", price: item.price });

// prefetch tắt: tải trước trang món kéo theo ảnh lớn của từng món (PLAN-287).
// Thẻ món AI: tên + giá dẫn tới trang riêng của món (SEO); nút mua / hỏi hàng mở Zalo của shop.
export function AiCard({ item, light }: { item: AiItem; light?: boolean }) {
  return (
    <article className={`ai-card ${item.state}${light ? " light" : ""}`} id={`mon-${item.id}`}>
      <h3><Link href={`/ai-store/${item.slug}`} prefetch={false}>{item.name}</Link></h3>
      <div className="ai-meta"><b>{vnd(item.price)}</b><span className={`ai-st ${item.state}`}>{AI_STATE[item.state]}</span></div>
      {item.warranty ? <p className="ai-bh"><Icon name="shield" size={15} />{warrantyLine(item.warranty).replace(" sau khi nhận", "")}</p> : null}
      <div className="ai-actions">
        <Link className="btn ghost ai-more" href={`/ai-store/${item.slug}`} prefetch={false}>Chi tiết</Link>
        <ZaloBuy name={item.name} out={item.state === "out"} click={aiClick(item)} className={`btn ${item.state === "out" ? "ghost" : "mint"}`} icon={16} />
      </div>
    </article>
  );
}
