// Link TikTok mở thẳng app (PLAN-283). Khách bấm link trong bot → trang này mở app TikTok đúng món (mã khách nằm sẵn
// trong link). Máy tính, hoặc chưa có link mở app → sang link thường. Không tự nhảy sang link thường trên điện thoại:
// hộp «Mở TikTok?» của iPhone hiện đè lên trang, nhảy lúc đó là mất.
import { channel } from "@/lib/account";

const HEADERS = { "cache-control": "no-store", "x-robots-tag": "noindex", "referrer-policy": "no-referrer" };
const text = (body: string, status: number) => new Response(body, { status, headers: { ...HEADERS, "content-type": "text/plain; charset=utf-8" } });
const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

const page = (app: string, web: string) => `<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Mở TikTok Shop</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#eef7f0;color:#123c2b;font:17px/1.5 system-ui,sans-serif}
main{width:min(88vw,360px);text-align:center}a{display:block;padding:15px;border-radius:14px;text-decoration:none;font-weight:700}
.go{background:#0f7a4b;color:#fff}.web{margin-top:12px;color:#12507a;border:1px solid #9cc4b0}p{margin:0 0 18px}</style></head>
<body><main><p>Đang mở món trong app TikTok…</p><a class="go" id="go" href="${esc(app)}">Mở app TikTok</a>
<a class="web" href="${esc(web)}">Không mở được? Dùng link thường</a></main>
<script>setTimeout(function(){location.href=document.getElementById("go").href},150)</script></body></html>`;

export async function openApp(request: Request, ma: string): Promise<Response> {
  if (!/^[A-Za-z0-9_-]{4,64}$/.test(ma)) return text("Không có link này.", 404);
  const { status, data } = await channel("GET", `/tiktok-app/${ma}`, undefined, undefined, {}, 8000);
  if (status === 404) return text("Không có link này.", 404);
  const web = String(data?.web ?? ""), app = String(data?.app ?? "");
  if (status !== 200 || !web.startsWith("https://")) return text("Chưa mở được món, bạn thử lại nhé.", 502);
  const phone = /android|iphone|ipad|ipod/i.test(request.headers.get("user-agent") ?? "");
  if (!phone || !/^snssdk\d+:\/\//.test(app)) return new Response(null, { status: 302, headers: { ...HEADERS, location: web } });
  return new Response(page(app, web), { headers: { ...HEADERS, "content-type": "text/html; charset=utf-8" } });
}
