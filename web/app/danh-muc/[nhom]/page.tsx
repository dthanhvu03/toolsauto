import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { More } from "@/components/More";
import { CategoryChips } from "@/components/CategoryChips";
import { DealCard } from "@/components/DealCard";
import { getHome } from "@/lib/api";
import { SITE_URL } from "@/lib/site";

export const revalidate = 60;
type Props = { params: Promise<{ nhom: string }> };

export async function generateStaticParams() {
  return ((await getHome())?.categories ?? []).map((c) => ({ nhom: c.slug }));
}

async function load(nhom: string) {
  const home = await getHome();
  const category = home?.categories.find((c) => c.slug === nhom);
  return home && category ? { home, category, deals: home.deals.filter((d) => d.group === category.key) } : null;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const found = await load((await params).nhom);
  if (!found) return { title: "Không có nhóm này", robots: { index: false } };
  const { category, deals } = found;
  const title = `Deal ${category.label} giá thấp nhất 30 ngày`;
  const description = `${deals.length} món ${category.label.toLowerCase()} đang giảm trên Shopee, giá soát hằng ngày. Mua thẳng hoặc mua có hoàn tiền.`;
  return { title, description, alternates: { canonical: `/danh-muc/${category.slug}` }, openGraph: { title, description } };
}

export default async function CategoryPage({ params }: Props) {
  const nhom = (await params).nhom;
  const found = await load(nhom);
  if (!found) {
    // Link cũ của web Python «/?cat=<mã>» đi qua next.config.ts tới «/danh-muc/<mã>»; mã nhóm → địa chỉ chuẩn.
    const byKey = (await getHome())?.categories.find((c) => c.key === nhom);
    if (byKey) permanentRedirect(`/danh-muc/${byKey.slug}`);
    notFound();
  }
  const { home, category, deals } = found;
  const jsonLd = {
    "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: [
      { "@type": "ListItem", position: 1, name: "Trang chủ", item: SITE_URL },
      { "@type": "ListItem", position: 2, name: category.label, item: `${SITE_URL}/danh-muc/${category.slug}` },
    ],
  };
  return (
    <main className="wrap page">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section className="block">
        <nav aria-label="Đường dẫn" className="crumbs"><Link href="/">Trang chủ</Link> › {category.label}</nav>
        <div className="block-head"><h1 className="h1">Deal {category.label}</h1><span>{deals.length} món giá thấp, soát với Shopee</span></div>
        <CategoryChips categories={home.categories} total={home.deals.length} current={category.slug} />
        <More>{deals.map((d, i) => <DealCard key={d.id} deal={d} eager={i < 4} h2 />)}</More>
      </section>
    </main>
  );
}
