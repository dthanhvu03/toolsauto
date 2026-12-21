// Trang kế của lưới món theo gu (GuGrid). Nằm dưới /danh-muc vì WAF Cloudflare chặn đường dẫn lạ.
import type { NextRequest } from "next/server";
import { guState } from "@/components/GuView";
import { guPage } from "@/lib/gu";

export async function GET(request: NextRequest) {
  const s = guState(Object.fromEntries(request.nextUrl.searchParams));
  return Response.json(await guPage(s.gus, s.sex, s.max, s.page), { headers: { "cache-control": "public, max-age=60", "x-robots-tag": "noindex" } });
}
