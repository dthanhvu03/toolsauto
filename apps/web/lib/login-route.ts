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
  const res = await channel("POST", path, { ...body, invite: await invite() });
  if (res.status !== 200 || !res.data?.session) {
    return new Response(JSON.stringify({ ok: false, closed: res.status === 503 }), { status: res.status === 503 ? 503 : 401, headers: NO_STORE });
  }
  return opened(res.data);
}

async function invite(): Promise<string | undefined> {
  const code = (await cookies()).get(INVITE_COOKIE)?.value ?? "";
  return INVITE_CODE.test(code) ? code : undefined;
}

function opened(data: { session: string; invite?: string | null }, extra: Record<string, unknown> = {}): Response {
  const headers = new Headers({ ...NO_STORE, "set-cookie": cookieHeader(data.session) });
  if (data.invite) headers.append("set-cookie", `${INVITE_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax; Secure`); // lõi đã xét mã: xong việc
  headers.append("set-cookie", waitCookie("", 0));
  return new Response(JSON.stringify({ ok: true, ...extra }), { status: 200, headers });
}

const WAIT_COOKIE = "md_cho"; // khoá chờ đổi ra phiên: httpOnly, trang không đọc được
const waitCookie = (value: string, age: number) => `${WAIT_COOKIE}=${value}; Path=/api/tai-khoan/telegram; Max-Age=${age}; HttpOnly; Secure; SameSite=Lax`;

/** Đăng nhập bằng app Telegram: «start» xin link + QR + số, «wait» hỏi khách đã bấm trong bot chưa. null: không phải bước này. */
export async function telegramApp(request: Request): Promise<Response | null> {
  const text = await request.text();
  const step = text.length < 64 ? text.match(/"step":"(start|wait)"/)?.[1] : undefined;
  if (!step) return null;
  const reply = (status: number, body: unknown, cookie?: string) =>
    new Response(JSON.stringify(body), { status, headers: cookie ? { ...NO_STORE, "set-cookie": cookie } : NO_STORE });
  if (!sameSite(request)) return reply(403, { ok: false });
  if (step === "start") {
    const ip = request.headers.get("cf-connecting-ip");
    const res = await channel("POST", "/auth/telegram-app", { step, agent: request.headers.get("user-agent") ?? "" }, undefined, ip ? { "x-client-ip": ip } : {});
    if (res.status !== 200) return reply(res.status === 429 ? 429 : 503, { ok: false });
    const { wait, ...shown } = res.data;
    return reply(200, { ok: true, ...shown }, waitCookie(wait, 600));
  }
  const wait = (await cookies()).get(WAIT_COOKIE)?.value;
  if (!wait) return reply(200, { state: "expired" });
  const res = await channel("POST", "/auth/telegram-app", { step, wait, invite: await invite() });
  if (res.status !== 200) return reply(503, { ok: false });
  return res.data.session ? opened(res.data, { state: "approved" }) : reply(200, { state: res.data.state });
}
