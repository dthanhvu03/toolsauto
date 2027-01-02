import type { MetadataRoute } from "next";
import { SITE_NAME } from "@/lib/site";

// PLAN-236: cài web như app. Mở toàn màn hình, màu navy như thanh trên; lối tắt tới 3 việc chính.
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: `${SITE_NAME}: deal kèm hoàn tiền`,
    short_name: SITE_NAME,
    description: "Deal đồ gia dụng giá thấp, mã giảm Shopee, kiểm tra và nhận hoàn tiền.",
    lang: "vi",
    start_url: "/?nguon=app",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#ecf5ef",
    theme_color: "#0b2a3a",
    categories: ["shopping"],
    icons: [
      { src: "/pwa/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/pwa/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/pwa/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    // Android Chrome hiện ảnh này trong bảng cài app.
    screenshots: [["deal", "Tìm món, xem deal mỗi ngày"], ["kiem-tra", "Dán link, xem được hoàn bao nhiêu"], ["hoan-tien", "4 bước nhận tiền hoàn"]]
      .map(([name, label]) => ({ src: `/pwa/man-${name}.webp`, sizes: "780x1150", type: "image/webp", form_factor: "narrow" as const, label })),
    // Android (app đã cài): Chia sẻ từ app Shopee / TikTok → app này → trang Kiểm tra với link đó.
    share_target: { action: "/kiem-tra", method: "GET", params: { title: "title", text: "text", url: "link" } },
    shortcuts: [
      { name: "Kiểm tra hoàn tiền", short_name: "Kiểm tra", url: "/kiem-tra", icons: [{ src: "/pwa/icon-192.png", sizes: "192x192" }] },
      { name: "Mã giảm giá", short_name: "Mã giảm", url: "/ma-giam-gia", icons: [{ src: "/pwa/icon-192.png", sizes: "192x192" }] },
      { name: "Ví hoàn tiền", short_name: "Ví", url: "/vi", icons: [{ src: "/pwa/icon-192.png", sizes: "192x192" }] },
    ],
  };
}
