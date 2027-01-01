import type { TikTokItem } from "./api";

/** Số món có sẵn trong trang; phần còn lại tải khi khách kéo gần tới cuối (PLAN-287). */
export const TIKTOK_FIRST = 20;

/** Đúng những gì thẻ món cần. */
export type TikTokCardItem = Pick<TikTokItem, "id" | "name" | "image" | "price" | "ceiling" | "sold" | "score" | "reviews" | "shop" | "cashback"> & { cash: boolean };

export const cardItem = ({ id, name, image, price, ceiling, sold, score, reviews, shop, cashback, cashback_url }: TikTokItem): TikTokCardItem =>
  ({ id, name, image, price, ceiling, sold, score, reviews, shop, cashback, cash: !!cashback_url });
