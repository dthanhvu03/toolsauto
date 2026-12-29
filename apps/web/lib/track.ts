// PLAN-244: MỘT chỗ gửi sự kiện GA cho cả web. Mọi sự kiện kèm trang nguồn + UTM của phiên; không bao giờ kèm link món,
// chuỗi tham số lạ hay dữ liệu cá nhân (page_location chỉ giữ tham số trong KEEP).
import { fold } from "./text";

declare global { interface Window { dataLayer?: unknown[]; gtag?: (...a: unknown[]) => void } }
export type Params = Record<string, string | number | boolean | undefined>;

const KEEP = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "gclid", "need", "goc", "trang"];
const UTM = ["utm_source", "utm_medium", "utm_campaign", "need"] as const;
const UTM_KEY = "md_utm";
const waiting: [string, Params][] = [];

export function cleanUrl(raw: string): string {
  try {
    const u = new URL(raw, location.href);
    if (u.origin !== location.origin) return u.origin + u.pathname;
    const q = new URLSearchParams();
    for (const k of KEEP) { const v = u.searchParams.get(k); if (v) q.set(k, v.slice(0, 80)); }
    return u.origin + u.pathname + (q.size ? `?${q}` : "");
  } catch { return location.origin; }
}

/** Nguồn khách của phiên này: đọc từ địa chỉ nếu có, không thì lấy bản đã nhớ (khách đã sang trang khác). */
export function campaign(): Record<string, string> {
  const out: Record<string, string> = {};
  const q = new URLSearchParams(location.search);
  for (const k of UTM) { const v = q.get(k); if (v && /^[\w.\-]{1,60}$/.test(v)) out[k] = v; }
  try {
    const old = JSON.parse(sessionStorage.getItem(UTM_KEY) || "{}") as Record<string, string>;
    // Link chiến dịch mới thay hẳn nguồn cũ, không trộn hai chiến dịch.
    const all = out.utm_source ? out : { ...old, ...out };
    if (Object.keys(out).length) sessionStorage.setItem(UTM_KEY, JSON.stringify(all));
    return all;
  } catch { return out; }
}

/** Trang tự biết khách từ đâu tới (trang video): ghi nguồn cho phiên. Địa chỉ đã mang UTM thì giữ UTM đó. */
export function setSource(utm: { utm_source: string; utm_medium: string; utm_campaign: string }): void {
  if (new URLSearchParams(location.search).has("utm_source")) return;
  try { sessionStorage.setItem(UTM_KEY, JSON.stringify(utm)); } catch { /* chặn lưu trữ */ }
}

/** Từ khoá gửi GA: không dấu, bỏ email và dãy số dài (khách lỡ dán số điện thoại, mã đơn). */
export function searchTerm(q: string): string {
  return fold(q).replace(/\S+@\S+/g, "").replace(/\+?\d(?:[\s.\-]?\d){6,}/g, "").replace(/\s+/g, " ").trim().slice(0, 60);
}

/** Tiêu đề trang tìm kiếm chứa nguyên chữ khách gõ (có thể có số điện thoại, email) → gửi tên chung. */
export const pageTitle = () => location.pathname === "/tim-kiem" ? "Tìm món" : document.title;

export function marketOf(href: string): "shopee" | "tiktok" | "" {
  try {
    const u = new URL(href, location.href), h = u.hostname.toLowerCase();
    if (/(^|\.)(shopee\.vn|shp\.ee|shope\.ee)$/.test(h)) return "shopee";
    if (/(^|\.)tiktok\.com$/.test(h) || (u.origin === location.origin && u.pathname.startsWith("/tiktok/mua/"))) return "tiktok";
  } catch { /* không phải link */ }
  return "";
}

/** Sàn của đoạn chữ khách dán (cả câu chia sẻ kèm link). */
export const marketIn = (text: string) => /shopee\.vn|shp\.ee|shope\.ee/i.test(text) ? "shopee" : /tiktok\.com/i.test(text) ? "tiktok" : "";

let ready = false;
const pageInfo = () => ({ page_location: cleanUrl(location.href), page_title: pageTitle() });

export function track(name: string, params: Params = {}): void {
  const full = { source_page: location.pathname, ...campaign(), ...params, ...pageInfo() };
  if (ready) window.gtag?.("event", name, full);
  else if (waiting.length < 30) waiting.push([name, full]); // thẻ GA chưa tải xong
}

const offKey = (id: string) => `ga-disable-${id}`;

/** Địa chỉ có thứ không được gửi GA (link món, chữ tìm kiếm, mã đăng nhập…). Tham số lạ tính là riêng tư. */
const HARMLESS = new Set([...KEEP, "fbclid", "igshid", "zarsrc", "cai", "cat"]);
function isPrivate(raw: string): boolean {
  try { const u = new URL(raw); return u.origin === location.origin && [...u.searchParams.keys()].some((k) => !HARMLESS.has(k)); } catch { return false; }
}

/** gtag.js tự gửi page_view đầu tiên bằng địa chỉ thật, bỏ qua page_location và send_page_view trong config (thử 21/12).
 * Địa chỉ sạch → để nó gửi, có ngay. Địa chỉ riêng tư → khoá GA tới khi thẻ xử lý xong, `gaReady` tự gửi bằng địa chỉ sạch. */
