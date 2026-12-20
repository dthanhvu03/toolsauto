import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { CashbackLink, shopeeLink } from "@/components/CashbackLink";
import { CopyCode } from "@/components/CopyCode";
import { DealCard } from "@/components/DealCard";
import { VoucherBox } from "@/components/VoucherBox";
import { Icon } from "@/components/Icon";
import { getDeal, getInfo, idFromSlug, type DealPage } from "@/lib/api";
import { compact, short, vnd } from "@/lib/format";
import { isShopeeImage, shopeeSized } from "@/lib/img";
import { SITE_URL } from "@/lib/site";

export const revalidate = 60;
export const dynamicParams = true;
type Props = { params: Promise<{ slug: string }> };

// Dựng khi có người / Google ghé lần đầu rồi giữ 60 giây (deal đổi theo ngày, không dựng sẵn lúc build).
export async function generateStaticParams() { return []; }

async function load(slug: string): Promise<DealPage | null> {
  const id = idFromSlug(slug);
  return Number.isFinite(id) ? getDeal(id) : null;
}

function time(iso: string | null): string {
  if (!iso) return "";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit",
    day: "2-digit", month: "2-digit", hour12: false }).formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
  return `${parts.hour}:${parts.minute} ${parts.day}/${parts.month}`;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const data = await load((await params).slug);
  if (!data) return { title: "Deal đã hết", robots: { index: false } };
  const d = data.deal;
  const title = `${d.name} giá ${vnd(d.price)}${d.drop > 0 ? ` (−${d.drop}%)` : ""}`;
  const description = `Giá ${vnd(d.price)}${d.usual > d.price ? `, thường ${vnd(d.usual)}` : ""}${d.lowest_30d ? ", thấp nhất 30 ngày" : ""}.`
    + `${d.cashback > 0 ? ` Mua có hoàn tiền khoảng ${vnd(d.cashback)}.` : ""} Bán ${compact(d.sold_30d)} trong 30 ngày, ${d.rating ? `${d.rating.toFixed(1)}★` : ""}.`;
  return {
    title, description, alternates: { canonical: `/deal/${d.slug}` },
    openGraph: { title, description, url: `/deal/${d.slug}`, images: d.image ? [{ url: d.image }] : undefined },
  };
}

