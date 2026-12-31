/** Sàn của đơn / kỳ (PLAN-280). Một danh sách cho mọi trang có nút chọn sàn; "" = cả hai. */
export type Platform = "" | "shopee" | "tiktok";
export const PLATFORMS: { value: Platform; label: string }[] = [
  { value: "", label: "Cả hai sàn" },
  { value: "shopee", label: "Shopee" },
  { value: "tiktok", label: "TikTok" },
];
export const asPlatform = (v: string | null | undefined): Platform => (v === "shopee" || v === "tiktok" ? v : "");
export const siteName = (code: string) => (code === "tiktok" ? "TikTok" : "Shopee");
