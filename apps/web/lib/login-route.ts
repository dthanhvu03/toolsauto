// Dùng chung cho các route đăng nhập: kiểm Origin, gửi kênh web (kèm mã mời trình duyệt đang nhớ), đặt cookie phiên.
import { cookies } from "next/headers";
import { channel, cookieHeader } from "./account";
import { INVITE_CODE, INVITE_COOKIE } from "./invite";
import { NO_STORE, sameSite } from "./proxy";

export async function login(request: Request, path: string, maxBody = 4096): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const text = await request.text();
  if (text.length > maxBody) return Response.json({ ok: false }, { status: 400 });
  let body: unknown;
  try { body = JSON.parse(text); } catch { return Response.json({ ok: false }, { status: 400 }); }
  if (typeof body !== "object" || body === null || Array.isArray(body)) return Response.json({ ok: false }, { status: 400 });
  const code = (await cookies()).get(INVITE_COOKIE)?.value ?? "";
  const res = await channel("POST", path, { ...body, invite: INVITE_CODE.test(code) ? code : undefined });
  if (res.status !== 200 || !res.data?.session) {
    return new Response(JSON.stringify({ ok: false, closed: res.status === 503 }), { status: res.status === 503 ? 503 : 401, headers: NO_STORE });
  }
  const headers = new Headers({ ...NO_STORE, "set-cookie": cookieHeader(res.data.session) });
  if (res.data.invite) headers.append("set-cookie", `${INVITE_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax; Secure`); // lõi đã xét mã: xong việc
  return new Response(JSON.stringify({ ok: true }), { status: 200, headers });
}
