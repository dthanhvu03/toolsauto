"use client";
// PLAN-240: trang mã đang mở thì tự cập nhật, để mã mới hiện kịp. PLAN-287: mỗi `every` giây chỉ hỏi dấu của danh sách
// (vài chục byte), có mã mới mới tải lại; 5 phút tải lại một lần cho đúng «… phút trước».
// Mất mạng thì thôi: tải hỏng là Next chuyển khách sang trang «mất mạng».
import { useRouter } from "next/navigation";
import { useEffect, useRef } from "react";

const FULL_MS = 5 * 60_000;

export function LiveRefresh({ stamp, every = 15 }: { stamp: string; every?: number }) {
  const router = useRouter();
  const have = useRef(stamp), at = useRef(0);
  useEffect(() => { have.current = stamp; }, [stamp]);
  useEffect(() => {
    at.current = Date.now();
    let live = true;
    const tick = async () => {
      if (document.visibilityState !== "visible" || !navigator.onLine) return;
      let fresh = Date.now() - at.current > FULL_MS;
      if (!fresh) {
        try {
          const now = ((await (await fetch("/danh-muc/ma-moi", { cache: "no-store" })).json()) as { stamp: string | null }).stamp;
          fresh = now !== null && now !== have.current;
        } catch { return; }
      }
      if (!live || !fresh) return;
      at.current = Date.now();
      router.refresh();
    };
    const timer = setInterval(tick, every * 1000);
    document.addEventListener("visibilitychange", tick);
    return () => { live = false; clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
  }, [router, every]);
  return null;
}
