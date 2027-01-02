"use client";
// PLAN-240: popup mời bật báo mã kiểu app — hiện sau vài giây ở lần vào trang mã, chỉ khi máy chưa bật và chưa chặn.
// Bấm «Để sau» thì 3 ngày không hỏi lại (nhớ trong máy). Xin quyền thông báo chỉ khi khách bấm «Bật thông báo».
import { useEffect, useState } from "react";
import { current, turnOn, type PushState } from "@/lib/voucherPush";
import { Icon } from "./Icon";
import { SAVED_EVENT } from "./VoucherCard";
import { SITE_NAME } from "@/lib/site";

const KEY = "md_bao_ma_hoi";
const QUIET_DAYS = 3;
const DELAY_MS = 25000; // PLAN-244: trước là 4 giây, popup che nút lưu mã ở màn hình đầu. Khách lưu một mã thì mời ngay.

export function VoucherPrompt({ vapidKey }: { vapidKey: string }) {
  const [state, setState] = useState<PushState | "hidden">("hidden");
  const [note, setNote] = useState("");

  useEffect(() => {
    let last = 0;
    try { last = Number(localStorage.getItem(KEY) ?? 0); } catch { /* chế độ riêng tư */ }
    if (Date.now() - last < QUIET_DAYS * 86400000) return;
    let timer: ReturnType<typeof setTimeout>;
    const ask = () => {
      removeEventListener(SAVED_EVENT, saved);
      current().then((s) => { if (s === "off" || s === "ios-install") setState(s); }, () => undefined);
    };
    const saved = () => { clearTimeout(timer); timer = setTimeout(ask, 1500); };
    timer = setTimeout(ask, DELAY_MS);
    addEventListener(SAVED_EVENT, saved);
    return () => { clearTimeout(timer); removeEventListener(SAVED_EVENT, saved); };
  }, []);

  function later() {
    try { localStorage.setItem(KEY, String(Date.now())); } catch { /* bỏ qua */ }
    setState("hidden");
  }

  async function on() {
    setState("busy");
    const s = await turnOn(vapidKey, setNote);
    if (s === "on") { setState("on"); setTimeout(() => setState("hidden"), 6000); }
    else setState(s); // bị chặn hay hỏng: giữ popup để khách đọc lý do
  }

  if (state === "hidden" || state === "loading" || state === "unsupported") return null;
  const ios = state === "ios-install";
  return (
    <div className="vprompt" role="dialog" aria-modal="false" aria-labelledby="vprompt-h">
      <button type="button" className="vprompt-x" aria-label="Đóng" onClick={later}><Icon name="close" size={18} /></button>
      <span className="vprompt-ic" aria-hidden>{state === "on" ? <Icon name="check" size={26} /> : "🎟"}</span>
      <div className="vprompt-body">
        <strong id="vprompt-h">{state === "on" ? "Đã bật báo mã" : "Nhận mã giảm giá ngay khi có?"}</strong>
        <p>{state === "on" ? "Vừa gửi một thông báo thử. Không thấy thì mở menu → Cài đặt để xem cách sửa."
          : note ? note
          : ios ? `iPhone: bấm Chia sẻ → Thêm vào MH chính, mở ${SITE_NAME} từ màn hình chính rồi bật báo mã.`
          : "Mã Shopee hết rất nhanh. Bật để máy hiện thông báo ngay khi có mã mới — không cần đăng nhập."}</p>
        {state === "on" ? null : (
          <div className="vprompt-act">
            {ios || state === "denied" ? null : (
              <button type="button" className="btn main" disabled={state === "busy"} onClick={on}>
                {state === "busy" ? "Đang bật…" : "Bật thông báo"}</button>
            )}
            <button type="button" className="btn ghost" onClick={later}>{ios || state === "denied" ? "Đã hiểu" : "Để sau"}</button>
          </div>
        )}
      </div>
    </div>
  );
}
