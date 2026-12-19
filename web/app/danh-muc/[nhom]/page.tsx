import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { BuyNotes } from "@/components/BuyNotes";
import { More } from "@/components/More";
import { CategoryChips } from "@/components/CategoryChips";
import { DealCard } from "@/components/DealCard";
import { ShelfCard } from "@/components/ShelfCard";
import { getHome, getTop } from "@/lib/api";
import { SITE_URL } from "@/lib/site";

export const revalidate = 60;
type Props = { params: Promise<{ nhom: string }>; searchParams: Promise<{ goc?: string; trang?: string }> };
const PER_PAGE = 48;

export async function generateStaticParams() {
  return ((await getHome())?.categories ?? []).map((c) => ({ nhom: c.slug }));
}

// PLAN-241: trang ngành = «Đang giảm giá» (deal soát giá, nếu có) + «Đánh giá cao» (≥4,8★, bán chạy, giá nào cũng được).
async function load(nhom: string) {
  const home = await getHome();
  const category = home?.categories.find((c) => c.slug === nhom);
  if (!home || !category) return null;
  const top = category.top ? await getTop(category.key) : null;
  return { home, category, deals: home.deals.filter((d) => d.group === category.key), top: top?.items ?? [], corners: top?.corners ?? [] };
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const found = await load((await params).nhom);
  if (!found) return { title: "Không có nhóm này", robots: { index: false } };
  const { category, deals, top } = found;
  const title = deals.length ? `Deal ${category.label} giá thấp nhất 30 ngày` : `${category.label} đánh giá cao trên Shopee`;
  const description = [deals.length ? `${deals.length} món ${category.label.toLowerCase()} đang giảm trên Shopee, giá soát hằng ngày.` : "",
    top.length ? `${top.length} món đánh giá từ 4,8 sao, bán chạy 30 ngày qua.` : "", "Mua thẳng hoặc mua có hoàn tiền."].filter(Boolean).join(" ");
  return { title, description, alternates: { canonical: `/danh-muc/${category.slug}` }, openGraph: { title, description } };
}

export default async function CategoryPage({ params, searchParams }: Props) {
  const [nhom, { goc = "", trang = "1" }] = await Promise.all([params.then((p) => p.nhom), searchParams]);
  const found = await load(nhom);
  if (!found) {
    // Link cũ của web Python «/?cat=<mã>» đi qua next.config.ts tới «/danh-muc/<mã>»; mã nhóm → địa chỉ chuẩn.
    const byKey = (await getHome())?.categories.find((c) => c.key === nhom);
    if (byKey) permanentRedirect(`/danh-muc/${byKey.slug}`);
    notFound();
  }
  const { home, category, deals, top, corners } = found;
  const corner = corners.some((c) => c.kw === goc) ? goc : "";
  const picked = corner ? top.filter((i) => i.kw === corner) : top;
  const pages = Math.max(1, Math.ceil(picked.length / PER_PAGE));
  const page = Math.max(1, Math.min(pages, Number(trang) || 1));
  const shown = picked.slice((page - 1) * PER_PAGE, page * PER_PAGE);
  const base = `/danh-muc/${category.slug}`;
  const href = (kw: string, p = 1) => {
    const q = new URLSearchParams();
    if (kw) q.set("goc", kw);
    if (p > 1) q.set("trang", String(p));
    return `${base}${q.size ? `?${q}` : ""}#danh-gia-cao`;
  };
  const cap = (kw: string) => kw[0].toUpperCase() + kw.slice(1);
  const jsonLd = {
    "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: [
      { "@type": "ListItem", position: 1, name: "Trang chủ", item: SITE_URL },
      { "@type": "ListItem", position: 2, name: category.label, item: `${SITE_URL}${base}` },
    ],
  };
  return (
    <main className="wrap page">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section className="block">
        <nav aria-label="Đường dẫn" className="crumbs"><Link href="/">Trang chủ</Link> › {category.label}</nav>
        <div className="block-head"><h1 className="h1">{category.label}</h1>
          <span>{[deals.length ? `${deals.length} món đang giảm` : "", top.length ? `${top.length} món đánh giá cao` : ""].filter(Boolean).join(" · ")}</span></div>
        <CategoryChips categories={home.categories} total={home.deals.length} current={category.slug} withTop />
        {deals.length ? (
          <>
            <h2 className="sub-h">Đang giảm giá <small>giá thấp, soát với Shopee</small></h2>
            <More>{deals.map((d, i) => <DealCard key={d.id} deal={d} eager={i < 4} h2 />)}</More>
          </>
        ) : null}
      </section>
      {top.length ? (
        <section className="block" id="danh-gia-cao">
          <h2 className="sub-h">Đánh giá cao <small>từ 4,8★ · bán chạy 30 ngày qua</small></h2>
          {corners.length > 1 ? (
            <nav className="chips" aria-label="Lọc theo loại">
              <Link href={href("")} aria-current={!corner ? "page" : undefined} scroll={false}>Tất cả <small>{top.length}</small></Link>
              {corners.map((c) => (
                <Link key={c.kw} href={href(c.kw)} aria-current={corner === c.kw ? "page" : undefined} scroll={false}>
                  {cap(c.kw)} <small>{c.count}</small></Link>
              ))}
            </nav>
          ) : null}
          <div className="grid">{shown.map((it, i) => <ShelfCard key={it.id} item={it} eager={!deals.length && i < 4} />)}</div>
          {pages > 1 ? (
            <nav className="pager" aria-label="Trang">
              {page > 1 ? <Link href={href(corner, page - 1)} className="btn ghost">Trang trước</Link> : <span />}
              <span>Trang {page} / {pages}</span>
              {page < pages ? <Link href={href(corner, page + 1)} className="btn main">Xem thêm món</Link> : <span />}
            </nav>
          ) : null}
          <BuyNotes />
        </section>
      ) : null}
    </main>
  );
}
