import Link from "next/link";
import { Suspense } from "react";
import { BackButton, HeaderSearch, HeaderSearchBar, MoreMenu } from "./AppShell";
import { Icon } from "./Icon";
import { Nav, ShopTabs } from "./Nav";
import { SITE_NAME } from "@/lib/site";

export function Header() {
  return (
    <header className="head">
      <div className="wrap head-row">
        <BackButton />
        <Link href="/" className="brand"><span className="mark"><Icon name="bag" size={20} /></span>{SITE_NAME}</Link>
        <HeaderSearch />
        <Suspense><HeaderSearchBar /></Suspense>
        <Link href="/vi" className="wallet-btn" prefetch={false}><Icon name="wallet" />Ví hoàn tiền</Link>
        <MoreMenu />
        <Nav />
      </div>
    </header>
  );
}

export function SubTabs() {
  return <div className="subtabs"><ShopTabs /></div>;
}

export function Footer() {
  return (
    <footer className="foot">
      <div className="wrap foot-row">
        <div className="foot-brand"><b>{SITE_NAME}</b><p>Deal Shopee, TikTok Shop kèm hoàn tiền.</p></div>
        <div><b>Mua sắm</b><Link href="/">Deal hôm nay</Link><Link href="/flash-sale">Flash Sale</Link><Link href="/ai-store">AI Store</Link></div>
        <div><b>Tiền của bạn</b><Link href="/vi" prefetch={false}>Ví của tôi</Link><Link href="/hoan-tien">Hoàn tiền</Link><Link href="/tra-cuu">Tra cứu đơn</Link><Link href="/tin-cay">Vì sao tin được</Link><button type="button" data-settings>Cài đặt</button></div>
      </div>
    </footer>
  );
}
