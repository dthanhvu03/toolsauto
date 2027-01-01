"use client";
// PLAN-287: trang hỏng lúc đang xem. App mở sẵn từ trước khi web cập nhật có thể xin file cũ đã mất → tự tải lại một lần.
import { useEffect, useState } from "react";

const KEY = "md_tai_lai", AGAIN_MS = 60_000;

export function Broken({ error }: { error: Error }) {
  const [wait, setWait] = useState(true);
  useEffect(() => {
    const old = error.name === "ChunkLoadError" || /load(ing)? (CSS )?chunk|dynamically imported module|module script failed/i.test(error.message);
    try {
      if (old && navigator.onLine && Date.now() - Number(sessionStorage.getItem(KEY) ?? 0) > AGAIN_MS) {
        sessionStorage.setItem(KEY, String(Date.now()));
        location.reload();
        return;
      }
    } catch { /* chặn lưu trữ: không tự tải lại, tránh lặp */ }
    setWait(false);
  }, [error]);
  if (wait) return null;
  return (
    <main className="wrap page">
      <section className="how"><div><h1>Trang chưa mở được</h1><p>Bạn tải lại giúp mình nhé.</p></div>
        <p><button type="button" className="btn main big" onClick={() => location.reload()}>Tải lại</button></p></section>
    </main>
  );
}
