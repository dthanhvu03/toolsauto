import Link from "next/link";
import { Icon } from "./Icon";
import type { AiItem } from "@/lib/api";
import { vnd } from "@/lib/format";

export const AI_STATE: Record<AiItem["state"], string> = { in: "Còn hàng", ask: "Hỏi shop", out: "Hết hàng" };
export const AI_ACTION: Record<AiItem["state"], string> = { in: "Mua ngay", ask: "Hỏi shop", out: "Xem trong bot" };

// Thẻ món AI: tên + giá dẫn tới trang riêng của món (SEO); nút mở bot ở đúng món (thanh toán vẫn trong bot).
export function AiCard({ item, light }: { item: AiItem; light?: boolean }) {
  return (
    <article className={`ai-card ${item.state}${light ? " light" : ""}`} id={`mon-${item.id}`}>
      <h3><Link href={`/ai-store/${item.slug}`}>{item.name}</Link></h3>
      <div className="ai-meta"><b>{vnd(item.price)}</b><span className={`ai-st ${item.state}`}>{AI_STATE[item.state]}</span></div>
      {item.warranty ? <p className="ai-bh"><Icon name="shield" size={15} />Bảo hành: {item.warranty}</p> : null}
      <div className="ai-actions">
        <Link className="btn ghost" href={`/ai-store/${item.slug}`}>Chi tiết</Link>
        {item.bot_url ? (
          <a className={`btn ${item.state === "out" ? "ghost" : "mint"}`} href={item.bot_url} target="_blank" rel="noopener">
            <Icon name="send" size={16} />{AI_ACTION[item.state]}</a>
        ) : null}
      </div>
    </article>
  );
}
