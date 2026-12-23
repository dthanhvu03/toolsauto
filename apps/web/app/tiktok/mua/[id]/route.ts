// Nút «Mua trên TikTok»: Python đổi /tiktok/mua/<id> thành link affiliate RioHub (chỉ món đang bày trên web).
import { toPython } from "@/lib/proxy";

export const dynamic = "force-dynamic";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }): Promise<Response> {
  const { id } = await params;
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
