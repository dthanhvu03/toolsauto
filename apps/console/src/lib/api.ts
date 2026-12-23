/** Gọi API cùng nguồn bằng cookie đăng nhập. Hết phiên (401) thì về trang đăng nhập. */
async function fail(r: Response, url: string): Promise<never> {
  if (r.status === 401) {
    window.location.assign("/login");
    throw new Error("Phiên đăng nhập đã hết.");
  }
  let text = `Máy chủ trả lỗi ${r.status}.`;
  try {
    const body = await r.json();
    text = body?.message || body?.detail || body?.error || text;
  } catch {
    /* thân không phải JSON */
  }
  throw new Error(typeof text === "string" ? text : `${url} → ${r.status}`);
}

export async function get<T>(url: string): Promise<T> {
  const r = await fetch(url, { credentials: "same-origin" });
  if (!r.ok) return fail(r, url);
  return r.json() as Promise<T>;
}

export type Ok = { ok: boolean; message: string };

export async function send<T = Ok>(url: string, method: "POST" | "PUT" | "PATCH" | "DELETE", body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) return fail(r, url);
  if (r.status === 204) return { ok: true, message: "Đã xong." } as T;
  return r.json() as Promise<T>;
}
