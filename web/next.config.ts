import path from "node:path";
import type { NextConfig } from "next";

// PLAN-234: ảnh Shopee dùng thẳng CDN (không qua bộ nén của Next, đỡ CPU máy).
// Trang còn ở Python (/tet/mac-gi, /danh-gia/, /huong-dan, POST /ma-giam) đi thẳng tới Python bằng luật đường dẫn
// của cloudflared (giai đoạn 4), không qua Next.
const config: NextConfig = {
  poweredByHeader: false,
  images: { unoptimized: true },
  turbopack: { root: path.resolve(".") },
  async redirects() {
    // Link cũ web Python: «/?cat=nha» → /danh-muc/nha → (trang tự chuyển) /danh-muc/nha-cua.
    return [{ source: "/", has: [{ type: "query", key: "cat", value: "(?<cat>[a-z]{1,12})" }], destination: "/danh-muc/:cat", permanent: true }];
  },
};

export default config;
