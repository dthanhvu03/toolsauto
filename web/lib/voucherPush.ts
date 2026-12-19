// PLAN-240: bật / tắt / hỏi «báo mã mới» của trình duyệt này — dùng chung cho nút trong trang và popup mời bật.
// Đổi trạng thái thì phát sự kiện EVENT để mọi chỗ đang hiện cập nhật theo.
export type PushState = "loading" | "unsupported" | "ios-install" | "denied" | "off" | "on" | "busy";
export const EVENT = "md:bao-ma";

const b64ToBytes = (s: string) => {
  const raw = atob((s + "=".repeat((4 - (s.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
};

async function post(body: unknown): Promise<{ ok?: boolean; on?: boolean } | null> {
  const res = await fetch("/api/bao-ma", { method: "POST", headers: { "content-type": "application/json" },
    credentials: "same-origin", body: JSON.stringify(body) }).catch(() => null);
  return res?.ok ? res.json().catch(() => null) : null;
}

const announce = (state: PushState) => window.dispatchEvent(new CustomEvent(EVENT, { detail: state }));

export async function current(): Promise<PushState> {
  const ios = /iPhone|iPad|iPod/i.test(navigator.userAgent);
  const standalone = matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone;
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    return ios && !standalone ? "ios-install" : "unsupported";
  }
  if (Notification.permission === "denied") return "denied";
  const reg = await navigator.serviceWorker.getRegistration();
  const sub = await reg?.pushManager.getSubscription();
  return sub && (await post({ action: "status", endpoint: sub.endpoint }))?.on ? "on" : "off";
}

export async function turnOn(vapidKey: string): Promise<PushState> {
  try {
    const perm = await Notification.requestPermission();
    if (perm !== "granted") return perm === "denied" ? "denied" : "off";
    const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(() => navigator.serviceWorker.ready);
    const sub = (await reg.pushManager.getSubscription())
      ?? await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(vapidKey) });
    if (!(await post({ action: "on", subscription: sub.toJSON() }))?.on) return "off";
    (window as Window & { gtag?: (...a: unknown[]) => void }).gtag?.("event", "voucher_alert_on");
    announce("on");
    return "on";
  } catch { return "off"; }
}

// Chỉ báo máy chủ bỏ chủ đề mã, không huỷ đăng ký trình duyệt (ví có thể đang dùng chung).
export async function turnOff(): Promise<PushState> {
  const sub = await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();
  if (sub) await post({ action: "off", endpoint: sub.endpoint });
  announce("off");
  return "off";
}
