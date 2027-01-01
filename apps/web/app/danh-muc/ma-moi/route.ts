// PLAN-287: dấu của danh sách mã. LiveRefresh hỏi chỗ này mỗi 15 giây, đổi dấu mới tải lại trang mã.
// Nằm dưới /danh-muc vì WAF Cloudflare chặn (403) đường dẫn mới, kể cả /api/….
import { getVouchers, voucherStamp } from "@/lib/vouchers";

export const dynamic = "force-dynamic";

export async function GET() {
  const v = await getVouchers();
  return Response.json({ stamp: v ? voucherStamp(v) : null }, { headers: { "cache-control": "no-store", "x-robots-tag": "noindex" } });
}
