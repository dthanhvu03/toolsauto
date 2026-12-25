"use client";
// Trang video: nhớ khách tới từ video của trang nào (cho mọi sự kiện GA sau đó) và đếm mỗi việc một lần mỗi phiên.
import { useEffect } from "react";
import { setSource } from "@/lib/track";

function once(id: number, viec: "xem" | "mua") {
  const key = `md_vid_${id}_${viec}`;
  try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, "1"); } catch { /* chặn lưu trữ: vẫn đếm */ }
  navigator.sendBeacon?.("/danh-muc/video/dem", new Blob([JSON.stringify({ so: id, viec })], { type: "application/json" }));
}

export function VideoVisit({ id, source, page, way }: { id: number; source: string; page: string; way: string }) {
  useEffect(() => {
    if (source) setSource({ utm_source: source, utm_medium: `video-${way}`, utm_campaign: page });
    once(id, "xem");
    const click = (e: MouseEvent) => { if ((e.target as Element | null)?.closest?.("[data-video-buy] a")) once(id, "mua"); };
    document.addEventListener("click", click, true);
    return () => document.removeEventListener("click", click, true);
  }, [id, source, page, way]);
  return null;
}
