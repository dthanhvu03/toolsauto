"use client";
// PLAN-287: app để nền lâu rồi mở lại → lấy giá, ví, mã mới mà không mất chỗ đang xem. Mất mạng thì đợi có mạng mới lấy:
// Next tải dữ liệu hỏng sẽ chuyển hẳn sang trang «mất mạng».
import { useRouter } from "next/navigation";
import { useEffect } from "react";

const AWAY_MS = 5 * 60_000;

export function Resume() {
  const router = useRouter();
  useEffect(() => {
    let left = 0;
    const back = () => {
      if (document.visibilityState === "hidden") { left ||= Date.now(); return; }
      if (!left || !navigator.onLine) return; // chưa có mạng: giữ `left`, sự kiện online gọi lại
      if (Date.now() - left > AWAY_MS) router.refresh();
      left = 0;
    };
    document.addEventListener("visibilitychange", back);
    addEventListener("online", back);
    return () => { document.removeEventListener("visibilitychange", back); removeEventListener("online", back); };
  }, [router]);
  return null;
}
