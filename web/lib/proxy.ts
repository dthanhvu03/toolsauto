// Chuyển một yêu cầu của khách sang Python (store-api) như thể khách gọi thẳng tên miền web: Host + Origin của web,
// IP khách (cf-connecting-ip) để Python giới hạn lượt theo người. Dùng node:http vì fetch của Node bỏ header Host.
import http from "node:http";
import { API } from "./api";
import { SITE_URL } from "./site";

export type Proxied = { status: number; text: string; location?: string; contentType?: string };

export function toPython(method: "GET" | "POST", path: string, request: Request, body = ""): Promise<Proxied> {
  const site = new URL(SITE_URL);
  const ip = request.headers.get("cf-connecting-ip");
  const headers: Record<string, string | number> = {
    host: site.hostname, origin: site.origin, ...(ip ? { "cf-connecting-ip": ip } : {}),
    ...(method === "POST" ? { "content-type": "application/json", "content-length": Buffer.byteLength(body) } : {}),
  };
  return new Promise((resolve, reject) => {
    const req = http.request(API + path, { method, headers, timeout: 45000 }, (res) => {
      let text = "";
      res.setEncoding("utf8");
      res.on("data", (chunk) => { text += chunk; if (text.length > 262144) req.destroy(new Error("too_big")); });
      res.on("end", () => resolve({ status: res.statusCode ?? 502, text, location: res.headers.location, contentType: res.headers["content-type"] }));
    });
    req.on("timeout", () => req.destroy(new Error("timeout")));
    req.on("error", reject);
    req.end(method === "POST" ? body : undefined);
  });
}

/** Chỉ trang của mình gọi (trình duyệt luôn gửi Origin với fetch POST), như Python. */
export function sameSite(request: Request): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return false;
  try {
    const host = new URL(origin);
    return host.hostname === new URL(SITE_URL).hostname || host.host === request.headers.get("host");
  } catch {
    return false;
  }
}

export const NO_STORE = { "content-type": "application/json", "cache-control": "no-store", "x-robots-tag": "noindex" };
