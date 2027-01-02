import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { AI_STATE, AiCard, aiClick, aiTag } from "@/components/AiCard";
import { AiView } from "@/components/AiView";
import { Icon } from "@/components/Icon";
import { ZaloBuy } from "@/components/ZaloBuy";
import { findAiItem, getAiStore, warrantyLine } from "@/lib/api";
import { vnd } from "@/lib/format";
import { aiImage, aiLd, aiSummary } from "@/lib/product-ld";
import { SITE_URL } from "@/lib/site";

export const revalidate = 60; // như danh mục: giá / còn hàng đọc lại sau 60 giây

type Props = { params: Promise<{ slug: string }> };

export async function generateStaticParams() {
  const store = await getAiStore();
  return (store?.groups ?? []).flatMap((g) => g.items.map((i) => ({ slug: i.slug })));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const found = await findAiItem((await params).slug);
  if (!found) return { title: "Không có món này", robots: { index: false } };
  const { item } = found, image = aiImage(item);
  return {
    title: `${item.name} giá ${vnd(item.price)}`, description: aiSummary(item),
    alternates: { canonical: `/ai-store/${item.slug}` },
    openGraph: { title: item.name, description: aiSummary(item), url: `/ai-store/${item.slug}`, images: image ? [{ url: image, width: 1200, height: 1200, alt: item.name }] : undefined },
  };
}

export default async function AiItemPage({ params }: Props) {
  const { slug } = await params;
  const found = await findAiItem(slug);
  if (!found) notFound();
  const { item, group } = found;
  if (slug !== item.slug) permanentRedirect(`/ai-store/${item.slug}`); // tên món đổi → về địa chỉ mới, giữ thứ hạng

  const others = group.items.filter((i) => i.id !== item.id).slice(0, 6);
  const zalo = { name: item.name, out: item.state === "out", click: aiClick(item) };
  const url = `${SITE_URL}/ai-store/${item.slug}`, image = aiImage(item), product = aiLd(item);
  const jsonLd = [
    ...(product ? [{ "@context": "https://schema.org", ...product }] : []),
    { "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: [
      { "@type": "ListItem", position: 1, name: "Trang chủ", item: SITE_URL },
      { "@type": "ListItem", position: 2, name: "AI Store", item: `${SITE_URL}/ai-store` },
      { "@type": "ListItem", position: 3, name: group.label, item: `${SITE_URL}/ai-store#nhom-${group.key}` },
      { "@type": "ListItem", position: 4, name: item.name, item: url },
    ] },
  ];

  return (
    <main className="wrap item-page">
      <AiView tag={aiTag(item)} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <nav aria-label="Đường dẫn" className="crumbs">
        <Link href="/">Trang chủ</Link> › <Link href="/ai-store">AI Store</Link> › <Link href={`/ai-store#nhom-${group.key}`}>{group.label}</Link>
      </nav>
      <div className="item-row">
        <section className="item-main">
          <div className="item-card">
            <span className="item-group">{group.label}</span>
            <div className="item-head">{image ? <img src={image} alt="" width={96} height={96} /> : null}<h1>{item.name}</h1></div>
            <div className="item-price"><b>{vnd(item.price)}</b><span className={`ai-st ${item.state}`}>{AI_STATE[item.state]}</span></div>
            <ul className="ticks">
              {item.warranty ? <li><Icon name="shield" size={17} />{warrantyLine(item.warranty)}</li> : null}
              <li><Icon name="check" size={17} />Shop xác nhận còn hàng trước, rồi bạn mới trả tiền</li>
              <li><Icon name="send" size={17} />Mua và nhận món qua Zalo của shop</li>
            </ul>
            {item.description && !zalo.out ? (
              <p className="read-first"><Icon name="alert" size={22} />
                <span><b>Đọc kỹ <a href="#mo-ta">mô tả</a> trước khi mua</b>Chỉ mua khi bạn thật sự hiểu cách cài (có thể nhờ AI hướng dẫn).</span></p>
            ) : null}
            <ZaloBuy {...zalo} className={`btn big ${zalo.out ? "ghost" : "main"}`} icon={18} />
          </div>
          {item.description ? (
            <div className="panel" id="mo-ta"><h2>Mô tả</h2><p className="desc">{item.description}</p></div>
          ) : null}
          <div className="panel">
            <h2>Mua thế nào?</h2>
            <ol className="steps">
              <li>Bấm nút Zalo: tên món được chép sẵn</li>
              <li>Dán vào khung chat Zalo rồi gửi cho shop</li>
              <li>Shop xác nhận còn hàng, bạn trả tiền rồi nhận món qua Zalo</li>
            </ol>
          </div>
        </section>
        {others.length ? (
          <aside className="item-side" aria-label={`Món khác trong nhóm ${group.label}`}>
            <h2>Món khác: {group.label}</h2>
            <div className="side-list">{others.map((o) => <AiCard key={o.id} item={o} light />)}</div>
          </aside>
        ) : null}
      </div>
      {item.state !== "out" ? (
        <div className="buy-bar"><span><b>{vnd(item.price)}</b>{item.name}</span>
          <ZaloBuy {...zalo} className="btn main" /></div>
      ) : null}
    </main>
  );
}
