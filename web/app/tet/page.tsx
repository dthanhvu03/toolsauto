import type { Metadata } from "next";
import Link from "next/link";
import { ShelfCard } from "@/components/ShelfCard";
import { getInfo, getTet } from "@/lib/api";
import { vnd } from "@/lib/format";

export const revalidate = 60;
type Props = { searchParams: Promise<{ cat?: string; trang?: string }> };
const PER_PAGE = 48;

export async function generateMetadata(): Promise<Metadata> {
  const tet = await getTet();
  const title = tet?.tet ? `Góc sắm Tết ${tet.tet.name}` : "Góc sắm Tết";
  return { title, description: "Đồ Tết bán chạy, đánh giá tốt trên Shopee: quà, bánh mứt, lì xì, quần áo Tết. Mua thẳng hoặc mua có hoàn tiền.",
    alternates: { canonical: "/tet" } };
}

const dm = (iso: string) => iso.slice(8, 10) + "/" + iso.slice(5, 7);

export default async function TetPage({ searchParams }: Props) {
  const [{ cat = "", trang = "1" }, data, info] = await Promise.all([searchParams, getTet(), getInfo()]);
  const t = data?.tet;
  const all = data?.items ?? [];
  const chosen = data?.categories.some((c) => c.key === cat) ? cat : "";
  const picked = chosen ? all.filter((i) => i.cat === chosen) : all;
  const pages = Math.max(1, Math.ceil(picked.length / PER_PAGE));
  const page = Math.max(1, Math.min(pages, Number(trang) || 1));
  const items = picked.slice((page - 1) * PER_PAGE, page * PER_PAGE);
  const q = (p: number) => `/tet?${chosen ? `cat=${chosen}&` : ""}trang=${p}`;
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
          <section className="block">
            <nav className="chips" aria-label="Nhóm đồ Tết">
              <Link href="/tet" aria-current={!chosen ? "page" : undefined}>Tất cả <small>{all.length}</small></Link>
              {(data?.categories ?? []).map((c) => (
                <Link key={c.key} href={`/tet?cat=${c.key}`} aria-current={chosen === c.key ? "page" : undefined}>{c.label} <small>{c.count}</small></Link>
              ))}
            </nav>
            {items.length ? <div className="grid">{items.map((it, i) => <ShelfCard key={it.id} item={it} eager={i < 4} />)}</div>
              : <p className="hint">Bot đang gom đồ Tết, món mới lên mỗi giờ từ 7:00 đến 21:00.</p>}
            {pages > 1 ? (
              <nav className="pager" aria-label="Trang">
                {page > 1 ? <Link href={q(page - 1)} className="btn ghost">Trang trước</Link> : <span />}
                <span>Trang {page} / {pages}</span>
                {page < pages ? <Link href={q(page + 1)} className="btn main">Xem thêm món</Link> : <span />}
              </nav>
            ) : null}
          </section>
        ) : <p className="hint">Trong lúc chờ, xem <Link href="/">deal rẻ thật ở trang chủ</Link>.</p>}
      </div>
    </main>
  );
}
