// Mã giảm Facebook / Instagram (POST {link, kenh, hp}) → Python /ma-giam (PLAN-214): link KHÔNG hoàn tiền,
// chống spam (lượt / IP / ô bẫy) ở Python.
import { NO_STORE, sameSite, toPython } from "@/lib/proxy";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false, code: "origin" }, { status: 403 });
  const body = await request.text();
  if (body.length > 2048) return Response.json({ ok: false, code: "bad_link" }, { status: 413 });
  try {
    const res = await toPython("POST", "/ma-giam", request, body);
    return new Response(res.text, { status: res.status, headers: NO_STORE });
  } catch {
    return Response.json({ ok: false, code: "fail" }, { status: 502 });
  }
}
