import type { Metadata } from "next";
import NextForm from "next/form";
import Link from "next/link";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { Icon } from "@/components/Icon";
import { SubmitPending } from "@/components/SubmitPending";
import { channel } from "@/lib/account";
import { getHome, type Deal } from "@/lib/api";
import { compact, short, vnd } from "@/lib/format";
import { shopeeThumb } from "@/lib/img";

// PLAN-238: ô tìm kiếm. Gõ chữ → món deal web đang có + tìm trên Shopee (AddLiveTag Market Search, qua cashback-web
// /search, có giới hạn lượt) + TikTok Shop (AccessTrade). Dán link → /kiem-tra. Bấm món → /kiem-tra báo giá + hoàn.
export const dynamic = "force-dynamic";
type Props = { searchParams: Promise<{ q?: string }> };
type Item = { item_id: number; shop_id: number; name: string; price: number; usual: number; rating: number; sold_30d: number; image: string; shop: string };
type TikTokItem = { id: string; name: string; price: number; usual: number; sold: number; rating: number; shop: string; image: string; link: string };
type Found = { items: Item[]; tiktok: TikTokItem[]; error?: string };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { q = "" } = await searchParams;
  return { title: q ? `Tìm «${q.slice(0, 60)}»` : "Tìm món Shopee", alternates: { canonical: "/tim-kiem" }, robots: { index: false, follow: true } };
}

const words = (s: string) => s.toLowerCase().normalize("NFC").split(/\s+/).filter(Boolean);
const isLink = (s: string) => /(https?:\/\/|shopee\.vn|shp\.ee|tiktok\.com)/i.test(s);

async function search(q: string): Promise<Found> {
  const ip = (await headers()).get("cf-connecting-ip") ?? "";
  const res = await channel("POST", "/search", { q }, undefined, ip ? { "x-client-ip": ip } : {});
  if (res.status === 200 && Array.isArray(res.data?.items)) return { items: res.data.items, tiktok: Array.isArray(res.data.tiktok) ? res.data.tiktok : [] };
  return { items: [], tiktok: [], error: res.status === 429 ? "limit" : "source" };
}

