// Ảnh Shopee đúng cỡ (Lighthouse 18/12): ảnh gốc 0,5–0,9 MB; CDN Shopee cho bản thu nhỏ:
//  - `<id>_tn`: JPEG 320×320 (≈30 KB), cho ảnh nhỏ trong danh sách;
//  - `<id>@resize_w640_nl.webp`: WebP 640px (≈70 KB), cho ảnh lớn ở trang món.
// Chỉ đổi ảnh trên CDN Shopee đúng dạng /file/<id>; ảnh khác giữ nguyên.
const SHOPEE = /^(https:\/\/(?:cf\.shopee\.vn|down-[a-z]+\.img\.susercontent\.com)\/file\/[A-Za-z0-9-]+?)(?:_tn)?$/;

export function shopeeThumb(url: string): string {
  const m = SHOPEE.exec(url);
  return m ? `${m[1]}_tn` : url;
}

export function shopeeSized(url: string, width: 450 | 640): string {
  const m = SHOPEE.exec(url);
  return m ? `${m[1]}@resize_w${width}_nl.webp` : url;
}

export function isShopeeImage(url: string): boolean {
  return SHOPEE.test(url);
}
