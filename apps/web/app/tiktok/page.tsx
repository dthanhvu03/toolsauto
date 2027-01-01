import type { Metadata } from "next";
import Link from "next/link";
import { LazyGrid } from "@/components/LazyGrid";
import { TikTokCard } from "@/components/TikTokCard";
import { getInfo, getTikTok } from "@/lib/api";
import { FIRST, listUrl, tiktokItem } from "@/lib/cards";
import { vnd } from "@/lib/format";


export const revalidate = 60;
type Props = { searchParams: Promise<{ cat?: string }> };
const TITLE = "TikTok Shop bán chạy, mua có hoàn tiền";
const LEAD = "Món TikTok Shop bán chạy, đánh giá tốt. Bấm «Mua có hoàn» để được hoàn tiền.";
export const metadata: Metadata = { title: TITLE, description: LEAD, alternates: { canonical: "/tiktok" } };

export default async function TikTokPage({ searchParams }: Props) {
  const [{ cat = "" }, feed, info] = await Promise.all([searchParams, getTikTok(), getInfo()]);
  const all = feed?.items ?? [];
  const chosen = feed?.categories.some((c) => c.key === cat) ? cat : "";
  const items = chosen ? all.filter((i) => i.group === chosen) : all;
  const first = items.slice(0, FIRST).map(tiktokItem);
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
        <div className="listing-main">{items.length ? <LazyGrid key={chosen} kind="tiktok" src={listUrl("tiktok", { cat: chosen })} total={items.length} shown={first.map((i) => i.id)}>
          {first.map((it, i) => <TikTokCard key={it.id} item={it} eager={i < 4} />)}</LazyGrid>
          : <p className="hint">Đang cập nhật danh sách TikTok, bạn quay lại sau nhé.</p>}</div>
        </div>
      </div>
    </main>
  );
}
