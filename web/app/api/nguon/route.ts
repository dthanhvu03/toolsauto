// PLAN-260: mã nguồn phiên → UTM (sendBeacon lúc khách bấm sang bot AI Store) → Python /nguon. Python kiểm dạng + giới hạn lượt.
import { NO_STORE, sameSite, toPython } from "@/lib/proxy";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const body = await request.text();
  if (body.length > 512) return Response.json({ ok: false }, { status: 413 });
  try {
    const res = await toPython("POST", "/nguon", request, body);
    return new Response(res.text, { status: res.status, headers: NO_STORE });
  } catch {
    return Response.json({ ok: false }, { status: 502 });
  }
}
