// PLAN-240: bật / tắt / hỏi «báo mã mới» của trình duyệt này — dùng chung cho nút trong trang và popup mời bật.
// Đổi trạng thái thì phát sự kiện EVENT để mọi chỗ đang hiện cập nhật theo.
import { NO_SERVER, fail, sample, subscribe, type Say } from "./push";
import { track } from "./track";

export type PushState = "loading" | "unsupported" | "ios-install" | "denied" | "off" | "on" | "busy";
export const EVENT = "md:bao-ma";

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

export async function turnOn(vapidKey: string, say: Say): Promise<PushState> {
  const sub = await subscribe(vapidKey, say);
  if (typeof sub === "string") return sub;
  if (!(await post({ action: "on", subscription: sub.toJSON() }))?.on) return fail("server", NO_SERVER, say);
  track("voucher_alert_on");
  announce("on");
  await sample("Đã bật báo mã", "Có mã mới, máy sẽ báo như thế này.", "/ma-giam-gia");
  return "on";
}

// Chỉ báo máy chủ bỏ chủ đề mã, không huỷ đăng ký trình duyệt (ví có thể đang dùng chung).
export async function turnOff(): Promise<PushState> {
  const sub = await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();
  if (sub) await post({ action: "off", endpoint: sub.endpoint });
  announce("off");
  return "off";
}
