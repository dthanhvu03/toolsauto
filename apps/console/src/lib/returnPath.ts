const KEY = "console.quay-lai";
const HOME = "/console";

/** Hết phiên giữa chừng: nhớ màn đang mở để đăng nhập xong về đúng chỗ. */
export function toLogin() {
  try { sessionStorage.setItem(KEY, window.location.pathname + window.location.search); } catch { /* không lưu được thì về Tổng quan */ }
  window.location.assign("/login");
}

/** Chỉ nhận đường trong /console, còn lại về Tổng quan. */
export function takeReturnPath(): string {
  try {
    const path = sessionStorage.getItem(KEY) ?? "";
    sessionStorage.removeItem(KEY);
    return /^\/console(\/|\?|$)/.test(path) ? path : HOME;
  } catch {
    return HOME;
  }
}
