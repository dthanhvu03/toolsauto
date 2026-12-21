import type { Metadata } from "next";
import NextForm from "next/form";
import Link from "next/link";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { shopeeLink } from "@/components/CashbackLink";
import { FoundItem } from "@/components/FoundItem";
import { Icon } from "@/components/Icon";
import { NoResult } from "@/components/SearchNote";
import { VoucherTop } from "@/components/VoucherCard";
import { SubmitPending } from "@/components/SubmitPending";
import { channel } from "@/lib/account";
import { shopeeThumb } from "@/lib/img";
import { POPULAR } from "@/lib/needs";
import { popular, searchLocal } from "@/lib/search";
import { getVouchers, pickTop, toTickets } from "@/lib/vouchers";

// PLAN-238 / 244: ô tìm kiếm. Gõ chữ (không cần dấu) → món trong kho web (có ngay) + tìm thêm trên Shopee (AddLiveTag Market Search, qua cashback-web
// /search, có giới hạn lượt) + TikTok Shop (AccessTrade). Dán link → /kiem-tra. Bấm món → /kiem-tra báo giá + hoàn.
export const dynamic = "force-dynamic";
type Props = { searchParams: Promise<{ q?: string | string[] }> };
const one = (v?: string | string[]) => (Array.isArray(v) ? v[0] : v) ?? "";
type Item = { item_id: number; shop_id: number; name: string; price: number; usual: number; rating: number; sold_30d: number; image: string; shop: string };
type TikTokItem = { id: string; name: string; price: number; usual: number; sold: number; rating: number; shop: string; image: string; link: string };
type Found = { items: Item[]; tiktok: TikTokItem[]; error?: string };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const q = one((await searchParams).q);
  return { title: q ? `Tìm «${q.slice(0, 60)}»` : "Tìm món Shopee", alternates: { canonical: "/tim-kiem" }, robots: { index: false, follow: true } };
}

const isLink = (s: string) => /(https?:\/\/|shopee\.vn|shp\.ee|tiktok\.com)/i.test(s);

async function search(q: string): Promise<Found> {
  const ip = (await headers()).get("cf-connecting-ip") ?? "";
  const res = await channel("POST", "/search", { q }, undefined, ip ? { "x-client-ip": ip } : {});
  if (res.status === 200 && Array.isArray(res.data?.items)) return { items: res.data.items, tiktok: Array.isArray(res.data.tiktok) ? res.data.tiktok : [] };
  return { items: [], tiktok: [], error: res.status === 429 ? "limit" : "source" };
}

const chips = (label: string) => (
  <ul className="kw-chips" aria-label={label}>{POPULAR.map((k) => (
    <li key={k}><Link href={`/tim-kiem?q=${encodeURIComponent(k)}`} data-search={k} prefetch={false}>{k}</Link></li>))}</ul>
);

/** Món trên Shopee / TikTok Shop từ nguồn tìm ngoài: tải sau, không bắt khách chờ. Chữ không dấu được đổi sang chữ có dấu
 * trước khi gửi («chuot» → «chuột không dây»). `local`: số món kho web đã khớp. */
async function Outside({ q, ask, local, shown }: { q: string; ask: string; local: number; shown: string[] }) {
  const found = await search(ask);
  const seen = new Set(shown);
  const items = found.items.filter((i) => !seen.has(String(i.item_id)));
  const tiktok = found.tiktok.filter((i) => !seen.has(`t${i.id}`));
  if (!items.length && !tiktok.length) return local ? null : (
    <>
      <NoResult q={q} reason={found.error === "limit" ? "limit" : found.error ? "source" : "empty"} />
      <p className="hint">{found.error === "limit" ? "Bạn tìm hơi nhanh nên phần tìm trên Shopee tạm dừng vài phút."
        : `Chưa thấy món khớp «${q.slice(0, 60)}».`} Có link món thì dán vào ô trên, web xem giá và tiền hoàn giúp bạn.</p>
    </>
  );
  return (<>
    {items.length ? (
      <section className="block">
        <div className="block-head"><h2>Thêm trên Shopee</h2><span>bấm món để xem số hoàn</span></div>
        <ul className="found">{items.map((i) => <FoundItem key={i.item_id} hit={{ id: String(i.item_id), name: i.name, price: i.price, usual: i.usual, rating: i.rating,
          sold: i.sold_30d, thumb: shopeeThumb(i.image), cashback: 0, market: "shopee", deal: false,
          href: `/kiem-tra?link=${encodeURIComponent(shopeeLink(i.shop_id, i.item_id))}` }} />)}</ul>
      </section>) : null}
    {tiktok.length ? (
      <section className="block">
        <div className="block-head"><h2>Thêm trên TikTok Shop</h2><span>bấm món để xem số hoàn</span></div>
        <ul className="found">{tiktok.map((i) => <FoundItem key={i.id} hit={{ id: i.id, name: i.name, price: i.price, usual: i.usual, rating: i.rating,
          sold: i.sold, thumb: i.image, cashback: 0, market: "tiktok", deal: false, href: `/kiem-tra?link=${encodeURIComponent(i.link)}` }} />)}</ul>
      </section>) : null}
  </>);
}

