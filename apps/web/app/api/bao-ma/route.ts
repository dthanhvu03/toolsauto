// PLAN-240: bật / tắt / hỏi «báo mã mới» của trình duyệt này (không cần đăng nhập).
// {action: "on", subscription} | {action: "off" | "status", endpoint}
import { channel } from "@/lib/account";
import { NO_STORE, sameSite } from "@/lib/proxy";
export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const text = await request.text();
  if (text.length > 4000) return Response.json({ ok: false }, { status: 400 });
  let body: { action?: unknown; subscription?: { endpoint?: unknown; keys?: { p256dh?: unknown; auth?: unknown } }; endpoint?: unknown };
  try { body = JSON.parse(text); } catch { return Response.json({ ok: false }, { status: 400 }); }
  const ip = request.headers.get("cf-connecting-ip") ?? "";
  const extra: Record<string, string> = ip ? { "x-client-ip": ip } : {};
  let payload;
  if (body.action === "on" && body.subscription && typeof body.subscription.endpoint === "string") {
    const k = body.subscription.keys ?? {};
    payload = { action: "on", endpoint: body.subscription.endpoint, keys: { p256dh: String(k.p256dh ?? ""), auth: String(k.auth ?? "") } };
  } else if ((body.action === "off" || body.action === "status") && typeof body.endpoint === "string") {
    payload = { action: body.action, endpoint: body.endpoint };
  } else return Response.json({ ok: false }, { status: 400 });
  const res = await channel("POST", "/push/topic", payload, undefined, extra);
  return new Response(JSON.stringify(res.data ?? { ok: false }), { status: res.status, headers: NO_STORE });
}
