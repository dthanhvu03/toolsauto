// PLAN-245: giao diện chọn gu, dùng chung cho /danh-muc/gu và /danh-muc/gu/<gu>. Mọi lựa chọn là link nên chia sẻ được.
import Link from "next/link";
import { compact, vnd } from "@/lib/format";
import { GUS, MAX_GU, PRICES, guBySlug } from "@/lib/gu-list";
import { guItems, pickItems, type GuItem, type Sex } from "@/lib/gu";
import { BuyLink } from "./CashbackLink";
import { GuRemember } from "./GuRow";
import { Icon } from "./Icon";

const PER_PAGE = 24;
export type GuState = { gus: string[]; sex: Sex; max: number; page: number; all: boolean };
type Query = { chon?: string | string[]; phai?: string | string[]; gia?: string | string[]; trang?: string | string[] };
const one = (v?: string | string[]) => (Array.isArray(v) ? v[0] : v) ?? "";

export function guState(q: Query, fixed?: string): GuState {
  const raw = one(q.chon), picked = [...(fixed ? [fixed] : []), ...raw.split(",")].filter((s, i, a) => guBySlug(s) && a.indexOf(s) === i).slice(0, MAX_GU);
  const sex = one(q.phai), max = Number(one(q.gia));
  return { gus: picked, sex: sex === "nu" || sex === "nam" ? sex : "", max: (PRICES as readonly number[]).includes(max) ? max : 0,
    page: Math.max(1, Math.min(50, Math.floor(Number(one(q.trang))) || 1)), all: raw === "tat-ca" };
}

export function guHref(s: GuState): string {
  const q = new URLSearchParams();
  // Một gu thì dùng địa chỉ đẹp để đăng bài; nhiều gu thì ghép vào ?chon=.
  if (s.gus.length > 1) q.set("chon", s.gus.join(",")); else if (!s.gus.length && s.all) q.set("chon", "tat-ca");
  if (s.sex) q.set("phai", s.sex);
  if (s.max) q.set("gia", String(s.max));
  if (s.page > 1) q.set("trang", String(s.page));
  return `/danh-muc/gu${s.gus.length === 1 ? `/${s.gus[0]}` : ""}${q.size ? `?${q}` : ""}`;
}

function Card({ i, eager }: { i: GuItem; eager: boolean }) {
  const buy = { cash: !!i.cash, link: i.link ?? "", direct: i.direct ?? "" };
  return (
    <article className="card">
      <div className="pic"><BuyLink {...buy} hidden>
        {i.thumb ? <img src={i.thumb} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} referrerPolicy="no-referrer" /> : null}</BuyLink></div>
      <div className="body">
        <h3 title={i.name}>{i.name}</h3>
        <div className="prices"><strong>{vnd(i.price)}</strong>{i.usual > i.price ? <s>{vnd(i.usual)}</s> : null}</div>
        <p className="meta">{i.rating ? <><Icon name="star" size={13} className="star" />{i.rating.toFixed(1).replace(".", ",")} · </> : null}Bán {compact(i.sold)}</p>
        <BuyLink {...buy} className="btn main">{buy.cash ? "Mua có hoàn tiền" : "Mua trên sàn"}</BuyLink>
      </div>
    </article>
  );
}

