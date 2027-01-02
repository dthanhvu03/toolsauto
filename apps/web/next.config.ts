import fs from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// PLAN-234: ảnh Shopee dùng thẳng CDN (không qua bộ nén của Next, đỡ CPU máy).
// Trang còn ở Python (/tet/mac-gi, /danh-gia/, /huong-dan, POST /ma-giam) đi thẳng tới Python bằng luật đường dẫn
// của cloudflared (giai đoạn 4), không qua Next.
const CATS = { nu: "thoi-trang-nu", nam: "thoi-trang-nam", dep: "lam-dep", be: "me-be", nha: "nha-cua", dien: "dien-tu", thethao: "the-thao",
  anvat: "bach-hoa", thucung: "thu-cung", dochoi: "do-choi" };

// PLAN-261: web Python cũ đặt các header này (store_bot/site/guard.py), bản Next chưa có. CSP chỉ khoá phần không đụng
// tới script (nhúng khung, plugin, thẻ base, nơi nhận form) — script-src cần thử trên trình duyệt với đăng nhập Google /
// Telegram và GA trước khi bật.
const SECURITY_HEADERS = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Strict-Transport-Security", value: "max-age=15552000" },
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self' https://accounts.google.com https://oauth.telegram.org" },
];

/** Tên thương hiệu khai một lần trong .env ở gốc kho (PLAN-297, cùng nguồn với apps/brand.py). Chỉ lấy đúng các khoá
 *  công khai dưới đây: file đó có token, không đưa khoá nào khác vào bản build. */
function brand(): Record<string, string> {
  const file = path.resolve(process.cwd(), "../../.env");
  const text = fs.existsSync(file) ? fs.readFileSync(file, "utf8") : "";
  const read = (key: string) => process.env[key]
    || (text.match(new RegExp(`^[ \\t]*${key}[ \\t]*=[ \\t]*(.*)$`, "m"))?.[1] ?? "").replace(/\s+#.*$/, "").trim().replace(/^(["'])(.*)\1$/, "$2");
  const domain = read("SITE_DOMAIN").replace(/^https?:\/\/|\/.*$/g, "");
  return { SITE_NAME: read("SITE_NAME"), SITE_URL: read("SITE_URL") || (domain && `https://${domain}`), SHOP_ZALO_URL: read("SHOP_ZALO_URL") };
}

const config: NextConfig = {
  env: brand(),
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
  images: { unoptimized: true },
  turbopack: { root: path.resolve(".") },
  async redirects() {
    // Link cũ web Python «/?cat=<mã>» → thẳng tới trang nhóm (301). Nhóm Tết và mã lạ về trang gần nhất, không ra 404.
    const cat = (value: string, destination: string) => ({ source: "/", has: [{ type: "query" as const, key: "cat", value }], destination, statusCode: 301 as const });
    return [
      cat("tet[a-z]*", "/tet"),
      ...Object.entries(CATS).map(([key, slug]) => cat(key, `/danh-muc/${slug}`)),
      ...["tetnu", "tetnam", "tetdc"].map((key) => ({ source: `/danh-muc/${key}`, destination: "/tet", statusCode: 301 as const })),
      // PLAN-244: link marketing «/?need=tai-nghe&utm_…» → trang mã theo nhu cầu, giữ nguyên UTM.
      { source: "/", has: [{ type: "query", key: "need" }], destination: "/ma-giam-gia", permanent: false },
    ];
  },
};

export default config;
