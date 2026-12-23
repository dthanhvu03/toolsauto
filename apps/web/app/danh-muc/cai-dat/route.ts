// Dữ liệu cho tờ Cài đặt: đang đăng nhập bằng gì, khoá thông báo. Không có số tiền hay thông tin cá nhân.
// Nằm dưới /danh-muc vì WAF Cloudflare chặn đường dẫn mới.
import { getMe } from "@/lib/account";
import { getVouchers } from "@/lib/vouchers";

export const dynamic = "force-dynamic";

export async function GET() {
  const [me, vouchers] = await Promise.all([getMe(), getVouchers()]);
  const user = me && me !== "closed" ? me : null;
  return Response.json({ channel: user?.channel ?? "", walletKey: user?.push_key ?? "", voucherKey: vouchers?.push_key ?? "" },
    { headers: { "cache-control": "private, no-store", "x-robots-tag": "noindex" } });
}
