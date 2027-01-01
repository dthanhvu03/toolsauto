import type { Metadata } from "next";
import Link from "next/link";
import { FlashCard } from "@/components/FlashCard";
import { LazyGrid } from "@/components/LazyGrid";
import { Countdown } from "@/components/Countdown";
import { Icon } from "@/components/Icon";
import { Pager } from "@/components/Pager";
import { getFlash } from "@/lib/api";
import { FIRST, PER_PAGE, flashItem, flashPage, listUrl } from "@/lib/cards";

export const revalidate = 60;
type Props = { searchParams: Promise<{ slot?: string; trang?: string }> };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { slot } = await searchParams;
  const flash = await getFlash(slot ?? "", 0, 1);
  const s = flash?.slot;
  const description = s ? `${flash.total} món Flash Sale Shopee khung ${s.label} ngày ${s.day}. Hẹn bot nhắc trước giờ mở bán, mua có hoàn tiền.`
    : "Món Flash Sale Shopee theo từng khung giờ. Hẹn bot nhắc trước giờ mở bán.";
  return { title: s ? `Flash Sale Shopee ${s.label} ${s.day}` : "Flash Sale Shopee", description, alternates: { canonical: "/flash-sale" } };
}

export default async function FlashPage({ searchParams }: Props) {
  const { slot = "", trang = "1" } = await searchParams;
  const page = flashPage(trang);
  const flash = await getFlash(slot, (page - 1) * PER_PAGE, PER_PAGE);
  const s = flash?.slot;
  const nowSec = Math.floor(Date.now() / 1000);
  const soon = !!s && !s.live;
  const first = (flash?.items ?? []).slice(0, FIRST).map(flashItem(soon));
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
        {flash?.items.length && s ? (
          <LazyGrid key={`${s.start}.${page}`} kind="flash" src={listUrl("flash", { slot: s.start, trang: page })} total={flash.items.length} shown={first.map((i) => i.id)}>
            {first.map((it, i) => <FlashCard key={it.id} item={it} eager={i < 4} />)}</LazyGrid>
        ) : <p className="hint">{flash?.slots.length ? "Khung này chưa có món." : "Chưa có món Flash Sale."}</p>}
        <Pager page={page} total={flash?.total ?? 0} per={PER_PAGE} path="/flash-sale" query={s ? { slot: String(s.start) } : {}} />
      </div>
    </main>
  );
}
