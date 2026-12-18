export const SITE_NAME = "Chợ Đồ Gia Dụng";
export const SITE_URL = process.env.SITE_URL ?? "https://chondogiadung.id.vn";

// Giữ nguyên đường dẫn web cũ (PLAN-224/233) để không mất thứ hạng Google.
export const MENU = [
  { href: "/", key: "shop", label: "Săn deal" },
  { href: "/ma-giam-gia", key: "ma-giam-gia", label: "Mã giảm giá" },
  { href: "/hoan-tien", key: "hoan-tien", label: "Hoàn tiền" },
  { href: "/ai-store", key: "ai-store", label: "AI Store" },
  { href: "/tra-cuu", key: "tra-cuu", label: "Tra cứu đơn" },
] as const;

export const SHOP_TABS = [
  { href: "/", label: "Deal hôm nay" },
  { href: "/flash-sale", label: "Flash Sale" },
  { href: "/tiktok", label: "TikTok" },
  { href: "/tet", label: "Sắm Tết" },
] as const;
