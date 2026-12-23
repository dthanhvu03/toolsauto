"use client";
// Vỏ của tờ «Cài đặt», gắn một lần ở layout. Nội dung (Settings) chỉ tải khi khách mở.
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { Sheet } from "./Sheet";

const Settings = dynamic(() => import("./Settings"), { ssr: false, loading: () => <div className="sheet-loading"><i className="spin" aria-hidden="true" />Đang mở…</div> });

export function SettingsSheet() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const click = (e: MouseEvent) => { if ((e.target as Element | null)?.closest?.("[data-settings]")) setOpen(true); };
    document.addEventListener("click", click);
    return () => document.removeEventListener("click", click);
  }, []);
  return <Sheet open={open} onClose={() => setOpen(false)} title="Cài đặt" className="set-sheet"><div className="sheet-body"><Settings onLeave={() => setOpen(false)} /></div></Sheet>;
}
