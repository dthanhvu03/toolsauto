"use client";
// PLAN-240: trang đang mở thì tự tải lại dữ liệu máy chủ mỗi `every` giây (chỉ khi tab đang hiện), để mã mới hiện kịp.
// Mất mạng thì thôi: tải hỏng là Next chuyển khách sang trang «mất mạng» (PLAN-287).
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export function LiveRefresh({ every = 15 }: { every?: number }) {
  const router = useRouter();
  useEffect(() => {
    const tick = () => { if (document.visibilityState === "visible" && navigator.onLine) router.refresh(); };
    const timer = setInterval(tick, every * 1000);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
  }, [router, every]);
  return null;
}
