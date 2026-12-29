// món trong video đã đăng trên Facebook / TikTok. Khách bấm link dưới video, hoặc gõ mã vào ô tìm.
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { BuyNotes } from "@/components/BuyNotes";
import { BuyLink, shopeeLink, tiktokLink } from "@/components/CashbackLink";
import { FoundItem } from "@/components/FoundItem";
import { VideoVisit } from "@/components/VideoVisit";
import { getVideo, type VideoOffer } from "@/lib/api";
import { short, vnd } from "@/lib/format";
import { isShopeeImage, shopeeSized } from "@/lib/img";
import { similar } from "@/lib/search";

export const revalidate = 60;
type Props = { params: Promise<{ so: string }> };
export async function generateStaticParams() { return []; }

const load = async (so: string) => (/^\d{1,7}$/.test(so) ? getVideo(Number(so)) : null);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { so } = await params, v = await load(so), main = v?.shopee ?? v?.tiktok;
  if (!v || !main) return { title: "Không có video này", robots: { index: false } };
  const title = main.name, description = `${main.price ? `Giá ${vnd(main.price)}. ` : ""}Món trong video số ${v.id}, mua có hoàn tiền.`;
  return { title, description, alternates: { canonical: `/danh-muc/video/${v.id}` }, robots: { index: false, follow: true },
    openGraph: { title, description, url: `/danh-muc/video/${v.id}`, images: main.image ? [{ url: main.image }] : undefined } };
}

/** Link sản phẩm để tạo link hoàn của khách; `direct` là link của shop cho khách không muốn đăng nhập. */
function linkOf(kind: "shopee" | "tiktok", o: VideoOffer): string {
  if (kind === "tiktok") return tiktokLink(o.product_id);
  const m = /\/product\/(\d+)\/(\d+)/.exec(o.page);
  return m ? shopeeLink(Number(m[1]), Number(m[2])) : o.page;
}

export default async function VideoPage({ params }: Props) {
  const v = await load((await params).so);
  const offers = v ? (["shopee", "tiktok"] as const).flatMap((kind) => (v[kind] ? [{ kind, label: kind === "shopee" ? "Shopee" : "TikTok Shop", ...v[kind]! }] : [])) : [];
  if (!v || !offers.length) notFound();
  const main = offers[0], more = await similar(main.name, 6);
  const day = v.checked ? new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit" }).format(new Date(v.checked)).replace("-", "/") : "";
  return (
    <main className="wrap item-page">
      <VideoVisit id={v.id} source={v.source} page={v.page} way={v.way} />
      <nav aria-label="Đường dẫn" className="crumbs"><Link href="/">Trang chủ</Link> › <span>Món trong video</span></nav>
      <div className="deal-top">
        <div className="deal-pic">
          {main.image ? <img src={shopeeSized(main.image, 640)} alt={main.name} width={600} height={600} fetchPriority="high" referrerPolicy="no-referrer"
            srcSet={isShopeeImage(main.image) ? `${shopeeSized(main.image, 450)} 450w, ${shopeeSized(main.image, 640)} 640w` : undefined}
            sizes="(max-width: 760px) 92vw, 460px" /> : null}
        </div>
        <div className="item-card">
          <span className="item-group">Món trong video · Mã {v.id}</span>
          <h1>{main.name}</h1>
          <ul className="vid-offers" data-video-buy>
            {offers.map((o, i) => (
              <li key={o.kind}>
                <span className="vid-shop"><b>{o.label}</b>{o.shop ? <small>{o.shop}</small> : null}</span>
                <span className="vid-price">{o.price ? <b>{vnd(o.price)}</b> : <small>Xem giá trên sàn</small>}
                  {o.cashback > 0 ? <em>Hoàn ≈{short(o.cashback)}</em> : null}</span>
                <BuyLink className={i ? "btn ghost big" : "btn main big"} cash link={linkOf(o.kind, o)} direct={o.link} item={o} amount={o.cashback > 0 ? `≈${short(o.cashback)}` : undefined}>
                  Mua có hoàn</BuyLink>
              </li>
            ))}
          </ul>
          <p className="hint">{day ? `Giá xem ngày ${day}, có thể đã đổi. ` : ""}Số hoàn là dự kiến.</p>
        </div>
      </div>
      <BuyNotes />
      {more.length ? (
        <section className="block related">
          <div className="block-head"><h2>Mẫu tương tự</h2></div>
          <ul className="found">{more.map((h) => <FoundItem key={h.id} hit={h} />)}</ul>
        </section>
      ) : null}
    </main>
  );
}
