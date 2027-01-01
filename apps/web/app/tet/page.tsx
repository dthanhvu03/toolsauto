import type { Metadata } from "next";
import Link from "next/link";
import { LazyGrid } from "@/components/LazyGrid";
import { ShelfCard } from "@/components/ShelfCard";
import { Pager } from "@/components/Pager";
import { getInfo, getTet } from "@/lib/api";
import { FIRST, PER_PAGE, listUrl, pageOf, shelfItem } from "@/lib/cards";
import { vnd } from "@/lib/format";

export const revalidate = 60;
type Props = { searchParams: Promise<{ cat?: string; trang?: string }> };

export async function generateMetadata(): Promise<Metadata> {
  const tet = await getTet();
  const title = tet?.tet ? `Góc sắm Tết ${tet.tet.name}` : "Góc sắm Tết";
  return { title, description: "Đồ Tết bán chạy, đánh giá tốt trên Shopee: quà, bánh mứt, lì xì, quần áo Tết. Mua có hoàn tiền.",
    alternates: { canonical: "/tet" } };
}

const dm = (iso: string) => iso.slice(8, 10) + "/" + iso.slice(5, 7);

export default async function TetPage({ searchParams }: Props) {
  const [{ cat = "", trang = "1" }, data, info] = await Promise.all([searchParams, getTet(), getInfo()]);
  const t = data?.tet;
  const all = data?.items ?? [];
  const chosen = data?.categories.some((c) => c.key === cat) ? cat : "";
  const picked = chosen ? all.filter((i) => i.cat === chosen) : all;
  const { page, items } = pageOf(picked, trang);
  const first = items.slice(0, FIRST).map(shelfItem);
  return (
    <main>
      <section className="band tet"><div className="wrap band-row">
        <span className="eyebrow">Sắm Tết có hoàn tiền</span>
        <h1>{t ? <>Góc sắm Tết <em>{t.name}</em></> : "Góc sắm Tết"}</h1>
        {t ? <p>Còn <b>{t.days_left}</b> ngày tới Tết · {t.ship_late ? "hàng có thể về sau Tết" : `đặt trước ${dm(t.order_by)} để kịp nhận hàng`}.
          Rút tiền hoàn từ {vnd(info?.min_withdraw ?? 10000)}.</p> : <p>Góc sắm Tết mở lại khoảng 75 ngày trước Tết.</p>}
        {t ? <Link className="btn mint inline" href="/tet/mac-gi">Tết này mặc gì? Gợi ý theo dáng người</Link> : null}
      </div></section>
      <div className="wrap page">
        {t && t.sales.length ? (
          <section className="block"><div className="block-head"><h2>Lịch săn sale tới Tết</h2></div>
            <ul className="sales">{t.sales.map((s) => (
              <li key={s.day} className={`${s.tier}${s.late ? " late" : ""}`}><b>{s.label}</b><span>{s.note}{s.late ? " · có thể về sau Tết" : ""}</span></li>
            ))}</ul></section>
        ) : null}
        {t ? (
          <section className="block listing">
            <nav className="chips" aria-label="Nhóm đồ Tết">
              <Link href="/tet" aria-current={!chosen ? "page" : undefined}>Tất cả <small>{all.length}</small></Link>
              {(data?.categories ?? []).map((c) => (
                <Link key={c.key} href={`/tet?cat=${c.key}`} aria-current={chosen === c.key ? "page" : undefined}>{c.label} <small>{c.count}</small></Link>
              ))}
            </nav>
            <div className="listing-main">{items.length ? <LazyGrid key={`${chosen}.${page}`} kind="tet" src={listUrl("tet", { cat: chosen, trang: page })} total={items.length} shown={first.map((i) => i.id)}>
              {first.map((it, i) => <ShelfCard key={it.id} item={it} eager={i < 4} />)}</LazyGrid>
              : <p className="hint">Bot đang gom đồ Tết, món mới lên mỗi giờ từ 7:00 đến 21:00.</p>}
            <Pager page={page} total={picked.length} per={PER_PAGE} path="/tet" query={chosen ? { cat: chosen } : {}} /></div>
          </section>
        ) : <p className="hint">Trong lúc chờ, xem <Link href="/">deal rẻ thật ở trang chủ</Link>.</p>}
      </div>
    </main>
  );
}