export default async function DealDetail({ params }: Props) {
  const { slug } = await params;
  const [data, info] = await Promise.all([load(slug), getInfo()]);
  if (!data) notFound();
  const { deal: d, review, voucher, alts, category, related } = data;
  if (slug !== d.slug) permanentRedirect(`/deal/${d.slug}`);
  const url = `${SITE_URL}/deal/${d.slug}`;
  const top = review ? Math.max(...review.stars, 1) : 1;
  const jsonLd = [
    { "@context": "https://schema.org", "@type": "Product", name: d.name, image: d.image || undefined, url,
      brand: d.shop ? { "@type": "Brand", name: d.shop } : undefined,
      aggregateRating: review && review.total >= 5 && d.rating ? { "@type": "AggregateRating", ratingValue: d.rating, reviewCount: review.total } : undefined,
      offers: { "@type": "Offer", price: d.price, priceCurrency: "VND", availability: "https://schema.org/InStock", url: d.buy_url } },
    { "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: [
      { "@type": "ListItem", position: 1, name: "Trang chủ", item: SITE_URL },
      { "@type": "ListItem", position: 2, name: category.label, item: `${SITE_URL}/danh-muc/${category.slug}` },
      { "@type": "ListItem", position: 3, name: d.name, item: url },
    ] },
  ];

  return (
    <main className="wrap item-page">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <nav aria-label="Đường dẫn" className="crumbs">
        <Link href="/">Trang chủ</Link> › <Link href={`/danh-muc/${category.slug}`}>{category.label}</Link>
      </nav>
      <div className="item-row">
        <section className="item-main">
          <div className="deal-top">
            <div className="deal-pic">
              {d.image ? <img src={shopeeSized(d.image, 640)} alt={d.name} width={600} height={600} fetchPriority="high"
                srcSet={isShopeeImage(d.image) ? `${shopeeSized(d.image, 450)} 450w, ${shopeeSized(d.image, 640)} 640w` : undefined}
                sizes="(max-width: 760px) 92vw, 460px" /> : null}
              {d.drop > 0 ? <span className="off">-{d.drop}%</span> : null}
              {d.lowest_30d ? <span className="low">Thấp nhất 30 ngày</span> : null}
            </div>
            <div className="item-card">
              {d.shop ? <span className="item-group">{d.shop}</span> : null}
              <h1>{d.name}</h1>
              <div className="item-price"><b>{vnd(d.price)}</b>{d.usual > d.price ? <s>{vnd(d.usual)}</s> : null}</div>
              <p className="meta">
                {d.rating ? <><Icon name="star" size={14} className="star" />{d.rating.toFixed(1).replace(".", ",")} · </> : null}
                Bán {compact(d.sold_30d)} / 30 ngày{d.checked ? ` · giá soát lúc ${time(d.checked)}` : ""}
              </p>
              {d.cashback > 0 ? (
                <div className="cash-box"><span>Mua có hoàn tiền: được khoảng</span><b>{vnd(d.cashback)}</b>
                  <small>Tiền vào ví sau khi bạn nhận hàng, không trả hàng. Số hoàn là dự kiến.</small></div>
              ) : null}
              {voucher && voucher.saving > 0 ? (
                <div className="voucher"><span><b>Mã shop giảm {short(voucher.saving)}</b>
                  {voucher.min_spend ? ` · đơn từ ${short(voucher.min_spend)}` : ""}</span><CopyCode code={voucher.code} /></div>
              ) : null}
              <a className="btn main big" href={d.buy_url} target="_blank" rel="nofollow sponsored noopener">Mua trên Shopee</a>
              {d.cashback > 0 && d.cashback_url ? (
                <CashbackLink className="btn soft big" link={shopeeLink(d.shop_id, d.id)}>Mua có hoàn ≈{short(d.cashback)}</CashbackLink>
              ) : null}
              <p className="tip">Mẹo khi mua có hoàn: món đã có trong giỏ thì xoá đi, mở link vừa tạo rồi mới thêm vào giỏ.</p>
            </div>
          </div>

          {info?.offers.fb || info?.offers.ig ? (
            <VoucherBox item={`https://shopee.vn/product/${d.shop_id}/${d.id}`} offers={{ fb: info.offers.fb, ig: info.offers.ig }} />
          ) : null}

          {review ? (
            <div className="panel">
              <h2>Đánh giá người mua</h2>
              <div className="rv">
                <div className="rv-big"><b>{review.total >= 5 ? `${review.happy}%` : review.total}</b>
                  <span>{review.total >= 5 ? `chấm 4–5 sao · ${review.total.toLocaleString("vi-VN")} đánh giá` : "đánh giá, còn ít để kết luận"}</span></div>
                <ul className="rv-bars">
                  {[...review.stars].reverse().map((n, i) => (
                    <li key={i}><span>{5 - i}★</span><i><b style={{ width: `${(n * 100) / top}%` }} /></i><small>{compact(n)}</small></li>
                  ))}
                </ul>
              </div>
              {review.tags.length ? <div className="tags">{review.tags.map((t) => <span key={t.name}>{t.name} · {compact(t.count)}</span>)}</div> : null}
              {review.quotes.length ? (
                <div className="quotes">{review.quotes.map((q, i) => <blockquote key={i}><span>{"★".repeat(q.star)}</span>{q.text}</blockquote>)}</div>
              ) : null}
            </div>
          ) : null}

          {alts && alts.length ? (
            <div className="panel">
              <h2>Mẫu giống ở shop khác từ ≈{short(alts[0].price)}</h2>
              <ul className="alts">
                {alts.map((a) => (
                  <li key={a.url}><a href={a.url} target="_blank" rel="nofollow sponsored noopener">
                    {a.thumb ? <img src={a.thumb} alt="" width={56} height={56} loading="lazy" /> : <span className="ph" />}
                    <span><b>{a.name}</b><small>≈{vnd(a.price)} · {a.star.toFixed(1).replace(".", ",")}★ · Bán {compact(a.sold)}</small></span></a></li>
                ))}
              </ul>
              <p className="hint">Shop khác, chất lượng có thể khác.</p>
            </div>
          ) : alts ? <p className="hint"><Icon name="check" size={15} /> Đã so: chưa thấy mẫu giống rẻ hơn.</p> : null}
        </section>
      </div>

      {related.length ? (
        <section className="block related">
          <div className="block-head"><h2>Món {category.label.toLowerCase()} khác đang giảm</h2>
            <Link href={`/danh-muc/${category.slug}`} className="more">Xem cả nhóm</Link></div>
          <div className="grid">{related.map((r) => <DealCard key={r.id} deal={r} />)}</div>
        </section>
      ) : null}

      <div className="buy-bar"><span><b>{vnd(d.price)}</b>{d.cashback > 0 ? `Hoàn ≈${short(d.cashback)} khi bấm «Mua có hoàn»` : d.name}</span>
        <a className="btn main" href={d.buy_url} target="_blank" rel="nofollow sponsored noopener">Mua trên Shopee</a></div>
    </main>
  );
}
