// Tra cứu đơn (POST {code}) → Python /tra-cuu (PLAN-223). Không ghi mã vào log, không lưu đệm.
import { NO_STORE, sameSite, toPython } from "@/lib/proxy";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const body = await request.text();
  if (body.length > 256) return Response.json({ ok: false }, { status: 400 });
  try {
    const res = await toPython("POST", "/tra-cuu", request, body);
    return new Response(res.text, { status: res.status, headers: NO_STORE });
  } catch {
    return Response.json({ ok: false }, { status: 503 });
  }
}