export function startGa(id: string): void {
  if (window.gtag) return;
  const lock = isPrivate(location.href) || isPrivate(document.referrer);
  window.dataLayer = window.dataLayer || [];
  // gtag.js chỉ nhận đối tượng `arguments`, không nhận mảng.
  window.gtag = function gtag() { window.dataLayer!.push(arguments); };
  window.gtag("js", new Date());
  if (lock) (window as unknown as Record<string, unknown>)[offKey(id)] = true;
  window.gtag("config", id);
  if (!lock) { ready = true; flush(); }
}
const flush = () => waiting.splice(0).forEach(([n, p]) => window.gtag?.("event", n, p));

export function gaReady(id: string): void {
  const open = () => {
    if (ready) return;
    ready = true;
    (window as unknown as Record<string, unknown>)[offKey(id)] = false;
    pageView(id, document.referrer ? cleanUrl(document.referrer) : "");
    flush();
  };
  setTimeout(open, 400); // thẻ xử lý config ở các lượt ngay sau khi tải; khách rời trang sớm hơn thì gửi luôn
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") open(); }, { once: true });
}

/** «set» để cả sự kiện GA tự gửi (cuộn trang, thời gian xem) cũng dùng địa chỉ sạch của trang đang xem. */
export function pageView(id: string, from: string): void {
  if (!ready) return; // chưa tải xong thẻ: gaReady gửi trang hiện tại
  window.gtag?.("set", { ...pageInfo(), page_referrer: from });
  window.gtag?.("event", "page_view", { ...pageInfo(), page_referrer: from, send_to: id });
}

// PLAN-260: nguồn của phiên đi theo link bot AI Store. Tên chiến dịch dài, có «-», không vừa tham số /start của
// Telegram → mã ngắn ngẫu nhiên (u + 10 ký tự), web báo Python mã → UTM một lần (sendBeacon). Không có dữ liệu cá nhân.
const CODE_KEY = "md_utm_code";
const ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789";

export function campaignCode(): string {
  const utm = campaign();
  if (!utm.utm_source) return "";
  try {
    const want = JSON.stringify(utm);
    const old = JSON.parse(sessionStorage.getItem(CODE_KEY) || "{}") as { code?: string; utm?: string; sent?: boolean };
    const code = old.code && old.utm === want ? old.code
      : "u" + Array.from(crypto.getRandomValues(new Uint8Array(10)), (b) => ALNUM[b % 36]).join("");
    if (!(old.code === code && old.sent)) {
      const body = JSON.stringify({ code, utm_source: utm.utm_source, utm_medium: utm.utm_medium, utm_campaign: utm.utm_campaign });
      const sent = navigator.sendBeacon?.("/api/nguon", new Blob([body], { type: "application/json" })) ?? false;
      sessionStorage.setItem(CODE_KEY, JSON.stringify({ code, utm: want, sent }));
    }
    return code;
  } catch { return ""; }
}

/** Link bot `?start=buy_<id>` của phiên có UTM → `buy_<id>_<mã>`; link khác (hay phiên Direct) giữ nguyên. */
export function withCampaign(href: string): string {
  try {
    const u = new URL(href), start = u.searchParams.get("start") ?? "";
    if (!/^buy_\d{1,12}$/.test(start)) return href;
    const code = campaignCode();
    if (!code) return href;
    u.searchParams.set("start", `${start}_${code}`);
    return u.toString();
  } catch { return href; }
}

// Thông tin công khai của món AI Store gắn lên nút mở bot (data-ai) và sự kiện xem món.
export type AiTag = { item_id: string; item_category: string; price_vnd: number;
  stock_status: "in_stock" | "out_of_stock" | "ask_shop"; cta_type: "buy_now" | "ask_shop" | "view_in_bot" };

// PLAN-277: món gắn lên nút mua Shopee / TikTok (data-item), đi cùng `cashback_open`, `cashback_link_create`,
// `marketplace_outbound_click`. Tên + giá là thông tin công khai trên thẻ món; link món vẫn không gửi.
export type BuyItem = { name: string; price?: number | null };
export type BuyTag = { item_id: string; price_vnd?: number; cta_type: string };

/** `item_id` đọc được trong báo cáo: tên không dấu (tối đa 70 ký tự) + mã món. GA cắt giá trị quá 100 ký tự. */
export function buyTag(link: string, item: BuyItem | undefined, cta: string): BuyTag | null {
  const id = /\/product\/(?:\d+\/)?(\d{1,20})(?:$|[?#/])/.exec(link)?.[1];
  if (!item || !id) return null;
  const name = fold(item.name).replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "").slice(0, 70).replace(/-+$/, "");
  return { item_id: name ? `${name}-${id}` : id, ...(item.price ? { price_vnd: item.price } : {}), cta_type: cta };
}
export const readTag = (raw: string | null | undefined): BuyTag | null => { try { return raw ? JSON.parse(raw) as BuyTag : null; } catch { return null; } };

// Thuộc tính gắn lên nút mã giảm; bộ nghe chung ở Analytics đọc ra để gửi `voucher_view` / `voucher_get`.
export type VoucherTag = { voucher_id: string; voucher_type: string; discount_percent?: number; discount_amount?: number };
