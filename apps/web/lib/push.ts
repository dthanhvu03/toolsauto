// Bước chung khi bật thông báo (báo mã, báo ví): xin quyền → đăng ký trình duyệt → thông báo thử.
// Hỏng ở đâu thì nói rõ ở đó qua `say`: trình duyệt hay giấu hộp hỏi hoặc chặn dịch vụ đẩy mà không báo gì cho khách.
import { isApp } from "./nav";
import { SITE_NAME } from "./site";
import { track } from "./track";

export type Say = (note: string) => void;
export type Failed = "denied" | "off";

/** App đã cài không có thanh địa chỉ: chỉ đường trong cài đặt máy. */
export const denied = () => isApp() ? `Bạn đã chặn thông báo. Vào Cài đặt máy → Thông báo → ${SITE_NAME} → Cho phép, rồi mở lại app.`
  : "Bạn đã chặn thông báo. Bấm biểu tượng cạnh địa chỉ web → Thông báo → Cho phép, rồi tải lại trang.";
const ASKING = "Bấm «Cho phép» ở hộp hỏi của trình duyệt. Không thấy hộp hỏi? Bấm biểu tượng chuông hoặc ổ khoá cạnh địa chỉ web.";
const DISMISSED = "Trình duyệt chưa được cho phép. Bật lại rồi chọn «Cho phép» nhé.";
const NO_SERVICE = "Trình duyệt này không kết nối được dịch vụ thông báo. Bạn thử bằng Chrome hoặc Edge. Brave: Cài đặt → Quyền riêng tư → bật dịch vụ Google cho tin đẩy.";
export const NO_SERVER = "Máy chủ chưa ghi nhận được. Bạn thử lại sau ít phút nhé.";

const b64ToBytes = (s: string) => {
  const raw = atob((s + "=".repeat((4 - (s.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
};
const within = <T,>(job: Promise<T>, ms: number) => Promise.race([job, new Promise<never>((_, no) => setTimeout(() => no(new Error("timeout")), ms))]);

export function fail(reason: "denied" | "dismissed" | "service" | "server", note: string, say: Say): Failed {
  track("push_fail", { reason });
  say(note);
  return reason === "denied" ? "denied" : "off";
}

/** Đăng ký của trình duyệt, hoặc trạng thái hỏng (đã báo lý do qua `say`). */
export async function subscribe(vapidKey: string, say: Say): Promise<PushSubscription | Failed> {
  say("");
  const hint = setTimeout(() => say(ASKING), 1200);
  const perm = await Notification.requestPermission().finally(() => clearTimeout(hint));
  if (perm === "denied") return fail("denied", denied(), say);
  if (perm !== "granted") return fail("dismissed", DISMISSED, say);
  say("");
  try {
    const reg = await within(navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(() => navigator.serviceWorker.ready), 15000);
    return (await reg.pushManager.getSubscription())
      ?? await within(reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(vapidKey) }), 20000);
  } catch { return fail("service", NO_SERVICE, say); }
}

/** Hiện ngay một thông báo trên máy này để khách thấy nó trông ra sao, và biết máy có đang chặn không. */
export async function sample(title: string, body: string, url: string): Promise<void> {
  try { // thông báo thử hỏng thì việc bật vẫn tính là xong
    const reg = await navigator.serviceWorker.getRegistration();
    await reg?.showNotification(title, { body, icon: "/pwa/icon-192.png", badge: "/pwa/badge-96.png", tag: "thu", renotify: true, data: { url }, lang: "vi" } as NotificationOptions);
  } catch { /* máy không cho hiện */ }
}

/** Trang web không biết được hệ điều hành có đang ẩn thông báo hay không: chỉ đường để khách tự kiểm. */
export function unseen(): string {
  const ua = navigator.userAgent;
  return /Windows/i.test(ua) ? "Không thấy ở góc màn hình? Windows: Cài đặt → Hệ thống → Thông báo, bật cho trình duyệt và tắt «Không làm phiền»."
    : /iPhone|iPad|iPod/i.test(ua) ? `Không thấy? iPhone: Cài đặt → Thông báo → ${SITE_NAME} → Cho phép, và tắt chế độ Tập trung.`
    : /Mac/i.test(ua) ? "Không thấy? Mac: Cài đặt hệ thống → Thông báo, bật cho trình duyệt và tắt chế độ Tập trung."
    : `Không thấy? Vào Cài đặt máy → Thông báo, bật cho ${isApp() ? SITE_NAME : "trình duyệt"} và tắt «Không làm phiền».`;
}
