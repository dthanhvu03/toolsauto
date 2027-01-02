// Đọc JSON chỉ-đọc từ store-api (Python, PLAN-234). Lỗi mạng / API chưa có → trả null, trang vẫn dựng được.
import type { ShopCodes } from "./vouchers";

export const API = process.env.SITE_API_URL ?? "http://127.0.0.1:8091";
const REVALIDATE = 60; // giây, bằng bộ đệm trang Python

export type Deal = {
  id: number; shop_id: number; slug: string; name: string; cat: string; group: string;
  price: number; usual: number; drop: number; lowest_30d: boolean; cashback: number;
  rating: number; sold_30d: number; shop: string; image: string; thumb: string;
  buy_url: string; cashback_url: string; checked: string | null;
};
/** `count`: số deal đang giảm; `top`, `top_thumb`: món đánh giá cao của ngành (PLAN-241). */
export type Category = { key: string; slug: string; label: string; count: number; top?: number; top_thumb?: string };
export type Proof = { users: number; orders: number; paid_users: number; min_withdraw: number };
export type Home = { version: number; updated: string | null; deals: Deal[]; categories: Category[]; proof: Proof | null; cashbot_url: string };

export type AiItem = { id: number; slug: string; name: string; group?: string; price: number; state: "in" | "out" | "ask"; warranty: string; description: string };
export type AiGroup = { key: string; label: string; items: AiItem[] };
export type AiStore = { version: number; groups: AiGroup[]; hot?: number[] };
/** Món bán chạy còn hàng, nhiều trước. */
export const hotItems = (store: AiStore | null): AiItem[] => {
  const all = new Map((store?.groups ?? []).flatMap((g) => g.items).map((i) => [i.id, i]));
  return (store?.hot ?? []).flatMap((id) => all.get(id) ?? []);
};
/** «suốt thời hạn gói (điều kiện xem mô tả)» → «Bảo hành suốt thời hạn gói»; «không có» → «Không bảo hành». */
export const warrantyLine = (w: string) => (w === "không có" ? "Không bảo hành" : `Bảo hành ${w.replace(/\s*\(.*\)$/, "")}`);

async function get<T>(path: string): Promise<T | null> {
  try {
    const res = await fetch(API + path, { next: { revalidate: REVALIDATE } });
    if (!res.ok) {
      console.error(`[site-api] ${path} HTTP ${res.status}`);
      return null;
    }
    return (await res.json()) as T;
  } catch (err) {
    console.error(`[site-api] ${path} lỗi:`, err instanceof Error ? err.message : err);
    return null;
  }
}

export const getHome = () => get<Home>("/api/site/home");

export type Review = { total: number; happy: number; stars: number[]; tags: { name: string; count: number }[]; quotes: { text: string; star: number }[] };
export type Voucher = { code: string; saving: number; percent: number; value: number; cap: number; min_spend: number; end: number };
export type Alt = { name: string; price: number; star: number; sold: number; thumb: string; url: string };
export type DealPage = {
  version: number; deal: Deal; review: Review | null; voucher: Voucher | null; alts: Alt[] | null;
  category: { key: string; slug: string; label: string }; related: Deal[]; updated: string | null;
};
export const getDeal = (id: number) => get<DealPage>(`/api/site/deal/${id}`);

export type Info = {
  version: number; min_withdraw: number; wait: string; not_promise: string;
  statuses: { key: string; label: string; next: string; eta: string }[];
  proof: { users: number; links: number; orders: number; paid_users: number } | null;
  trust: { paid_users: number; payouts: number; last_paid: string | null; median_seconds: number; max_seconds: number } | null;
  contact: { label: string; value: string }[];
  offers: { both: string; fb: string; ig: string; caps: string[] };
  links: { bot: string; support: string; lookup: string };
};
export const getInfo = () => get<Info>("/api/site/info");

/** «noi-chien-12345» → 12345 */
export const idFromSlug = (slug: string) => Number(/(?:^|-)(\d+)$/.exec(slug)?.[1] ?? NaN);
export const getAiStore = () => get<AiStore>("/api/site/ai-store");

