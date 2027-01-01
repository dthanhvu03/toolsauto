"use client";
// Menu các trang ví. Máy tính: cột trái; điện thoại: hàng nút cuộn ngang ở đầu trang.
import { Banknote, Handshake, House, LifeBuoy, Medal, Package, ScrollText } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

export const WALLET_PAGES = [
  { href: "/vi/rut-tien", label: "Rút tiền", icon: Banknote },
  { href: "/vi/don-hang", label: "Đơn hàng", icon: Package },
  { href: "/vi/moi-ban", label: "Mời bạn", icon: Handshake },
  { href: "/vi/hang", label: "Hạng", icon: Medal },
  { href: "/vi/ho-tro", label: "Hỗ trợ", icon: LifeBuoy },
  { href: "/vi/dieu-khoan", label: "Điều khoản", icon: ScrollText },
] as const;

export function WalletNav() {
  const path = usePathname();
  const nav = useRef<HTMLElement>(null);
  useEffect(() => { // điện thoại: kéo hàng nút để thấy mục đang mở
    const box = nav.current, on = box?.querySelector<HTMLElement>("[aria-current=page]");
    if (box && on) box.scrollLeft = on.offsetLeft - box.offsetLeft - (box.clientWidth - on.offsetWidth) / 2;
  }, [path]);
  return (
    <nav ref={nav} className="vs-nav" aria-label="Ví hoàn tiền">
      {[{ href: "/vi", label: "Ví của tôi", icon: House }, ...WALLET_PAGES].map((p) => (
        <Link key={p.href} href={p.href} prefetch={false} aria-current={path === p.href ? "page" : undefined}><p.icon size={18} aria-hidden="true" /><span>{p.label}</span></Link>
      ))}
    </nav>
  );
}

/** Hàng nút lớn cạnh thẻ số dư ở /vi. */
export function WalletLinks() {
  return (
    <nav className="wallet-acts" aria-label="Thao tác ví">
      {WALLET_PAGES.map((p) => (
        <Link key={p.href} href={p.href} prefetch={false}><span className="act-ic"><p.icon size={22} aria-hidden="true" /></span><span>{p.label}</span><span className="act-go" aria-hidden="true">›</span></Link>
      ))}
    </nav>
  );
}
