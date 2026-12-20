// Ví hoàn tiền trên web (PLAN-235): chỉ máy chủ Next gọi kênh web của bot cashback (127.0.0.1:8093) kèm khoá chung.
// Trình duyệt chỉ giữ cookie phiên httpOnly; không bao giờ thấy khoá chung.
import { cookies } from "next/headers";

const URL_ = process.env.WEB_CHANNEL_URL || "http://127.0.0.1:8093";
const SECRET = process.env.WEB_CHANNEL_SECRET || "";
export const COOKIE = "vi_phien";
const MAX_AGE = 30 * 24 * 3600;

export type Entry = { item: string; status: string; cashback: number; at: string | null };
export type Me = {
  channel: "telegram" | "zalo" | "web_google";
  wallet: { enabled: boolean; min_withdraw: number; pending: number; held: number; withdrawable: number; requested: number; paid: number };
  bank: { name: string; masked: string } | null;
  open_request: { amount: number; status: string } | null;
  entries: Entry[];
  notices: { html: string; at: string }[];
  push_key?: string; // PLAN-237: khoá VAPID công khai, chỉ có với khách Google khi bật thông báo đẩy
};
export type Button = { text: string; url?: string; data?: string };
export type Reply = { html: string; buttons: Button[][]; toast: string | null; alert?: boolean; replace?: boolean };

export async function channel(method: "GET" | "POST", path: string, body?: unknown, session?: string,
  extra: Record<string, string> = {}, timeout = 45000): Promise<{ status: number; data: any }> {
  if (!SECRET) return { status: 503, data: null };
  try {
    const res = await fetch(URL_ + path, {
      method, cache: "no-store", signal: AbortSignal.timeout(timeout),
      headers: { "x-web-secret": SECRET, ...extra, ...(session ? { "x-session": session } : {}), ...(body ? { "content-type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    let data: any = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    return { status: res.status, data };
  } catch {
    return { status: 503, data: null };
  }
}

export async function session(): Promise<string | undefined> {
  return (await cookies()).get(COOKIE)?.value;
}

/** null: chưa đăng nhập; "closed": ví web đang tắt hoặc kênh web không chạy. */
export async function getMe(): Promise<Me | null | "closed"> {
  const token = await session();
  if (!token) return null;
  const res = await channel("GET", "/me", undefined, token);
  if (res.status === 200) return res.data as Me;
  return res.status === 401 ? null : "closed";
}

export function cookieHeader(token: string): string {
  return `${COOKIE}=${token}; Path=/; Max-Age=${MAX_AGE}; HttpOnly; Secure; SameSite=Lax`;
}
export const CLEAR_COOKIE = `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax`;
