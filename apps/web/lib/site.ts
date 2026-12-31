export const SITE_NAME = "Mộc Deal";
export const SITE_URL = process.env.SITE_URL ?? "https://chondogiadung.id.vn";
/** Zalo của shop: nơi khách AI Store mua và hỏi hàng (PLAN-278). Chỉ dùng làm link, không in số ra giao diện. */
export const SHOP_ZALO_URL = "https://zalo.me/0963639247";

// Giữ nguyên đường dẫn web cũ (PLAN-224/233) để không mất thứ hạng Google.
/** Thanh menu trên máy tính: gộp cả các trang mua hàng, không còn hàng nút phụ thứ hai. */
export const DESK_MENU = [
  { href: "/", label: "Săn deal" },
  { href: "/flash-sale", label: "Flash Sale" },
  { href: "/tiktok", label: "TikTok Shop" },
  { href: "/tet", label: "Sắm Tết" },
  { href: "/ma-giam-gia", label: "Mã giảm giá" },
  { href: "/danh-muc/gu", label: "Theo gu" },
  { href: "/ai-store", label: "AI Store" },
  { href: "/hoan-tien", label: "Hoàn tiền" },
  { href: "/tra-cuu", label: "Tra cứu đơn" },
] as const;

export const SHOP_TABS = [
  { href: "/", label: "Deal hôm nay" },
  { href: "/flash-sale", label: "Flash Sale" },
  { href: "/tiktok", label: "TikTok" },
  { href: "/tet", label: "Sắm Tết" },
] as const;
