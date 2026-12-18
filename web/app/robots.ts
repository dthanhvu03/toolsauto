import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/site";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", disallow: ["/tiktok/mua/", "/danh-gia/", "/api/", "/tra-cuu", "/vi", "/dang-nhap"] },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
