import type { Metadata } from "next";
import { CashbackLink, shopeeLink } from "@/components/CashbackLink";
import Link from "next/link";
import { More } from "@/components/More";
import { Countdown } from "@/components/Countdown";
import { Icon } from "@/components/Icon";
import { getFlash, type FlashItem } from "@/lib/api";
import { vnd } from "@/lib/format";

export const revalidate = 60;
const PER_PAGE = 48;
type Props = { searchParams: Promise<{ slot?: string; trang?: string }> };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { slot } = await searchParams;
  const flash = await getFlash(slot ?? "", 0, 1);
  const s = flash?.slot;
  const description = s ? `${flash.total} món Flash Sale Shopee khung ${s.label} ngày ${s.day}. Hẹn bot nhắc trước giờ mở bán, mua có hoàn tiền.`
    : "Món Flash Sale Shopee theo từng khung giờ. Hẹn bot nhắc trước giờ mở bán.";
  return { title: s ? `Flash Sale Shopee ${s.label} ${s.day}` : "Flash Sale Shopee", description, alternates: { canonical: "/flash-sale" } };
}

function FlashCard({ item, soon, eager }: { item: FlashItem; soon: boolean; eager: boolean }) {
  const q = item.quote;
  const off = q && q.in_stock && q.strike > q.price ? Math.round(((q.strike - q.price) * 100) / q.strike) : 0;
  return (
    <article className="card">
      <div className="pic">
        <a href={item.buy_url} target="_blank" rel="nofollow sponsored noopener" tabIndex={-1} aria-hidden="true">
          {item.thumb ? <img src={item.thumb} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} /> : null}</a>
        {off ? <span className="off">-{off}%</span> : null}
        {item.cash_pct > 0 && !soon ? <span className="cash-tag">Hoàn ≈{item.cash_pct}%</span> : null}
      </div>
      <div className="body">
        <h3 title={item.name}>{item.name}</h3>
        {q ? q.in_stock ? (
          <><div className="prices"><strong>{vnd(q.price)}</strong>{q.strike > q.price ? <s>{vnd(q.strike)}</s> : null}</div>
            <p className="meta">Giá lúc {q.at}</p></>
        ) : <p className="meta sold">Hết suất lúc {q.at}</p> : <p className="meta">Giá Flash xem trên Shopee</p>}
        {soon && item.remind_url ? (
          <><a className="btn main" href={item.remind_url} target="_blank" rel="noopener">Nhắc tôi trước giờ mở</a>
            <a className="btn soft" href={item.buy_url} target="_blank" rel="nofollow sponsored noopener">Xem trước trên Shopee</a></>
        ) : (
          <><a className="btn main" href={item.buy_url} target="_blank" rel="nofollow sponsored noopener">Mua trên Shopee</a>
            {item.cashback_url ? <CashbackLink className="btn soft" link={shopeeLink(item.shop_id, item.id)}>
              Mua có hoàn{item.cash_pct ? ` ≈${item.cash_pct}%` : ""}</CashbackLink> : null}</>
        )}
      </div>
    </article>
  );
}

export default async function FlashPage({ searchParams }: Props) {
  const { slot = "", trang = "1" } = await searchParams;
  const page = Math.max(1, Math.min(100, Number(trang) || 1));
  const flash = await getFlash(slot, (page - 1) * PER_PAGE, PER_PAGE);
  const s = flash?.slot;
  const nowSec = Math.floor(Date.now() / 1000);
  const soon = !!s && !s.live;
  const pages = flash ? Math.ceil(flash.total / PER_PAGE) : 0;
  const q = (p: number) => `/flash-sale?${s ? `slot=${s.start}&` : ""}trang=${p}`;
  return (
    <main>
      <section className="band flash">
        <div className="wrap band-row">
          <span className="eyebrow">Flash Sale Shopee</span>
          <h1>{s ? (s.live ? <>Flash Sale {s.label} <em>đang diễn ra</em></> : <>Flash Sale {s.label} ngày {s.day} <em>sắp mở</em></>) : "Flash Sale đang được cập nhật"}</h1>
          {s ? <p className="status">{s.live ? (s.end ? <>Còn <Countdown until={s.end} initial={nowSec} /></> : "Đang diễn ra")
            : <>Mở sau <Countdown until={s.start} initial={nowSec} /></>} · {flash?.total ?? 0} món</p> : <p>Dữ liệu cập nhật khoảng 10 phút một lần.</p>}
          <nav className="slots" aria-label="Khung giờ">
            {(flash?.slots ?? []).map((x) => (
              <Link key={x.start} href={`/flash-sale?slot=${x.start}`} className={x.live ? "live" : ""} aria-current={s?.start === x.start ? "page" : undefined}>
                <b>{x.label}</b><small>{x.live ? "Đang diễn ra" : `Sắp mở · ${x.day}`}</small></Link>
            ))}
          </nav>
        </div>
      </section>
      <div className="wrap page">
        {soon ? <p className="hint"><Icon name="check" size={15} /> Khung sắp mở: mua trước giờ là giá thường. Bấm «Nhắc tôi» để bot Telegram báo trước giờ mở.</p> : null}
        {flash?.items.length ? (
          <More>{flash.items.map((it, i) => <FlashCard key={it.id} item={it} soon={soon} eager={i < 4} />)}</More>
        ) : <p className="hint">{flash?.slots.length ? "Khung này chưa có món." : "Chưa có món Flash Sale."}</p>}
        {pages > 1 ? (
          <nav className="pager" aria-label="Trang">
            {page > 1 ? <Link href={q(page - 1)} className="btn ghost">Trang trước</Link> : <span />}
            <span>Trang {page} / {pages}</span>
            {page < pages ? <Link href={q(page + 1)} className="btn main">Xem thêm món</Link> : <span />}
          </nav>
        ) : null}
      </div>
    </main>
  );
}
