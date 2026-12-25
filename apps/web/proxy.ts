// Hai việc trước khi vào trang:
//  - /vi/<mục> khi chưa đăng nhập: về trang đăng nhập, xong quay lại đúng trang đó. Chỉ nhìn cookie có hay không;
//    phiên hết hạn thì trang tự kiểm lại với kênh web (lib/wallet.ts).
//  - /ai-store/<món> sai hoặc thiếu hậu tố: 301 về địa chỉ đúng; không rõ món nào thì về ô tìm AI Store. Giữ nguyên UTM.
import { NextResponse, type NextRequest } from "next/server";
import { canonicalSlug, slugWords } from "@/lib/ai-find";
import type { AiItem, AiStore } from "@/lib/api";
import { WALLET_PATH } from "@/lib/wallet-text";

export const config = { matcher: ["/vi/:muc", "/ai-store/:mon"] };

const API = process.env.SITE_API_URL ?? "http://127.0.0.1:8091";
const FRESH = 60_000; // như bộ đệm của trang
let items: AiItem[] = [], readAt = 0, reading: Promise<void> | null = null;

/** Danh sách món, đọc lại sau 60 giây. API lỗi thì dùng bản cũ; chưa có bản nào thì trả rỗng. */
async function aiItems(): Promise<AiItem[]> {
  if (Date.now() - readAt < FRESH) return items;
  reading ??= (async () => {
    try {
      const res = await fetch(`${API}/api/site/ai-store`, { cache: "no-store", signal: AbortSignal.timeout(2500) });
      if (res.ok) items = ((await res.json()) as AiStore).groups.flatMap((g) => g.items);
    } catch { /* giữ bản cũ */ } finally { readAt = Date.now() - (items.length ? 0 : FRESH - 3000); reading = null; }
  })();
  await reading;
  return items;
}

async function aiStore(request: NextRequest) {
  let slug = request.nextUrl.pathname.slice("/ai-store/".length);
  try { slug = decodeURIComponent(slug); } catch { /* mã hoá hỏng: dùng nguyên văn */ }
  const list = await aiItems();
  if (!list.length || list.some((i) => i.slug === slug)) return NextResponse.next();
  const url = request.nextUrl.clone(), right = canonicalSlug(slug, list);
  if (right) {
    url.pathname = `/ai-store/${right}`;
    return NextResponse.redirect(url, { status: 301, headers: { "cache-control": "public, max-age=3600" } });
  }
  url.pathname = "/ai-store";
  const q = slugWords(slug);
  if (q) url.searchParams.set("q", q);
  return NextResponse.redirect(url, 302);
}

export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/ai-store/")) return aiStore(request);
  if (request.cookies.has("vi_phien") || !WALLET_PATH.test(pathname)) return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = "/vi";
  url.search = "";
  url.searchParams.set("toi", WALLET_PATH.test(pathname + search) ? pathname + search : pathname);
  return NextResponse.redirect(url);
}
