import type { Metadata } from "next";
import Link from "next/link";
import { More } from "@/components/More";
import { BuyLink, tiktokLink } from "@/components/CashbackLink";
import { Icon } from "@/components/Icon";
import { getInfo, getTikTok, type TikTokItem } from "@/lib/api";
import { compact, short, vnd } from "@/lib/format";

export const revalidate = 60;
type Props = { searchParams: Promise<{ cat?: string }> };
const TITLE = "TikTok Shop bán chạy, mua có hoàn tiền";
const LEAD = "Món TikTok Shop bán chạy, đánh giá tốt. Bấm «Mua có hoàn» để được hoàn tiền.";
export const metadata: Metadata = { title: TITLE, description: LEAD, alternates: { canonical: "/tiktok" } };

function TikTokCard({ item, eager }: { item: TikTokItem; eager: boolean }) {
  const buy = { cash: !!item.cashback_url, link: tiktokLink(item.id), direct: item.buy_url, item,
    amount: item.cashback > 0 ? `≈${short(item.cashback)}` : "" };
  return (
    <article className="card">
      <div className="pic">
        <BuyLink {...buy} hidden>
          {item.image ? <img src={item.image} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} /> : null}</BuyLink>
        {item.cashback > 0 ? <span className="cash-tag">Hoàn ≈{short(item.cashback)}</span> : null}
      </div>
      <div className="body">
        <h3 title={item.name}>{item.name}</h3>
        <div className="prices"><strong>{item.ceiling > item.price ? <small>từ </small> : null}{vnd(item.price)}</strong></div>
        <p className="meta">
          {item.reviews ? <><Icon name="star" size={13} className="star" />{item.score.toFixed(1).replace(".", ",")}<span className="long"> ({compact(item.reviews)})</span> · </> : null}
          Đã bán {compact(item.sold)}{item.shop ? <span className="long"> · {item.shop}</span> : null}</p>
        <BuyLink {...buy} className="btn main">
          {buy.cash ? `Mua có hoàn${item.cashback > 0 ? ` ≈${short(item.cashback)}` : ""}` : "Mua trên TikTok"}</BuyLink>
      </div>
    </article>
  );
}

export default async function TikTokPage({ searchParams }: Props) {
  const [{ cat = "" }, feed, info] = await Promise.all([searchParams, getTikTok(), getInfo()]);
  const all = feed?.items ?? [];
  const chosen = feed?.categories.some((c) => c.key === cat) ? cat : "";
  const items = chosen ? all.filter((i) => i.group === chosen) : all;
  return (
    <main>
      <section className="band"><div className="wrap band-row">
        <span className="eyebrow">TikTok Shop</span>
        <h1>TikTok Shop bán chạy, <em>mua có hoàn tiền</em></h1>
        <p>{LEAD} Rút từ {vnd(info?.min_withdraw ?? 10000)}.</p>
      </div></section>
      <div className="wrap page">
        <div className="block listing">
        <nav className="chips" aria-label="Nhóm món">
          <Link href="/tiktok" aria-current={!chosen ? "page" : undefined}>Tất cả <small>{all.length}</small></Link>
          {(feed?.categories ?? []).map((c) => (
            <Link key={c.key} href={`/tiktok?cat=${c.key}`} aria-current={chosen === c.key ? "page" : undefined}>{c.label} <small>{c.count}</small></Link>
          ))}
        </nav>
        <div className="listing-main">{items.length ? <More>{items.map((it, i) => <TikTokCard key={it.id} item={it} eager={i < 4} />)}</More>
          : <p className="hint">Đang cập nhật danh sách TikTok, bạn quay lại sau nhé.</p>}</div>
        </div>
      </div>
    </main>
  );
}
