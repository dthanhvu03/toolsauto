// PLAN-287: danh sách món tải dần. Trang có sẵn FIRST món đầu, LazyGrid lấy phần còn lại ở /danh-muc/mon khi khách kéo gần tới cuối.
// Trang và /danh-muc/mon dùng chung các hàm chia trang ở đây để hai bên luôn cùng một danh sách.
import type { Deal, FlashItem, ShelfItem, TikTokItem } from "./api";

export const FIRST = 20;
export const PER_PAGE = 60;

// Đúng những gì thẻ món cần, để gói tải thêm không mang theo phần thừa.
export type DealCardItem = Pick<Deal, "id" | "shop_id" | "slug" | "name" | "group" | "price" | "usual" | "drop" | "lowest_30d" | "cashback" | "rating" | "sold_30d" | "thumb" | "buy_url">;
export type ShelfCardItem = Pick<ShelfItem, "id" | "shop_id" | "name" | "kw" | "price" | "usual" | "change" | "rating" | "sold_30d" | "thumb" | "buy_url"> & { cash: boolean };
export type FlashCardItem = Pick<FlashItem, "id" | "shop_id" | "name" | "thumb" | "cash_pct" | "quote" | "buy_url" | "remind_url"> & { cash: boolean; soon: boolean };
export type TikTokCardItem = Pick<TikTokItem, "id" | "name" | "image" | "price" | "ceiling" | "sold" | "score" | "reviews" | "shop" | "cashback"> & { cash: boolean };
export type Lists = { deal: DealCardItem; tet: ShelfCardItem; top: ShelfCardItem; flash: FlashCardItem; tiktok: TikTokCardItem };
export type Kind = keyof Lists;

export const dealItem = ({ id, shop_id, slug, name, group, price, usual, drop, lowest_30d, cashback, rating, sold_30d, thumb, buy_url }: Deal): DealCardItem =>
  ({ id, shop_id, slug, name, group, price, usual, drop, lowest_30d, cashback, rating, sold_30d, thumb, buy_url });
export const shelfItem = ({ id, shop_id, name, kw, price, usual, change, rating, sold_30d, thumb, buy_url, cashback_url }: ShelfItem): ShelfCardItem =>
  ({ id, shop_id, name, kw, price, usual, change, rating, sold_30d, thumb, buy_url, cash: !!cashback_url });
/** `soon`: khung chưa mở, ảnh chỉ mở xem trước trên Shopee, chưa tạo link mua. */
export const flashItem = (soon: boolean) => ({ id, shop_id, name, thumb, cash_pct, quote, buy_url, cashback_url, remind_url }: FlashItem): FlashCardItem =>
  ({ id, shop_id, name, thumb, cash_pct, quote, buy_url, remind_url, cash: !!cashback_url && !soon, soon });
export const tiktokItem = ({ id, name, image, price, ceiling, sold, score, reviews, shop, cashback, cashback_url }: TikTokItem): TikTokCardItem =>
  ({ id, name, image, price, ceiling, sold, score, reviews, shop, cashback, cash: !!cashback_url });

export function pageOf<T>(list: T[], trang: string | null | undefined): { page: number; items: T[] } {
  const pages = Math.max(1, Math.ceil(list.length / PER_PAGE));
  const page = Math.max(1, Math.min(pages, Number(trang) || 1));
  return { page, items: list.slice((page - 1) * PER_PAGE, page * PER_PAGE) };
}
export const flashPage = (trang: string | null | undefined) => Math.max(1, Math.min(100, Number(trang) || 1));

export const listUrl = (loai: Kind, params: Record<string, string | number> = {}) => {
  const q = new URLSearchParams({ loai });
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, String(v));
  return `/danh-muc/mon?${q}`;
};
