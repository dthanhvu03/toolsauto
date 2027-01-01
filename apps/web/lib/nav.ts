// PLAN-287: nhớ khách đã đi mấy trang trong lần mở này. `document.referrer` không đổi khi chuyển trang trong Next, nên app
// vừa mở từ màn hình chính thì nút quay lại luôn tưởng không có trang trước.
let depth = 0, popped = false, last = "";
/** Số món đã mở ở từng danh sách, để quay lại đúng chỗ đang cuộn. */
const opened = new Map<string, number>();
const here = () => location.pathname + location.search;

let forget: ReturnType<typeof setTimeout> | undefined;

export function onPop(): void {
  popped = true;
  clearTimeout(forget); // lùi mà chỉ đổi tham số (?cat=) thì moved không chạy: tự bỏ cờ
  forget = setTimeout(() => { popped = false; }, 3000);
}
/** Gọi sau mỗi lần đổi trang. */
export function moved(path: string): void {
  if (last && last !== path) depth = popped ? Math.max(0, depth - 1) : depth + 1;
  last = path;
  popped = false;
}
/** Còn trang trước của mình để lùi về. */
export function canGoBack(): boolean {
  return depth > 0 || (window.history.length > 1 && document.referrer.startsWith(location.origin));
}
export function keepOpened(list: string, count: number): void { opened.set(`${here()} ${list}`, count); }
/** Chỉ dùng khi khách vừa quay lại; vào mới thì danh sách bắt đầu từ đầu. */
export function openedBefore(list: string): number { return popped ? opened.get(`${here()} ${list}`) ?? 0 : 0; }

/** Đang mở như app đã cài (không có thanh địa chỉ). */
export const isApp = () => typeof window !== "undefined"
  && (matchMedia("(display-mode: standalone)").matches || !!(navigator as Navigator & { standalone?: boolean }).standalone);
