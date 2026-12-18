// PLAN-240: bài kênh ZT báo mã 24 giờ qua (kênh web của bot cashback, chỉ máy chủ Next gọi kèm khoá chung).
const URL_ = process.env.WEB_CHANNEL_URL || "http://127.0.0.1:8093";
const SECRET = process.env.WEB_CHANNEL_SECRET || "";

export type Part = { t: string; href?: string };
export type VoucherPost = { id: string; at: string; lines: Part[][]; buttons: { text: string; url: string }[] };
export type Vouchers = { items: VoucherPost[]; push_key: string };

export async function getVouchers(): Promise<Vouchers | null> {
  if (!SECRET) return null;
  try {
    const res = await fetch(URL_ + "/vouchers", { headers: { "x-web-secret": SECRET }, cache: "no-store",
      signal: AbortSignal.timeout(5000) });
    if (!res.ok) return null;
    const data = await res.json();
    return Array.isArray(data?.items) ? { items: data.items, push_key: String(data.push_key ?? "") } : null;
  } catch {
    return null;
  }
}
