"use client";
// Tờ trượt dùng chung (mua có hoàn, menu Thêm, ví). Thư viện (Ark UI, ~36 KB) tải lúc trang rảnh hoặc khi khách bấm mở,
// để trang chủ và trang mã không nặng thêm lúc mở.
import { useEffect, useState, type ComponentType } from "react";
import type { SheetProps } from "./SheetDrawer";

const load = () => import("./SheetDrawer");

/** `onFail`: không tải được phần tờ trượt (mất mạng, web vừa cập nhật). */
export function Sheet({ onFail, ...props }: SheetProps & { onFail?: () => void }) {
  const [View, setView] = useState<ComponentType<SheetProps> | null>(null);
  const { open, onClose } = props;
  useEffect(() => {
    const warm = () => { load().catch(() => { /* bấm mở sẽ thử lại */ }); };
    const later = () => ("requestIdleCallback" in window ? requestIdleCallback(warm, { timeout: 4000 }) : setTimeout(warm, 1500));
    if (document.readyState === "complete") { later(); return; }
    addEventListener("load", later, { once: true });
    return () => removeEventListener("load", later);
  }, []);
  useEffect(() => {
    if (open && !View) load().then((m) => setView(() => m.default)).catch(() => { onClose(); onFail?.(); });
  }, [open, View]); // eslint-disable-line react-hooks/exhaustive-deps
  return View ? <View {...props} /> : null;
}
