// PLAN-237: bật / tắt thông báo đẩy của trình duyệt này. {action: "on", subscription} | {action: "off", endpoint}
import { CLEAR_COOKIE, channel, session } from "@/lib/account";
import { NO_STORE, sameSite } from "@/lib/proxy";
export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const token = await session();
  if (!token) return Response.json({ ok: false }, { status: 401, headers: NO_STORE });
  const text = await request.text();
  if (text.length > 4000) return Response.json({ ok: false }, { status: 400 });
  let body: { action?: unknown; subscription?: { endpoint?: unknown; keys?: { p256dh?: unknown; auth?: unknown } }; endpoint?: unknown };
  try { body = JSON.parse(text); } catch { return Response.json({ ok: false }, { status: 400 }); }
  let res;
  if (body.action === "on" && body.subscription && typeof body.subscription.endpoint === "string") {
    const k = body.subscription.keys ?? {};
    res = await channel("POST", "/push/subscribe", { endpoint: body.subscription.endpoint,
      keys: { p256dh: String(k.p256dh ?? ""), auth: String(k.auth ?? "") } }, token);
  } else if (body.action === "off" && typeof body.endpoint === "string") {
    res = await channel("POST", "/push/unsubscribe", { endpoint: body.endpoint }, token);
  } else return Response.json({ ok: false }, { status: 400 });
  const headers = res.status === 401 ? { ...NO_STORE, "set-cookie": CLEAR_COOKIE } : NO_STORE;
  return new Response(JSON.stringify(res.data ?? { ok: false }), { status: res.status, headers });
}
