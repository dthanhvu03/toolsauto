// Dùng chung cho các route đăng nhập: kiểm Origin, gửi kênh web, đặt cookie phiên.
import { channel, cookieHeader } from "./account";
import { NO_STORE, sameSite } from "./proxy";

export async function login(request: Request, path: string, maxBody = 4096): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const text = await request.text();
  if (text.length > maxBody) return Response.json({ ok: false }, { status: 400 });
  let body: unknown;
  try { body = JSON.parse(text); } catch { return Response.json({ ok: false }, { status: 400 }); }
  const res = await channel("POST", path, body);
  if (res.status !== 200 || !res.data?.session) {
    return new Response(JSON.stringify({ ok: false, closed: res.status === 503 }), { status: res.status === 503 ? 503 : 401, headers: NO_STORE });
  }
  return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { ...NO_STORE, "set-cookie": cookieHeader(res.data.session) } });
}
