// PLAN-287: danh sách món TikTok cho phần kéo xuống của /tiktok (trang chỉ có sẵn 20 món đầu).
import { getTikTok } from "@/lib/api";
import { cardItem } from "@/lib/tiktok";

export async function GET(request: Request) {
  const cat = new URL(request.url).searchParams.get("cat") ?? "";
  const feed = await getTikTok();
  if (!feed) return Response.json({ error: "unavailable" }, { status: 503, headers: { "cache-control": "no-store" } });
  const items = cat ? feed.items.filter((i) => i.group === cat) : feed.items;
  return Response.json({ items: items.map(cardItem) }, { headers: { "cache-control": "public, max-age=60" } });
}