/** «/ai-store/chat-gpt-plus-12» → món 12 (đuôi số sau gạch nối cuối); kèm nhóm của món. */
export async function findAiItem(slug: string): Promise<{ item: AiItem; group: AiGroup; store: AiStore } | null> {
  const id = Number(/-(\d+)$/.exec(slug)?.[1] ?? (/^\d+$/.test(slug) ? slug : NaN));
  if (!Number.isFinite(id)) return null;
  const store = await getAiStore();
  for (const group of store?.groups ?? []) {
    const item = group.items.find((i) => i.id === id);
    if (item && store) return { item, group, store };
  }
  return null;
}

export type FlashQuote = { price: number; strike: number; in_stock: boolean; at: string };
export type FlashItem = { id: number; shop_id: number; name: string; thumb: string; cash_pct: number; quote: FlashQuote | null; buy_url: string; cashback_url: string; remind_url: string };
export type FlashSlot = { start: number; end: number | null; label: string; day: string; live: boolean; count?: number };
export type Flash = { version: number; updated: string | null; slots: FlashSlot[]; slot: FlashSlot | null; total: number; offset: number; items: FlashItem[] };
export const getFlash = (slot = "", offset = 0, limit = 48) =>
  get<Flash>(`/api/site/flash?slot=${encodeURIComponent(slot)}&offset=${offset}&limit=${limit}`);

export type TikTokItem = { id: string; group: string; name: string; image: string; price: number; ceiling: number; sold: number; score: number; reviews: number; shop: string; cashback: number; buy_url: string; cashback_url: string };
export type TikTok = { version: number; updated: string | null; items: TikTokItem[]; categories: { key: string; label: string; count: number }[] };
export const getTikTok = () => get<TikTok>("/api/site/tiktok");

export type ShelfItem = { id: number; shop_id: number; name: string; cat: string; kw: string; price: number; usual: number; change: number; lowest_30d: boolean; rating: number; sold_30d: number; shop: string; thumb: string; buy_url: string; cashback_url: string };
export type Tet = {
  version: number; updated: string | null;
  tet: { name: string; date: string; days_left: number; order_by: string; ship_late: boolean; sales: { day: string; label: string; note: string; tier: string; late: boolean }[] } | null;
  categories: { key: string; label: string; count: number }[]; items: ShelfItem[];
};
export const getTet = () => get<Tet>("/api/site/tet");

/** PLAN-241: món đánh giá cao (≥4,8★, bán chạy) của một ngành, xen kẽ theo góc; `corners`: từ khoá kèm số món. */
export type Top = { version: number; updated: string | null; category: { key: string; slug: string; label: string };
  corners: { kw: string; count: number }[]; items: ShelfItem[] };
export const getTop = (cat: string) => get<Top>(`/api/site/top?cat=${encodeURIComponent(cat)}`);

/** PLAN-240: mã shop cho «dán link tìm voucher» (bộ đệm; shop chưa đọc thì store-api xếp lên đầu hàng đọc nền). */
export async function getShopVouchers(shop: number, price: number): Promise<ShopCodes | null> {
  try {
    const res = await fetch(`${API}/api/site/shop-vouchers?shop=${shop}&price=${price}`, { cache: "no-store", signal: AbortSignal.timeout(4000) });
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

/** PLAN-246: món bot quét riêng cho một gu. */
export const getGu = (gu: string) => get<{ gu: string; items: ShelfItem[] }>(`/api/site/gu?gu=${encodeURIComponent(gu)}`);

/** món trong một video đã đăng. `cashback` 0 = chưa tính được số hoàn, bấm mua mới biết. */
export type VideoOffer = { name: string; image: string; link: string; page: string; product_id: string; shop: string; price: number; cashback: number };
export type VideoItem = { id: number; checked: string | null; source: string; page: string; way: string; shopee: VideoOffer | null; tiktok: VideoOffer | null };
export const getVideo = (id: number) => get<VideoItem>(`/api/site/video/${id}`);
