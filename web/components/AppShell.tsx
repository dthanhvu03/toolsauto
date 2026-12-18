"use client";
// PLAN-236: khung app trên điện thoại. Tab đáy cho 4 việc chính, nút «Thêm» mở tờ menu trượt lên,
// trang chi tiết (deal / AI Store) có nút quay lại và ẩn tab đáy để thanh mua nằm sát đáy.
// Máy tính không thấy phần này (CSS ẩn trên 760px), menu trên đầu giữ như cũ.
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./Icon";
import { InstallItem } from "./Install";
import { SHOP_TABS } from "@/lib/site";

const SHOP_PATHS: string[] = SHOP_TABS.map((t) => t.href);

export const TABS = [
  { href: "/", label: "Deal", icon: "home" },
  { href: "/ma-giam-gia", label: "Mã giảm", icon: "tag" },
  { href: "/kiem-tra", label: "Kiểm tra", icon: "search" },
  { href: "/vi", label: "Ví", icon: "wallet" },
] as const;

const MORE = [
  { href: "/flash-sale", label: "Flash Sale", icon: "flash" },
  { href: "/tiktok", label: "Deal TikTok", icon: "bag" },
  { href: "/tet", label: "Sắm Tết", icon: "star" },
  { href: "/ai-store", label: "AI Store", icon: "spark" },
  { href: "/hoan-tien", label: "Hoàn tiền là gì", icon: "wallet" },
  { href: "/tra-cuu", label: "Tra cứu đơn", icon: "receipt" },
  { href: "/tin-cay", label: "Vì sao tin được", icon: "shield" },
] as const;

/** Trang chi tiết: có thanh mua ở đáy, dùng nút quay lại thay cho tab. */
export function isDetail(path: string): boolean {
  return /^\/(deal|ai-store)\/[^/]+/.test(path);
}

function tabActive(href: string, path: string): boolean {
  if (href === "/") return SHOP_PATHS.includes(path) || path.startsWith("/danh-muc") || path.startsWith("/deal/");
  return path === href || path.startsWith(`${href}/`);
}

export function TabBar() {
  const path = usePathname();
  if (isDetail(path)) return null;
  return (
    <nav className="tabbar" aria-label="Thanh điều hướng">
      {TABS.map((t) => (
        <Link key={t.href} href={t.href} prefetch={t.href === "/vi" ? false : undefined}
          aria-current={tabActive(t.href, path) ? "page" : undefined}>
          <Icon name={t.icon} size={22} /><span>{t.label}</span>
        </Link>
      ))}
    </nav>
  );
}

export function BackButton() {
  const path = usePathname();
  const router = useRouter();
  if (!isDetail(path)) return null;
  const fallback = path.startsWith("/ai-store") ? "/ai-store" : "/";
  return (
    <button type="button" className="app-back" aria-label="Quay lại"
      onClick={() => (window.history.length > 1 && document.referrer.startsWith(location.origin) ? router.back() : router.push(fallback))}>
      <Icon name="back" size={22} />
    </button>
  );
}

export function MoreMenu() {
  const [open, setOpen] = useState(false);
  const path = usePathname();
  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    document.body.classList.add("sheet-open");
    return () => { document.removeEventListener("keydown", onKey); document.body.classList.remove("sheet-open"); };
  }, [open]);
  return (
    <>
      <button type="button" className="app-more" aria-expanded={open} aria-controls="them" onClick={() => setOpen(true)}>
        <Icon name="menu" size={22} /><span className="sr">Thêm</span>
      </button>
      {open ? createPortal(
        <div className="sheet-wrap" onClick={() => setOpen(false)}>
          <div id="them" className="sheet" role="dialog" aria-modal="true" aria-label="Thêm" onClick={(e) => e.stopPropagation()}>
            <div className="sheet-grip" aria-hidden="true" />
            <div className="sheet-head"><b>Thêm</b>
              <button type="button" onClick={() => setOpen(false)} aria-label="Đóng"><Icon name="close" size={20} /></button></div>
            <nav className="sheet-list" aria-label="Các trang khác">
              {MORE.map((m) => (
                <Link key={m.href} href={m.href} aria-current={path === m.href ? "page" : undefined}>
                  <span className="sheet-ic"><Icon name={m.icon} size={20} /></span>{m.label}</Link>
              ))}
            </nav>
            <InstallItem />
          </div>
        </div>, document.body,  // ra ngoài thanh trên để nằm trên tab đáy
      ) : null}
    </>
  );
}
