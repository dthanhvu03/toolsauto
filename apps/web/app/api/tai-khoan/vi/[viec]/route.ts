// Biểu mẫu trang ví (rút tiền, tài khoản ngân hàng, hỗ trợ, đồng ý điều khoản, nhập mã mời) → kênh web của bot cashback.
import { CLEAR_COOKIE, channel, session } from "@/lib/account";
import { NO_STORE, sameSite } from "@/lib/proxy";
export const dynamic = "force-dynamic";

const JOBS: Record<string, string> = { "rut-tien": "withdraw", "ngan-hang": "bank", "ho-tro": "support", "dieu-khoan": "terms", "moi-ban": "invite" };

export async function POST(request: Request, { params }: { params: Promise<{ viec: string }> }): Promise<Response> {
  if (!sameSite(request)) return Response.json({ ok: false }, { status: 403 });
  const { viec } = await params;
  const job = Object.hasOwn(JOBS, viec) ? JOBS[viec] : null;
  if (!job) return Response.json({ ok: false }, { status: 404 });
  const token = await session();
  if (!token) return Response.json({ ok: false }, { status: 401, headers: NO_STORE });
  const text = await request.text();
  if (text.length > 8000) return Response.json({ ok: false }, { status: 400 });
  let body: unknown;
  try { body = JSON.parse(text); } catch { return Response.json({ ok: false }, { status: 400 }); }
  const res = await channel("POST", `/wallet/${job}`, body, token);
  const headers = res.status === 401 ? { ...NO_STORE, "set-cookie": CLEAR_COOKIE } : NO_STORE;
  return new Response(JSON.stringify(res.data ?? { ok: false }), { status: res.status, headers });
}