async function Results({ q }: { q: string }) {
  const { hits, near, need } = await searchLocal(q);
  const ask = need ? need.market : q;
  const [rest, vouchers] = await Promise.all([hits.length || near.length ? [] : popular(), hits.length ? null : getVouchers()]);
  const top = vouchers ? pickTop(vouchers.items.flatMap(toTickets), need?.groups) : [];
  const more = hits.length ? [] : near.length ? near : rest;
  return (<>
    {hits.length ? (
      <section className="block">
        <div className="block-head"><h2>{need ? `Món ${need.label}` : "Món khớp"} đánh giá tốt</h2><span>{hits.length} món web đã soát</span></div>
        <ul className="found">{hits.map((h) => <FoundItem key={h.id} hit={h} />)}</ul>
      </section>) : null}
    {ask ? <Suspense fallback={<p className="hint" role="status">Đang tìm thêm trên Shopee, TikTok Shop…</p>}>
      <Outside q={q} ask={ask} local={hits.length} shown={hits.map((h) => h.id)} /></Suspense>
      : hits.length ? null : <NoResult q={q} reason="empty" />}
    {more.length ? (
      <section className="block">
        <div className="block-head"><h2>{near.length ? "Món gần đúng" : "Món bán chạy giá mềm"}</h2></div>
        <ul className="found">{more.map((h) => <FoundItem key={h.id} hit={h} />)}</ul>
      </section>) : hits.length && near.length ? (
      <section className="block">
        <div className="block-head"><h2>Món gần đúng</h2></div>
        <ul className="found">{near.slice(0, 6).map((h) => <FoundItem key={h.id} hit={h} />)}</ul>
      </section>) : null}
    {top.length ? (
      <section className="block">
        <div className="block-head"><h2>Mã giảm đang có</h2><Link className="more" href="/ma-giam-gia">Xem tất cả</Link></div>
        <VoucherTop tickets={top} now={Date.now()} />
      </section>) : null}
    <section className="block"><div className="block-head"><h2>Tìm nhiều</h2></div>{chips("Từ khoá phổ biến")}</section>
  </>);
}

export default async function SearchPage({ searchParams }: Props) {
  const q = one((await searchParams).q).trim().slice(0, 200);
  if (q && isLink(q)) redirect(`/kiem-tra?link=${encodeURIComponent(q)}`);
  return (
    <main className="wrap page search-page">
      <h1 className="sr">{q ? `Tìm «${q.slice(0, 60)}»` : "Tìm món Shopee, TikTok Shop"}</h1>
      <NextForm action="/tim-kiem" className="search-box" key={q}>
        <label><Icon name="search" size={20} /><span className="sr">Tìm món</span>
          <input name="q" type="search" defaultValue={q} placeholder="Tìm món, hoặc dán link Shopee / TikTok" autoComplete="off"
            enterKeyHint="search" maxLength={200} autoFocus={!q} required /></label>
        <SubmitPending label="Tìm" busy="Đang tìm…" note="Đang tìm món…" />
      </NextForm>
      {!q ? (
        <div className="search-hint"><p>Gõ tên món muốn mua, không cần dấu. Nhiều bạn đang tìm:</p>{chips("Từ khoá phổ biến")}
          <p className="fine">Có link món rồi? Dán vào ô trên, web đưa sang Kiểm tra hoàn tiền.</p></div>
      ) : q.length < 2 ? <p className="hint">Gõ ít nhất 2 chữ nhé.</p>
        : <Suspense key={q} fallback={<p className="hint" role="status">Đang tìm…</p>}><Results q={q} /></Suspense>}
    </main>
  );
}
