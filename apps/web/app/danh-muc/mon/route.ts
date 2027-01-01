// PLAN-287: danh sách món cho phần kéo xuống của trang chủ, TikTok, Flash Sale, Tết, ngành hàng (LazyGrid).
// Nằm dưới /danh-muc vì WAF Cloudflare chặn (403) đường dẫn mới, kể cả /api/….
import { getFlash, getHome, getTet, getTikTok, getTop } from "@/lib/api";
import { PER_PAGE, dealItem, flashItem, flashPage, pageOf, shelfItem, tiktokItem } from "@/lib/cards";

async function list(q: URLSearchParams): Promise<unknown[] | null | undefined> {
  const cat = q.get("cat") ?? "", trang = q.get("trang");
  switch (q.get("loai")) {
    case "deal": return (await getHome())?.deals.map(dealItem);
    case "tiktok": return (await getTikTok())?.items.filter((i) => !cat || i.group === cat).map(tiktokItem);
    case "tet": { const d = await getTet(); return d && pageOf(d.items.filter((i) => !cat || i.cat === cat), trang).items.map(shelfItem); }
    case "top": {
      if (!(await getHome())?.categories.some((c) => c.key === cat)) return undefined;
      const goc = q.get("goc"), d = await getTop(cat);
      return d && pageOf(d.items.filter((i) => !goc || i.kw === goc), trang).items.map(shelfItem);
    }
    case "flash": {
      const slot = q.get("slot") ?? "";
      if (!/^\d{1,12}$/.test(slot)) return undefined;
      const d = await getFlash(slot, (flashPage(trang) - 1) * PER_PAGE, PER_PAGE);
      return d && d.items.map(flashItem(!!d.slot && !d.slot.live));
    }
    default: return undefined;
  }
}

export async function GET(request: Request) {
  const items = await list(new URL(request.url).searchParams);
  if (!items) return Response.json({ error: "unavailable" }, { status: items === null ? 503 : 404, headers: { "cache-control": "no-store" } });
  return Response.json({ items }, { headers: { "cache-control": "public, max-age=60", "x-robots-tag": "noindex" } });
}
