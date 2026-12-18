"use client";
// PLAN-237: nút bật thông báo đẩy trên trang Ví (khách Google): đơn ghi nhận, tiền vào ví, rút tiền… hiện trên máy
// như tin nhắn app. iPhone chỉ nhận khi đã cài app (iOS 16.4+), nên chỉ cách cài trước.
import { useEffect, useState } from "react";
import { Icon } from "./Icon";

type State = "loading" | "unsupported" | "ios-install" | "denied" | "off" | "on" | "busy";

const b64ToBytes = (s: string) => {
  const raw = atob((s + "=".repeat((4 - (s.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
};

async function post(body: unknown): Promise<boolean> {
  const res = await fetch("/api/tai-khoan/thong-bao", { method: "POST", headers: { "content-type": "application/json" },
    credentials: "same-origin", body: JSON.stringify(body) }).catch(() => null);
  return Boolean(res?.ok);
}

export function PushToggle({ vapidKey }: { vapidKey: string }) {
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
      setState(sub ? "on" : "off");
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
      if (await post({ action: "on", subscription: sub.toJSON() })) {
        setState("on"); setNote("Đã bật. Có đơn mới hay tiền vào ví, máy sẽ báo.");
        (window as Window & { gtag?: (...a: unknown[]) => void }).gtag?.("event", "push_on");
      } else { await sub.unsubscribe().catch(() => null); setState("off"); setNote("Chưa bật được, bạn thử lại sau nhé."); }
    } catch { setState("off"); setNote("Chưa bật được, bạn thử lại sau nhé."); }
  }

  async function turnOff() {
    setState("busy"); setNote("");
    const reg = await navigator.serviceWorker.getRegistration();
    const sub = await reg?.pushManager.getSubscription();
    if (sub) { await post({ action: "off", endpoint: sub.endpoint }); await sub.unsubscribe().catch(() => null); }
    setState("off");
  }

  if (state === "loading" || state === "unsupported") return null;
  return (
    <section className="panel push-panel">
      <div className="push-head"><span className="push-ic"><Icon name="spark" size={20} /></span>
        <div><h2>Thông báo về máy</h2><p className="fine">Báo khi đơn được ghi nhận, tiền vào ví, rút tiền xong.</p></div></div>
      {state === "ios-install" ? (
        <p className="hint">iPhone chỉ nhận thông báo khi đã <b>cài app</b>: bấm Chia sẻ → Thêm vào MH chính, mở app rồi bật ở đây.</p>
      ) : state === "denied" ? (
        <p className="hint">Bạn đã chặn thông báo cho web này. Mở cài đặt trình duyệt → Quyền của trang → Thông báo → Cho phép.</p>
      ) : state === "on" ? (
        <button type="button" className="btn ghost" onClick={turnOff}>Đang bật · Tắt thông báo</button>
      ) : (
        <button type="button" className="btn main big" disabled={state === "busy"} onClick={turnOn}>
          {state === "busy" ? "Đang bật…" : "Bật thông báo"}</button>
      )}
      {note ? <p className="fine" role="status">{note}</p> : null}
    </section>
  );
}
