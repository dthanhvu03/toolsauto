import path from "node:path";
import type { NextConfig } from "next";

// PLAN-234: ảnh Shopee dùng thẳng CDN (không qua bộ nén của Next, đỡ CPU máy).
// Trang còn ở Python (/tet/mac-gi, /danh-gia/, /huong-dan, POST /ma-giam) đi thẳng tới Python bằng luật đường dẫn
// của cloudflared (giai đoạn 4), không qua Next.
const CATS = { nu: "thoi-trang-nu", nam: "thoi-trang-nam", dep: "lam-dep", be: "me-be", nha: "nha-cua", dien: "dien-tu", thethao: "the-thao",
  anvat: "bach-hoa", thucung: "thu-cung", dochoi: "do-choi" };

const config: NextConfig = {
  poweredByHeader: false,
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
