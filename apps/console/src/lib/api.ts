import { toLogin } from "./returnPath";

/** Lỗi từ máy chủ; `errors` là lý do theo từng ô nhập (nếu có) để tô đúng ô. */
export class ApiError extends Error {
  constructor(message: string, public errors: Record<string, string> = {}) {
    super(message);
  }
}

/** Gọi API cùng nguồn bằng cookie đăng nhập. Hết phiên (401) thì về trang đăng nhập. */
async function fail(r: Response, url: string): Promise<never> {
  if (r.status === 401) {
    toLogin();
    throw new Error("Phiên đăng nhập đã hết.");
  }
  let text = `Máy chủ trả lỗi ${r.status}.`;
  let errors: Record<string, string> | undefined;
  try {
    const body = await r.json();
    text = body?.message || body?.detail || body?.error || text;
    errors = body?.errors;
  } catch {
    /* thân không phải JSON */
  }
  throw new ApiError(typeof text === "string" ? text : `${url} → ${r.status}`, errors);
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

/** Gửi file (multipart). */
export async function sendForm<T = Ok>(url: string, form: FormData): Promise<T> {
  const r = await fetch(url, { method: "POST", credentials: "same-origin", body: form });
  if (!r.ok) return fail(r, url);
  return r.json() as Promise<T>;
}

/** Gửi JSON, nhận về file (ví dụ tiếng đọc thử). */
export async function sendForBlob(url: string, body: unknown): Promise<Blob> {
  const r = await fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) return fail(r, url);
  return r.blob();
}
