"use client";
// PLAN-236 (3): bấm Kiểm tra là thấy ngay đang làm (món ngoài danh sách cần vài giây lấy giá), tránh bấm lại.
// Form được gắn key theo link nên trang kết quả mới vẽ lại nút; phòng hờ tự trả nút sau 25 giây.
import { useEffect, useRef, useState } from "react";

export function SubmitPending({ label, busy = "Đang kiểm tra…", note = "Đang lấy giá và tiền hoàn, thường vài giây…" }:
  { label: string; busy?: string; note?: string }) {
  const [pending, setPending] = useState(false);
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const form = ref.current?.form;
    if (!form) return;
    const on = () => setPending(true);
    const off = () => setPending(false);
    form.addEventListener("submit", on);
    addEventListener("pageshow", off);
    return () => { form.removeEventListener("submit", on); removeEventListener("pageshow", off); };
  }, []);
  useEffect(() => {
    if (!pending) return;
    const t = setTimeout(() => setPending(false), 25000);
    return () => clearTimeout(t);
  }, [pending]);
  return (
    <>
      <button ref={ref} type="submit" aria-busy={pending} className={pending ? "is-busy" : undefined}>
        {pending ? <><i className="spin" aria-hidden="true" />{busy}</> : label}</button>
      {pending ? <p className="pending-note" role="status">{note}</p> : null}
    </>
  );
}
