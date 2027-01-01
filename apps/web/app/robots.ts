import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/site";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*",
      allow: "/vi/moi?", // trang link mời: app chat cần đọc để hiện thẻ xem trước; trang vẫn noindex
      disallow: [
      "/tiktok/mua/", "/danh-gia/", "/api/", "/tra-cuu", "/vi", "/dang-nhap",
      // PLAN-261: mỗi lượt mở /kiem-tra?link=… gọi báo giá thật (hạn mức chung cả web theo ngày); robot không được tiêu.
      "/kiem-tra?", "/tim-kiem?",
    ] },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
