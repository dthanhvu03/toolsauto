"use client";
// PLAN-240: «Báo tôi khi có mã mới» không cần đăng nhập. Dùng chung sw.js và khoá VAPID với ví (PLAN-237).
import { useEffect, useState } from "react";
import { EVENT, current, turnOn, type PushState } from "@/lib/voucherPush";
import { Icon } from "./Icon";

export function VoucherAlertToggle({ vapidKey }: { vapidKey: string }) {
  const [state, setState] = useState<PushState>("loading");
  const [note, setNote] = useState("");

  useEffect(() => {
    current().then(setState, () => setState("unsupported"));
    const sync = (e: Event) => { setState((e as CustomEvent<PushState>).detail); setNote(""); };
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);

  async function on() {
    setState("busy"); setNote("");
    const s = await turnOn(vapidKey);
    setState(s);
    setNote(s === "off" ? "Chưa bật được, bạn thử lại sau nhé." : "");
  }

  if (state === "loading" || state === "unsupported") return null;
  // Đã bật thì chỉ còn một dòng, chỉnh ở tờ «Cài đặt».
  if (state === "on") return <p className="alert-on"><Icon name="check" size={16} />Đang bật báo mã · <button type="button" data-settings>Cài đặt</button></p>;
  return (
    <div className="alert-box">
      <span className="alert-ic"><Icon name="spark" size={20} /></span>
      <div className="alert-text">
        <strong>Báo mã mới về máy</strong>
        <span>{state === "ios-install" ? "iPhone: Chia sẻ → Thêm vào MH chính, mở app rồi bật."
          : state === "denied" ? "Bạn đã chặn thông báo. Mở cài đặt trang → Thông báo → Cho phép."
          : note || "Có mã là máy báo ngay. Không cần đăng nhập."}</span>
      </div>
      {state === "off" || state === "busy" ? (
        <button type="button" className="btn main small" disabled={state === "busy"} onClick={on}>
          {state === "busy" ? "Đang bật…" : "Bật"}</button>
      ) : null}
    </div>
  );
}
