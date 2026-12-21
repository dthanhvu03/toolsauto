import type { MetadataRoute } from "next";
import { getAiStore, getHome } from "@/lib/api";
import { GUS } from "@/lib/gu-list";
import { SITE_URL } from "@/lib/site";

export const revalidate = 3600;

// /tra-cuu không vào (mỗi người một mã). Deal đổi theo ngày: chỉ món đang có.
const PAGES = ["", "/flash-sale", "/tiktok", "/tet", "/ai-store", "/ma-giam-gia", "/kiem-tra", "/hoan-tien", "/tin-cay"];

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const [home, store] = await Promise.all([getHome(), getAiStore()]);
  const now = new Date();
  return [
    ...PAGES.map((p) => ({ url: SITE_URL + p, lastModified: now, changeFrequency: "daily" as const, priority: p ? 0.7 : 1 })),
    ...["", ...GUS.map((g) => `/${g.slug}`)].map((g) => ({ url: `${SITE_URL}/danh-muc/gu${g}`, lastModified: now, changeFrequency: "daily" as const, priority: 0.6 })),
    ...(home?.categories ?? []).map((c) => ({ url: `${SITE_URL}/danh-muc/${c.slug}`, lastModified: now, changeFrequency: "daily" as const, priority: 0.6 })),
    ...(home?.deals ?? []).map((d) => ({ url: `${SITE_URL}/deal/${d.slug}`, lastModified: d.checked ? new Date(d.checked) : now, changeFrequency: "daily" as const, priority: 0.5 })),
    ...(store?.groups ?? []).flatMap((g) => g.items).map((i) => ({ url: `${SITE_URL}/ai-store/${i.slug}`, lastModified: now, changeFrequency: "weekly" as const, priority: 0.5 })),
  ];
}