export async function GuView({ s }: { s: GuState }) {
  const all = await guItems();
  const open = s.gus.length > 0 || s.all;
  const names = s.gus.map((g) => guBySlug(g)!.label);
  const list = open ? pickItems(all, s.gus, s.sex, s.max) : [];
  const pages = Math.max(1, Math.ceil(list.length / PER_PAGE)), page = Math.min(s.page, pages);
  const at = (patch: Partial<GuState>) => guHref({ ...s, page: 1, ...patch });
  const toggle = (g: string) => at({ all: false, gus: s.gus.includes(g) ? s.gus.filter((x) => x !== g) : [...s.gus, g].slice(-MAX_GU) });
  const used = new Set<string>();

  const zone = (z: "mac" | "song", title: string) => (
    <section aria-label={title}><h2 className="sub-h">{title}</h2>
      <ul className="gus">{GUS.filter((g) => g.zone === z).map((g) => {
        const mine = all.filter((i) => i.gus.includes(g.slug));
        if (mine.length < 6) return null; // quá ít món thì chưa mở gu này
        const face = mine.find((i) => i.thumb && !used.has(i.id)) ?? mine[0];
        used.add(face.id);
        const on = s.gus.includes(g.slug);
        return <li key={g.slug}><Link href={toggle(g.slug)} scroll={false} prefetch={false} data-gu={on ? undefined : g.slug} aria-pressed={on} role="button" className={on ? "gu on" : "gu"}>
          <img src={face.thumb} alt="" width={150} height={150} loading="lazy" referrerPolicy="no-referrer" />
          <span><b>{g.label}</b><small>{g.hint}</small><small>{mine.length} món</small></span>
          {on ? <i className="gu-tick"><Icon name="check" size={16} /></i> : null}</Link></li>;
      })}</ul></section>
  );

  const results = open ? (
    <section id="mon" className="block gu-out" aria-labelledby="mon-h">
      <div className="block-head"><h2 id="mon-h">{names.length ? `Món hợp gu ${names.join(" + ")}` : "Tất cả món"}</h2><span>{list.length} món</span></div>
      <div className="chips gu-filter" aria-label="Lọc">
        {([["", "Nam & nữ"], ["nu", "Nữ"], ["nam", "Nam"]] as [Sex, string][]).map(([v, t]) => <Link key={t} href={at({ sex: v })} scroll={false} prefetch={false} aria-current={s.sex === v ? "true" : undefined}>{t}</Link>)}
        {PRICES.map((p) => <Link key={p} href={at({ max: s.max === p ? 0 : p })} scroll={false} prefetch={false} aria-current={s.max === p ? "true" : undefined}>Dưới {p}K</Link>)}
      </div>
      {list.length ? <div className="grid">{list.slice((page - 1) * PER_PAGE, page * PER_PAGE).map((i, n) => <Card key={i.id} i={i} eager={n < 4} />)}</div>
        : <p className="hint">Chưa có món nào khớp. Bỏ bớt lọc giá hoặc chọn thêm một gu nữa nhé.</p>}
      {pages > 1 ? <nav className="gu-pages" aria-label="Trang">
        {page > 1 ? <Link className="btn ghost" href={`${at({ page: page - 1 })}#mon`} prefetch={false}>Trang trước</Link> : <span />}
        <span>{page} / {pages}</span>
        {page < pages ? <Link className="btn main" href={`${at({ page: page + 1 })}#mon`} prefetch={false}>Xem tiếp</Link> : <span />}</nav> : null}
    </section>
  ) : null;

  return (
    <main className="wrap page gu-page">
      <header className="vhead"><h1>{names.length === 1 ? `Gu ${names[0]}` : "Bạn thuộc gu nào?"}</h1>
        <p>{open ? "Bấm thêm để phối tối đa 3 gu, bấm lại để bỏ." : `Chọn 1–3 gu, web gom món hợp gu từ ${all.length.toLocaleString("vi-VN")} món đang có trên web.`}</p></header>
      {open ? <GuRemember gus={s.gus} /> : null}
      {open ? <><ul className="gu-mini">{GUS.filter((g) => s.gus.includes(g.slug) || all.filter((i) => i.gus.includes(g.slug)).length >= 6)
        .sort((a, b) => Number(s.gus.includes(b.slug)) - Number(s.gus.includes(a.slug)))
        .map((g) => { const on = s.gus.includes(g.slug); return <li key={g.slug}><Link href={toggle(g.slug)} scroll={false} prefetch={false} data-gu={on ? undefined : g.slug} className={on ? "on" : ""}>{on ? <Icon name="check" size={14} /> : null}{g.label}</Link></li>; })}</ul>
        {results}</>
        : <>{zone("mac", "Gu ăn mặc")}{zone("song", "Gu sống")}
          <Link className="btn ghost big" href="/danh-muc/gu?chon=tat-ca" prefetch={false}>Xem tất cả {all.length.toLocaleString("vi-VN")} món</Link></>}
    </main>
  );
}
