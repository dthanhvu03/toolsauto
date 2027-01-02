import type { Metadata } from "next";
import Link from "next/link";
import { LazyGrid } from "@/components/LazyGrid";
import { SearchBar } from "@/components/SearchBar";
import { CategoryChips } from "@/components/CategoryChips";
import { DealCard } from "@/components/DealCard";
import { DealStrip, deepest } from "@/components/DealStrip";
import { GuRow } from "@/components/GuRow";
import { Icon } from "@/components/Icon";
import { AiCard } from "@/components/AiCard";
import { Toasts } from "@/components/Toasts";
import { getAiStore, getHome, hotItems } from "@/lib/api";
import { FIRST, listUrl } from "@/lib/cards";
import { vnd } from "@/lib/format";
import { dealLd } from "@/lib/product-ld";
import { SITE_NAME, SITE_URL } from "@/lib/site";

// Canonical lives here, not in the layout, so 404 pages do not point Google at the home page.
export const metadata: Metadata = { alternates: { canonical: "/" } };

// Hàng lối tắt dưới băng đầu trang, chỉ hiện trên máy tính (điện thoại có menu «Thêm»).
const QUICK = [
  { href: "/ma-giam-gia", label: "Mã giảm giá", icon: "tag" },
  { href: "/flash-sale", label: "Flash Sale", icon: "flash" },
  { href: "/tiktok", label: "TikTok Shop", icon: "bag" },
  { href: "/tet", label: "Sắm Tết", icon: "star" },
  { href: "/kiem-tra", label: "Kiểm tra link", icon: "link" },
  { href: "/ai-store", label: "AI Store", icon: "spark" },
  { href: "/hoan-tien", label: "Hoàn tiền", icon: "wallet" },
  { href: "/tra-cuu", label: "Tra cứu đơn", icon: "receipt" },
] as const;

export const revalidate = 60;

export default async function Home() {
  const [home, store] = await Promise.all([getHome(), getAiStore()]);
  const deals = home?.deals ?? [];
  const first = deals.slice(0, FIRST); // phần còn lại tải khi kéo tới; trang ngành vẫn có đủ link cho Google
  const proof = home?.proof;
  const ai = [...hotItems(store), ...(store?.groups ?? []).flatMap((g) => g.items)].filter((i, at, all) => i.state !== "out" && all.findIndex((x) => x.id === i.id) === at).slice(0, 4);
  const topCats = (home?.categories ?? []).filter((c) => (c.top ?? 0) > 0);
  const jsonLd = {
    "@context": "https://schema.org", "@type": "ItemList", name: `Deal hôm nay · ${SITE_NAME}`, url: SITE_URL,
    itemListElement: deals.map((d) => dealLd(d)).filter((p) => p !== null).slice(0, 30).map((item, i) => ({ "@type": "ListItem", position: i + 1, item })),
  };

  return (
    <main>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section className="hero">
        <div className="wrap hero-row">
          <div className="hero-main">
            <span className="eyebrow">Shopee · TikTok Shop</span>
            <h1>Mua rẻ hơn.<br />Còn được <em>trả lại tiền.</em></h1>
            <p>Gõ tên món muốn mua, hoặc dán link để biết giá đã thấp chưa và được hoàn bao nhiêu.</p>
            <SearchBar />
            <ul className="proof">
              <li><Icon name="check" size={16} />Miễn phí</li>
              <li><Icon name="check" size={16} />Giá soát mỗi ngày</li>
              <li><Icon name="check" size={16} />Rút từ {vnd(proof?.min_withdraw ?? 10000)}</li>
            </ul>
          </div>
          <div className="hero-side">
            <Link href="/ma-giam-gia" className="hero-tile"><b>Mã giảm giá</b><span>Mã Shopee mới, cập nhật cả ngày</span><em>Lấy</em></Link>
            <Link href="/flash-sale" className="hero-tile water"><b>Flash Sale</b><span>Món đang giảm theo khung giờ</span><em>Xem</em></Link>
          </div>
        </div>
        <nav className="wrap quick" aria-label="Lối tắt">
          {QUICK.map((x) => <Link key={x.href} href={x.href}><span><Icon name={x.icon} size={24} /></span>{x.label}</Link>)}
        </nav>
      </section>

      <div className="wrap page">
        <DealStrip title="Giảm sâu hôm nay" note="So với giá thường ngày" deals={deepest(deals)} href="#deal" more="Xem hết" />

        {topCats.length ? (
          <section className="block box" aria-labelledby="top-h">
            <div className="block-head"><h2 id="top-h">Đánh giá cao theo ngành hàng</h2><span>Từ 4,8★, bán chạy 30 ngày qua trên Shopee</span></div>
            <div className="top-cats">
              {topCats.map((c) => (
                <Link key={c.key} href={`/danh-muc/${c.slug}#danh-gia-cao`} className="top-cat">
                  {c.top_thumb ? <img src={c.top_thumb} alt="" width={64} height={64} loading="lazy" decoding="async" /> : <span className="top-cat-ic"><Icon name="star" size={22} /></span>}
                  <span><b>{c.label}</b><small><Icon name="star" size={12} className="star" />{c.top} món</small></span>
                </Link>
              ))}
            </div>
          </section>
        ) : null}

        <GuRow />

        <section className="block" id="deal">
          <div className="block-head">
            <h2>Deal hôm nay</h2>
            <span>{deals.length ? `${deals.length} món giá thấp, soát với Shopee` : "Deal mới lên lúc 7:00 sáng"}</span>
          </div>
          {deals.length ? (
            <>
              <CategoryChips categories={home?.categories ?? []} total={deals.length} />
              <LazyGrid kind="deal" src={listUrl("deal")} total={deals.length} shown={first.map((d) => d.id)}>
                {first.map((d, i) => <DealCard key={d.id} deal={d} eager={i < 4} />)}</LazyGrid>
            </>
          ) : <p className="hint">Chưa có deal lúc này, bạn quay lại sau nhé.</p>}
        </section>

        <section className="how">
          <div><h2>Hoàn tiền: 3 bước</h2><p>Mua như bình thường, nhận lại tiền vào ví rồi rút về ngân hàng.</p></div>
          <ol>
            <li><b>1</b>Bấm «Mua có hoàn» hoặc dán link</li>
            <li><b>2</b>Mua như bình thường trên Shopee</li>
            <li><b>3</b>Nhận hàng xong, tiền vào ví{proof ? `, rút từ ${vnd(proof.min_withdraw)}` : ""}</li>
          </ol>
        </section>

        {ai.length ? (
          <section className="block">
            <div className="block-head"><h2>AI Store</h2><span>Tài khoản AI giá tốt, nhắn Zalo là mua</span>
              <Link href="/ai-store" className="more">Xem cả cửa hàng</Link></div>
            <div className="ai-grid">
              {ai.map((item) => <AiCard key={item.id} item={item} />)}
            </div>
          </section>
        ) : null}
      </div>
      <Toasts />
    </main>
  );
}
