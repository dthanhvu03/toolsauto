"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { MENU, SHOP_TABS } from "@/lib/site";

const SHOP_PATHS: string[] = SHOP_TABS.map((t) => t.href);

export function Nav() {
  const path = usePathname();
  const active = (href: string) => (href === "/" ? SHOP_PATHS.includes(path) : path.startsWith(href));
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    // Điện thoại: menu cuộn ngang, đưa mục đang mở vào tầm nhìn (không cuộn cả trang)
    const nav = ref.current, current = nav?.querySelector<HTMLElement>("[aria-current=page]");
    if (nav && current && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = current.offsetLeft - 20;
  }, [path]);
  return (
    <nav aria-label="Menu chính" className="nav" ref={ref}>
      {MENU.map((m) => (
        <Link key={m.href} href={m.href} aria-current={active(m.href) ? "page" : undefined}>{m.label}</Link>
      ))}
    </nav>
  );
}

export function ShopTabs() {
  const path = usePathname();
  if (!SHOP_PATHS.includes(path)) return null;
  return (
    <nav aria-label="Trang mua hàng" className="tabs wrap">
      {SHOP_TABS.map((t) => (
        <Link key={t.href} href={t.href} aria-current={path === t.href ? "page" : undefined}>{t.label}</Link>
      ))}
    </nav>
  );
}
