"use client";
// Menu các trang ví. Máy tính: cột trái; điện thoại: hàng nút cuộn ngang ở đầu trang.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Icon } from "./Icon";

export const WALLET_PAGES = [
  { href: "/vi/rut-tien", label: "Rút tiền", icon: "wallet" },
  { href: "/vi/don-hang", label: "Đơn hàng", icon: "bag" },
  { href: "/vi/ho-tro", label: "Hỗ trợ", icon: "send" },
  { href: "/vi/dieu-khoan", label: "Điều khoản", icon: "shield" },
] as const;

export function WalletNav() {
  const path = usePathname();
  return (
    <nav className="vs-nav" aria-label="Ví hoàn tiền">
      {[{ href: "/vi", label: "Ví của tôi", icon: "home" }, ...WALLET_PAGES].map((p) => (
        <Link key={p.href} href={p.href} prefetch={false} aria-current={path === p.href ? "page" : undefined}><Icon name={p.icon} size={18} /><span>{p.label}</span></Link>
      ))}
    </nav>
  );
}

/** Hàng nút lớn cạnh thẻ số dư ở /vi. */
export function WalletLinks() {
  return (
    <nav className="wallet-acts" aria-label="Thao tác ví">
      {WALLET_PAGES.map((p) => (
        <Link key={p.href} href={p.href} prefetch={false}><span className="act-ic"><Icon name={p.icon} size={22} /></span><span>{p.label}</span><span className="act-go" aria-hidden="true">›</span></Link>
      ))}
    </nav>
  );
}
