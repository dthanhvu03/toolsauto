import { CLEAR_COOKIE, channel, session } from "@/lib/account";
import { NO_STORE, sameSite } from "@/lib/proxy";
export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const token = await session();
  if (token) await channel("POST", "/auth/logout", {}, token);
  return new Response(JSON.stringify({ ok: true }), { headers: { ...NO_STORE, "set-cookie": CLEAR_COOKIE } });
}