export default async function SearchPage({ searchParams }: Props) {
  const q = ((await searchParams).q ?? "").trim().slice(0, 200);
  if (q && isLink(q)) redirect(`/kiem-tra?link=${encodeURIComponent(q)}`);
  const want = words(q);
  const [home, found] = q.length >= 2 ? await Promise.all([getHome(), search(q)]) : [null, null];
  const ours: Deal[] = (home?.deals ?? []).filter((d) => want.every((w) => d.name.toLowerCase().normalize("NFC").includes(w))).slice(0, 8);
  const seen = new Set(ours.map((d) => d.id));
  const items = (found?.items ?? []).filter((i) => !seen.has(i.item_id));

  return (
    <main className="wrap page search-page">
      <h1 className="sr">{q ? `Tìm «${q.slice(0, 60)}»` : "Tìm món Shopee, TikTok Shop"}</h1>
      <NextForm action="/tim-kiem" className="search-box" key={q}>
        <label><Icon name="search" size={20} /><span className="sr">Tìm món</span>
          <input name="q" type="search" defaultValue={q} placeholder="Tìm món, hoặc dán link Shopee / TikTok" autoComplete="off"
            enterKeyHint="search" maxLength={200} autoFocus={!q} required /></label>
        <SubmitPending label="Tìm" busy="Đang tìm…" note="Đang tìm trên Shopee, thường vài giây…" />
      </NextForm>

      {!q ? (
        <div className="search-hint">
          <p>Gõ tên món muốn mua, ví dụ <Link href="/tim-kiem?q=nồi chiên không dầu">nồi chiên không dầu</Link>,{" "}
            <Link href="/tim-kiem?q=máy hút bụi">máy hút bụi</Link>, <Link href="/tim-kiem?q=áo khoác nữ">áo khoác nữ</Link>.</p>
          <p className="fine">Có link món rồi? Dán vào ô trên, web đưa sang Kiểm tra hoàn tiền.</p>
        </div>
      ) : q.length < 2 ? <p className="hint">Gõ ít nhất 2 chữ nhé.</p> : (
        <>
          {ours.length ? (
            <section className="block">
              <div className="block-head"><h2>Đang giảm trên web</h2><span>có sẵn số hoàn</span></div>
              <ul className="found">{ours.map((d) => (
                <li key={d.id}><Link href={`/deal/${d.slug}`} className="found-item">
                  {d.thumb ? <img src={d.thumb} alt="" width={84} height={84} loading="lazy" /> : <span className="ph" />}
                  <span className="found-body"><b>{d.name}</b>
                    <span className="found-price"><strong>{vnd(d.price)}</strong>{d.usual > d.price ? <s>{vnd(d.usual)}</s> : null}</span>
                    {d.cashback > 0 ? <em>Hoàn ≈{short(d.cashback)}</em> : null}</span></Link></li>
              ))}</ul>
            </section>
          ) : null}
          <section className="block">
            <div className="block-head"><h2>Trên Shopee</h2><span>{items.length ? "bấm món để xem số hoàn" : ""}</span></div>
            {items.length ? (
              <ul className="found">{items.map((i) => (
                <li key={i.item_id}><Link href={`/kiem-tra?link=${encodeURIComponent(`https://shopee.vn/product/${i.shop_id}/${i.item_id}`)}`} className="found-item" prefetch={false}>
                  {i.image ? <img src={shopeeThumb(i.image)} alt="" width={84} height={84} loading="lazy" /> : <span className="ph" />}
                  <span className="found-body"><b>{i.name}</b>
                    <span className="found-price"><strong>{vnd(i.price)}</strong>{i.usual > i.price ? <s>{vnd(i.usual)}</s> : null}</span>
                    <small>{i.rating ? <><Icon name="star" size={12} className="star" />{i.rating.toFixed(1).replace(".", ",")} · </> : null}
                      Bán {compact(i.sold_30d)} / 30 ngày{i.shop ? ` · ${i.shop}` : ""}</small>
                    <em className="found-go">Xem số hoàn ›</em></span></Link></li>
              ))}</ul>
            ) : (
              <p className="hint">{found?.error === "limit" ? "Bạn tìm hơi nhanh, đợi vài phút rồi thử lại nhé."
                : found?.error ? "Chưa tìm được lúc này. Bạn mở món trên Shopee, chép link rồi dán vào ô trên nhé."
                : "Chưa thấy món bán chạy khớp. Thử từ khoá ngắn hơn, hoặc dán link món."}</p>
            )}
          </section>
          {found?.tiktok.length ? (
            <section className="block">
              <div className="block-head"><h2>Trên TikTok Shop</h2><span>bấm món để xem số hoàn</span></div>
              <ul className="found">{found.tiktok.map((i) => (
                <li key={i.id}><Link href={`/kiem-tra?link=${encodeURIComponent(i.link)}`} className="found-item" prefetch={false}>
                  {i.image ? <img src={i.image} alt="" width={84} height={84} loading="lazy" referrerPolicy="no-referrer" /> : <span className="ph" />}
                  <span className="found-body"><b>{i.name}</b>
                    <span className="found-price"><strong>{vnd(i.price)}</strong>{i.usual > i.price ? <s>{vnd(i.usual)}</s> : null}</span>
                    <small>{i.rating ? <><Icon name="star" size={12} className="star" />{i.rating.toFixed(1).replace(".", ",")} · </> : null}
                      Đã bán {compact(i.sold)}{i.shop ? ` · ${i.shop}` : ""}</small>
                    <em className="found-go">Xem số hoàn ›</em></span></Link></li>
              ))}</ul>
            </section>
          ) : null}
        </>
      )}
    </main>
  );
}
