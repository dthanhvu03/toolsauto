// Gợi ý cho ô tìm kiếm (SearchSuggest). Nằm dưới /danh-muc vì WAF Cloudflare chặn đường dẫn mới (/tim-kiem/… trả 403).
import type { NextRequest } from "next/server";
import { suggest } from "@/lib/search";

export async function GET(request: NextRequest) {
  const q = (request.nextUrl.searchParams.get("q") ?? "").slice(0, 80);
  return Response.json(await suggest(q), { headers: { "cache-control": "public, max-age=60", "x-robots-tag": "noindex" } });
}
