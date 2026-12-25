// đếm khách mở trang video («xem») và bấm nút mua («mua»). Python kiểm số video + giới hạn lượt; không lưu gì về khách.
import { NO_STORE, sameSite, toPython } from "@/lib/proxy";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const body = await request.text();
  if (body.length > 128) return Response.json({ ok: false }, { status: 413 });
  try {
    const res = await toPython("POST", "/video-dem", request, body);
    return new Response(res.text, { status: res.status, headers: NO_STORE });
  } catch {
    return Response.json({ ok: false }, { status: 502 });
  }
}
