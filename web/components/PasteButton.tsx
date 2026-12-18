"use client";
// PLAN-236 (3): nút «Dán» một chạm cạnh ô dán link: đọc link vừa sao chép (iPhone hỏi «Cho phép dán» một lần),
// điền vào ô cùng khung; `submit` thì gửi luôn (Kiểm tra). Trình duyệt không cho đọc bộ nhớ thì nút không hiện.
import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";

export function PasteButton({ submit, className = "" }: { submit?: boolean; className?: string }) {
  const [ok, setOk] = useState(false);
  const [note, setNote] = useState("");
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => { setOk(Boolean(navigator.clipboard?.readText) && window.isSecureContext); }, []);
  useEffect(() => {
    if (!note) return;
    const t = setTimeout(() => setNote(""), 3500);
    return () => clearTimeout(t);
  }, [note]);
  if (!ok) return null;

  async function paste() {
    setNote("");
    let text = "";
    try { text = (await navigator.clipboard.readText()).trim(); } catch { setNote("Chưa được phép dán. Bạn giữ ô rồi chọn Dán nhé."); return; }
    if (!text) { setNote("Chưa có link nào được sao chép."); return; }
    const box = ref.current?.closest("form, label, .paste-box");
    const input = box?.querySelector<HTMLInputElement>("input:not([type=hidden]):not(.hp)")
      ?? ref.current?.closest("form")?.querySelector<HTMLInputElement>("input:not([type=hidden]):not(.hp)");
    if (!input) return;
    // Ô do React giữ giá trị: đặt qua setter gốc rồi báo sự kiện input để React nhận.
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, text.slice(0, 2000));
    input.dispatchEvent(new Event("input", { bubbles: true }));
    (window as Window & { gtag?: (...a: unknown[]) => void }).gtag?.("event", "link_paste_button");
    const form = input.form;
    if (submit && form) form.requestSubmit(); else input.focus();
  }

  return (
    <>
      <button ref={ref} type="button" className={`paste-btn ${className}`} onClick={paste} aria-label="Dán link vừa sao chép">
        <Icon name="clip" size={15} />Dán</button>
      {note ? <span className="paste-note" role="status">{note}</span> : null}
    </>
  );
}
