// Biểu mẫu trang ví gửi lên máy chủ: {ok: true, …} hoặc {ok: false, error}. Hết phiên thì về trang đăng nhập.
export type Sent = { ok: boolean; error?: string; amount?: number; note?: string; id?: number };

export async function send(job: "rut-tien" | "ngan-hang" | "ho-tro" | "dieu-khoan" | "moi-ban", body: unknown): Promise<Sent> {
  try {
    const res = await fetch(`/api/tai-khoan/vi/${job}`, { method: "POST", headers: { "content-type": "application/json" },
      credentials: "same-origin", body: JSON.stringify(body) });
    if (res.status === 401) { location.href = "/vi"; return { ok: false, error: "login" }; }
    if (res.status === 429) return { ok: false, error: "fast" };
    return res.ok ? await res.json() : { ok: false, error: "server" };
  } catch { return { ok: false, error: "network" }; }
}

const COMMON: Record<string, string> = {
  login: "Phiên đăng nhập đã hết, đang mở lại trang đăng nhập.", fast: "Bạn thao tác nhanh quá, chờ một phút nhé.",
  network: "Mạng chập chờn, bạn thử lại nhé.", server: "Chưa làm được, bạn thử lại sau ít phút.",
};
export const explain = (error: string | undefined, own: Record<string, string>) => own[error ?? ""] ?? COMMON[error ?? ""] ?? COMMON.server;
