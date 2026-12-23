import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { AI_ACTION, AI_STATE, AiCard, aiTag } from "@/components/AiCard";
import { AiView } from "@/components/AiView";
import { Icon } from "@/components/Icon";
import { findAiItem, getAiStore, type AiItem } from "@/lib/api";
import { vnd } from "@/lib/format";
import { SITE_NAME, SITE_URL } from "@/lib/site";

export const revalidate = 60; // như danh mục: giá / còn hàng đọc lại sau 60 giây

type Props = { params: Promise<{ slug: string }> };

const AVAILABILITY: Record<AiItem["state"], string> = {
  in: "https://schema.org/InStock", ask: "https://schema.org/LimitedAvailability", out: "https://schema.org/OutOfStock",
};

export async function generateStaticParams() {
  const store = await getAiStore();
  return (store?.groups ?? []).flatMap((g) => g.items.map((i) => ({ slug: i.slug })));
}

function summary(item: AiItem): string {
  const text = item.description.replace(/\s+/g, " ").trim();
  const base = `${item.name}: ${vnd(item.price)}${item.warranty ? `, bảo hành ${item.warranty}` : ""}. Mua và nhận ngay trong bot Telegram.`;
  return text ? `${base} ${text}`.slice(0, 160) : base;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const found = await findAiItem((await params).slug);
  if (!found) return { title: "Không có món này", robots: { index: false } };
  const { item } = found;
  return {
    title: `${item.name} giá ${vnd(item.price)}`, description: summary(item),
    alternates: { canonical: `/ai-store/${item.slug}` },
    openGraph: { title: item.name, description: summary(item), url: `/ai-store/${item.slug}` },
  };
}

export default async function AiItemPage({ params }: Props) {
  const { slug } = await params;
  const found = await findAiItem(slug);
  if (!found) notFound();
  const { item, group } = found;
  if (slug !== item.slug) permanentRedirect(`/ai-store/${item.slug}`); // tên món đổi → về địa chỉ mới, giữ thứ hạng

  const others = group.items.filter((i) => i.id !== item.id).slice(0, 6);
  const tag = JSON.stringify(aiTag(item));
  const url = `${SITE_URL}/ai-store/${item.slug}`;
  const jsonLd = [
    { "@context": "https://schema.org", "@type": "Product", name: item.name, description: summary(item), url,
      brand: { "@type": "Brand", name: SITE_NAME },
      offers: { "@type": "Offer", price: item.price, priceCurrency: "VND", availability: AVAILABILITY[item.state], url } },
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
            <h1>{item.name}</h1>
            <div className="item-price"><b>{vnd(item.price)}</b><span className={`ai-st ${item.state}`}>{AI_STATE[item.state]}</span></div>
            <ul className="ticks">
              {item.warranty ? <li><Icon name="shield" size={17} />Bảo hành {item.warranty}</li> : null}
              <li><Icon name="check" size={17} />{item.state === "ask" ? "Shop xác nhận còn hàng trước, rồi bạn mới trả tiền" : "Nhận ngay trong bot sau khi trả tiền"}</li>
              <li><Icon name="wallet" size={17} />Trả bằng QR ngân hàng hoặc số dư ví bot</li>
            </ul>
            {item.bot_url ? (
              <a className={`btn big ${item.state === "out" ? "ghost" : "main"}`} href={item.bot_url} target="_blank" rel="noopener"
                data-ai={tag}>
                <Icon name="send" size={18} />{item.state === "out" ? "Hết hàng: xem trong bot" : `${AI_ACTION[item.state]} trong bot Telegram`}</a>
            ) : null}
          </div>
          {item.description ? (
            <div className="panel"><h2>Mô tả</h2><p className="desc">{item.description}</p></div>
          ) : null}
          <div className="panel">
            <h2>Mua thế nào?</h2>
            <ol className="steps">
              <li>Bấm nút mua: bot Telegram mở đúng món này</li>
              <li>Trả tiền bằng mã QR ngân hàng hoặc số dư ví</li>
              <li>{item.state === "ask" ? "Shop xác nhận còn hàng, bạn trả tiền, shop làm và giao trong bot" : "Bot gửi tài khoản ngay trong khung chat"}</li>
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
      {item.bot_url && item.state !== "out" ? (
        <div className="buy-bar"><span><b>{vnd(item.price)}</b>{item.name}</span>
          <a className="btn main" href={item.bot_url} target="_blank" rel="noopener" data-ai={tag}>{AI_ACTION[item.state]}</a></div>
      ) : null}
    </main>
  );
}
