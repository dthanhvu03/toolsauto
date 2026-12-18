"use client";
// PLAN-240: «Báo tôi khi có mã mới» không cần đăng nhập. Dùng chung sw.js và khoá VAPID với ví (PLAN-237).
// Tắt chỉ báo máy chủ bỏ chủ đề mã, không huỷ đăng ký trình duyệt (ví có thể đang dùng chung).
import { useEffect, useState } from "react";
import { Icon } from "./Icon";

type State = "loading" | "unsupported" | "ios-install" | "denied" | "off" | "on" | "busy";

const b64ToBytes = (s: string) => {
  const raw = atob((s + "=".repeat((4 - (s.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
};

async function post(body: unknown): Promise<{ ok?: boolean; on?: boolean } | null> {
  const res = await fetch("/api/bao-ma", { method: "POST", headers: { "content-type": "application/json" },
    credentials: "same-origin", body: JSON.stringify(body) }).catch(() => null);
  return res?.ok ? res.json().catch(() => null) : null;
}

export function VoucherAlertToggle({ vapidKey }: { vapidKey: string }) {
  const [state, setState] = useState<State>("loading");
  const [note, setNote] = useState("");

  useEffect(() => {
    (async () => {
      const ios = /iPhone|iPad|iPod/i.test(navigator.userAgent);
      const standalone = matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone;
      if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
        setState(ios && !standalone ? "ios-install" : "unsupported"); return;
      }
      if (Notification.permission === "denied") { setState("denied"); return; }
      const reg = await navigator.serviceWorker.getRegistration();
      const sub = await reg?.pushManager.getSubscription();
      setState(sub && (await post({ action: "status", endpoint: sub.endpoint }))?.on ? "on" : "off");
    })().catch(() => setState("unsupported"));
  }, []);

  async function turnOn() {
    setState("busy"); setNote("");
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") { setState(perm === "denied" ? "denied" : "off"); return; }
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(() => navigator.serviceWorker.ready);
      const sub = (await reg.pushManager.getSubscription())
        ?? await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(vapidKey) });
      if ((await post({ action: "on", subscription: sub.toJSON() }))?.on) {
        setState("on"); setNote("Đã bật. Có mã mới, máy sẽ báo.");
        (window as Window & { gtag?: (...a: unknown[]) => void }).gtag?.("event", "voucher_alert_on");
      } else { setState("off"); setNote("Chưa bật được, bạn thử lại sau nhé."); }
    } catch { setState("off"); setNote("Chưa bật được, bạn thử lại sau nhé."); }
  }

  async function turnOff() {
    setState("busy"); setNote("");
    const sub = await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();
    if (sub) await post({ action: "off", endpoint: sub.endpoint });
    setState("off"); setNote("Đã tắt báo mã.");
  }

  if (state === "loading" || state === "unsupported") return null;
  return (
    <div className="alert-box">
      <div className="push-head"><span className="push-ic"><Icon name="spark" size={20} /></span>
        <div><strong>Báo tôi khi có mã mới</strong>
          <p className="fine">Không cần đăng nhập. Kênh có mã mới là máy báo ngay.</p></div></div>
      {state === "ios-install" ? (
        <p className="hint">iPhone chỉ nhận thông báo khi đã <b>cài app</b>: bấm Chia sẻ → Thêm vào MH chính, mở app rồi bật ở đây.</p>
      ) : state === "denied" ? (
        <p className="hint">Bạn đã chặn thông báo cho web này. Mở cài đặt trình duyệt → Quyền của trang → Thông báo → Cho phép.</p>
      ) : state === "on" ? (
        <button type="button" className="btn ghost" onClick={turnOff}>Đang bật · Tắt báo mã</button>
      ) : (
        <button type="button" className="btn main" disabled={state === "busy"} onClick={turnOn}>
          {state === "busy" ? "Đang bật…" : "Bật báo mã"}</button>
      )}
      {note ? <p className="fine" role="status">{note}</p> : null}
    </div>
  );
}
