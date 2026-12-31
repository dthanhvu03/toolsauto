// Nút «Mua trên TikTok»: Python đổi /tiktok/mua/<id> thành link affiliate RioHub (chỉ món đang bày trên web).
// Mã ngắn (không phải mã món 10–25 số) là link của khách từ bot: trang mở app (PLAN-283). Dùng chung đường dẫn này vì
// Cloudflare chỉ cho qua các đường dẫn đã khai.
import { toPython } from "@/lib/proxy";
import { openApp } from "@/lib/tiktok-app";

export const dynamic = "force-dynamic";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }): Promise<Response> {
  const { id } = await params;
  if (!/^\d{10,}$/.test(id)) return openApp(request, id);
  if (!/^\d{1,25}$/.test(id)) return new Response("Không có món này.", { status: 404 });
  try {
    const res = await toPython("GET", `/tiktok/mua/${id}`, request);
    if (res.location && res.status >= 300 && res.status < 400) {
      return new Response(null, { status: 302, headers: { location: res.location, "cache-control": "no-store", "x-robots-tag": "noindex" } });
    }
    return new Response("Không có món này.", { status: 404, headers: { "x-robots-tag": "noindex" } });
  } catch {
    return new Response("Chưa mở được món, bạn thử lại nhé.", { status: 502 });
  }
}
