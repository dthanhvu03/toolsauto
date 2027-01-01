"use client";
// PLAN-236: khung app trên điện thoại. Tab đáy cho 4 việc chính, nút «Thêm» mở tờ menu trượt lên,
// trang chi tiết (deal / AI Store) có nút quay lại và ẩn tab đáy để thanh mua nằm sát đáy.
// Máy tính không thấy phần này (CSS ẩn trên 760px), menu trên đầu giữ như cũ.
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "./Icon";
import { SearchBar } from "./SearchBar";
import { Sheet } from "./Sheet";
import { canGoBack, moved, onPop } from "@/lib/nav";
import { SHOP_TABS } from "@/lib/site";

const SHOP_PATHS: string[] = SHOP_TABS.map((t) => t.href);

export const TABS = [
  { href: "/", label: "Deal", icon: "home" },
  { href: "/ma-giam-gia", label: "Mã giảm", icon: "tag" },
  { href: "/tim-kiem", label: "Tìm món", icon: "search" },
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
  if (href === "/tim-kiem" && path === "/kiem-tra") return true; // dán link vào ô tìm là sang đây
  return path === href || path.startsWith(`${href}/`);
}

/** Android: tắt bàn phím bằng nút lùi thì ô vẫn được chọn, menu đáy ẩn mãi → bỏ chọn khi bàn phím vừa đóng. */
function useKeyboardClose() {
  useEffect(() => {
    const view = window.visualViewport;
    if (!view || !matchMedia("(pointer:coarse)").matches) return;
    let old = view.height * view.scale;
    const size = () => {
      const now = view.height * view.scale, field = document.activeElement;
      if (now - old > 120 && (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement)) field.blur();
      old = now;
    };
    view.addEventListener("resize", size);
    return () => view.removeEventListener("resize", size);
  }, []);
}

export function TabBar() {
  const path = usePathname();
  useKeyboardClose();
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
  useEffect(() => { addEventListener("popstate", onPop); return () => removeEventListener("popstate", onPop); }, []);
  useEffect(() => moved(path), [path]);
  if (!isDetail(path)) return null;
  const fallback = path.startsWith("/ai-store") ? "/ai-store" : "/";
  return (
    <button type="button" className="app-back" aria-label="Quay lại"
      onClick={() => (canGoBack() ? router.back() : router.push(fallback))}>
      <Icon name="back" size={22} />
    </button>
  );
}

/** Kính lúp trên đầu: điện thoại đã có tab «Tìm món», trang chủ đã có ô tìm → chỉ hiện ở chỗ chưa có ô tìm nào. */
export function HeaderSearch() {
  const path = usePathname();
  if (path === "/" || path === "/tim-kiem") return null;
  return <Link href="/tim-kiem" className={isDetail(path) ? "app-search always" : "app-search"} aria-label="Tìm món"><Icon name="search" size={21} /></Link>;
}

/** Máy tính: ô tìm kiếm lớn luôn nằm trên đầu trang (CSS ẩn trên điện thoại). Ở trang tìm kiếm thì giữ chữ khách vừa gõ. */
export function HeaderSearchBar() {
  const path = usePathname();
  const q = useSearchParams().get("q") ?? "";
  const text = path === "/tim-kiem" ? q : "";
  return <div className="head-search"><SearchBar key={text} q={text} focus={path === "/tim-kiem" && !text} id="tim-mon-dau" /></div>;
}

export function MoreMenu() {
  const [open, setOpen] = useState(false);
  const path = usePathname();
  useEffect(() => setOpen(false), [path]);
  return (
    <>
      <button type="button" className="app-more" aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <Icon name="menu" size={22} /><span className="sr">Thêm</span>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title="Thêm">
            <nav className="sheet-list" aria-label="Các trang khác">
              {MORE.map((m) => (
                <Link key={m.href} href={m.href} aria-current={path === m.href ? "page" : undefined}>
                  <span className="sheet-ic"><Icon name={m.icon} size={20} /></span>{m.label}</Link>
              ))}
            </nav>
            <button type="button" className="sheet-set" data-settings onClick={() => setOpen(false)}><span className="sheet-ic"><Icon name="gear" size={20} /></span>Cài đặt<small>Thông báo, gu, cài app, tài khoản</small></button>
      </Sheet>
    </>
  );
}
