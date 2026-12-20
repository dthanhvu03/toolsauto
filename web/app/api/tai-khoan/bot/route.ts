// Một thao tác bot trên web: {text} (dán link, gõ số tài khoản…) hoặc {data} (bấm nút «u:…»).
import { CLEAR_COOKIE, channel, session } from "@/lib/account";
import { NO_STORE, sameSite } from "@/lib/proxy";
export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const token = await session();
  if (!token) return Response.json({ ok: false }, { status: 401, headers: NO_STORE });
  const text = await request.text();
  if (text.length > 2500) return Response.json({ ok: false }, { status: 400 });
  let body: { text?: unknown; data?: unknown };
  try { body = JSON.parse(text); } catch { return Response.json({ ok: false }, { status: 400 }); }
  const clean = typeof body.data === "string" ? { data: body.data } : typeof body.text === "string" ? { text: body.text } : null;
  if (!clean) return Response.json({ ok: false }, { status: 400 });
  // Link TikTok (RioHub) có thể mất tới ~60 giây; dưới hạn 100 giây của Cloudflare.
  const res = await channel("POST", "/bot", clean, token, {}, 85000);
  const headers = res.status === 401 ? { ...NO_STORE, "set-cookie": CLEAR_COOKIE } : NO_STORE;
  return new Response(JSON.stringify(res.data ?? { ok: false }), { status: res.status, headers });
}
