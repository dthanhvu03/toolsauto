// PLAN-240: «Sản phẩm đã tìm» voucher, chỉ lưu trên máy khách (localStorage), máy chủ không lưu gì.
export type Searched = { link: string; name: string; image: string; at: number };
const KEY = "md_tim_voucher";
const MAX = 12;

export function readSearched(): Searched[] {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(list) ? list.filter((x) => x && typeof x.link === "string").slice(0, MAX) : [];
  } catch { return []; }
}

export function writeSearched(list: Searched[]): void {
  try { localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX))); } catch { /* chế độ ẩn danh / đầy bộ nhớ */ }
}

export function rememberSearched(item: Searched): void {
  writeSearched([item, ...readSearched().filter((x) => x.link !== item.link)]);
}
