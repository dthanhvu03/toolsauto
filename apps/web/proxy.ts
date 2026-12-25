// Mở thẳng một trang ví khi chưa đăng nhập: về trang đăng nhập, đăng nhập xong quay lại đúng trang đó.
// Chỉ nhìn cookie có hay không; phiên hết hạn thì trang tự kiểm lại với kênh web (lib/wallet.ts).
import { NextResponse, type NextRequest } from "next/server";
import { WALLET_PATH } from "@/lib/wallet-text";

export const config = { matcher: ["/vi/:muc"] };

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (request.cookies.has("vi_phien") || !WALLET_PATH.test(pathname)) return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = "/vi";
  url.search = "";
  url.searchParams.set("toi", WALLET_PATH.test(pathname + search) ? pathname + search : pathname);
  return NextResponse.redirect(url);
}
