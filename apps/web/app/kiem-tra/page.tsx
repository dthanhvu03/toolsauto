import type { Metadata } from "next";
import NextForm from "next/form";
import { Suspense } from "react";
import Link from "next/link";
import { CashbackLink, shopeeLink, tiktokLink } from "@/components/CashbackLink";
import { CheckSkeleton } from "@/components/CheckSkeleton";
import { DealStrip, deepest } from "@/components/DealStrip";
import { Outfits } from "@/components/Outfits";
import { VoucherMatch } from "@/components/VoucherMatch";
import { Icon } from "@/components/Icon";
import { PasteButton } from "@/components/PasteButton";
import { SubmitPending } from "@/components/SubmitPending";
import { headers } from "next/headers";
import { channel } from "@/lib/account";
import { getFlash, getHome, getInfo, getTet, getTikTok, type FlashItem } from "@/lib/api";
import { parseLink, type Parsed } from "@/lib/check";
import { compact, short, vnd } from "@/lib/format";
import { shopeeThumb } from "@/lib/img";

export const revalidate = 60;
// `text` / `title`: khách chia sẻ từ app Shopee sang app web đã cài (share_target trong manifest, PLAN-236).
type Props = { searchParams: Promise<{ link?: string; text?: string; title?: string }> };
const pick = (q: { link?: string; text?: string; title?: string }) => (q.link || q.text || q.title || "").slice(0, 2000);
const TITLE = "Kiểm tra hoàn tiền Shopee, TikTok Shop";
const LEAD = "Dán link món để xem giá, giá đã tốt chưa và số tiền được hoàn khi mua có hoàn.";

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const link = pick(await searchParams);
  // Trang kết quả theo từng link không cho Google lập chỉ mục; chỉ trang ô dán link.
  return { title: TITLE, description: LEAD, alternates: { canonical: "/kiem-tra" }, robots: link ? { index: false, follow: true } : undefined };
}

/** Món đã có trong kho web theo dõi (deal hôm nay, góc Tết, TikTok): đọc từ dữ liệu đã quét, không gọi thêm nguồn ngoài. */
type Found = {
  name: string; thumb: string; shop: string; rating: number; sold: string;
  price: number; usual: number; from: boolean; cashback: number; cash_pct: number; verdict: string; good: boolean;
  buy_url: string; deal_href: string;
};

async function find(p: Parsed): Promise<Found | null> {
  if (p.kind === "shopee") {
    const [home, tet] = await Promise.all([getHome(), getTet()]);
    const d = home?.deals.find((x) => x.id === p.item && x.shop_id === p.shop);
    if (d) return {
      name: d.name, thumb: d.image || d.thumb, shop: d.shop, rating: d.rating, sold: d.sold_30d ? `Bán ${compact(d.sold_30d)} / 30 ngày` : "",
      price: d.price, usual: d.usual > d.price ? d.usual : 0, from: false, cashback: d.cashback, cash_pct: 0,
      verdict: d.lowest_30d ? "Thấp nhất 30 ngày · nên mua" : d.drop > 0 ? `Rẻ hơn giá thường ${d.drop}%` : "Giá như thường ngày",
      good: d.lowest_30d || d.drop >= 10,
      buy_url: d.buy_url, deal_href: `/deal/${d.slug}`,
    };
    const t = tet?.items.find((x) => x.id === p.item && x.shop_id === p.shop);
    if (t) return {
      name: t.name, thumb: t.thumb, shop: t.shop, rating: t.rating, sold: t.sold_30d ? `Bán ${compact(t.sold_30d)} / 30 ngày` : "",
      price: t.price, usual: t.change <= -5 ? t.usual : 0, from: false, cashback: 0, cash_pct: 0,
      verdict: t.lowest_30d ? "Thấp nhất 30 ngày · nên mua" : t.change <= -5 ? `Rẻ hơn giá thường ${-t.change}%`
        : t.change >= 10 ? `Đang cao hơn giá thường ${t.change}% · nên chờ` : "Giá như thường ngày",
      good: t.lowest_30d || t.change <= -10,
      buy_url: t.buy_url, deal_href: "",
    };
  }
  if (p.kind === "shopee") {
    const f = await findFlash(p.shop, p.item);
    if (f) {
      const q = f.quote;
      return {
        name: f.name, thumb: f.thumb, shop: "", rating: 0, sold: "Đang Flash Sale",
        price: q?.in_stock ? q.price : 0, usual: q?.in_stock && q.strike > q.price ? q.strike : 0, from: false,
        cashback: 0, cash_pct: f.cash_pct, verdict: q && !q.in_stock ? `Hết suất Flash lúc ${q.at}` : "Đang trong khung Flash Sale",
        good: !!q?.in_stock, buy_url: f.buy_url, deal_href: "",
      };
    }
  }
  if (p.kind === "tiktok") {
    const i = (await getTikTok())?.items.find((x) => x.id === p.id);
    if (i) return {
      name: i.name, thumb: i.image, shop: i.shop, rating: i.reviews ? i.score : 0, sold: `Đã bán ${compact(i.sold)}`,
      price: i.price, usual: 0, from: i.ceiling > i.price, cashback: i.cashback, cash_pct: 0, verdict: "", good: false,
      buy_url: i.buy_url, deal_href: "",
    };
  }
  return null;
}

/** Món đang trong khung Flash Sale hiện tại (dữ liệu đã quét, chia trang 96 món; tối đa ~1.000 món). */
async function findFlash(shop: number, item: number): Promise<FlashItem | null> {
  const first = await getFlash("", 0, 96);
  if (!first) return null;
  const hit = (list: FlashItem[]) => list.find((x) => x.id === item && x.shop_id === shop) ?? null;
  const found = hit(first.items);
  if (found) return found;
  // Các trang sau đọc cùng lúc (trước đây lần lượt từng trang, chậm thêm ~2 giây khi hết bộ nhớ đệm).
  const offsets: number[] = [];
  for (let offset = 96; offset < Math.min(first.total, 1056); offset += 96) offsets.push(offset);
  const pages = await Promise.all(offsets.map((o) => getFlash("", o, 96)));
  for (const page of pages) { const f = hit(page?.items ?? []); if (f) return f; }
  return null;
}

/** Món ngoài danh sách đã quét: báo giá trực tiếp qua kênh web của bot (cùng nguồn + chính sách bot; chủ bot duyệt
 * 18/12; mỗi IP 10 lượt / giờ, cả web 300 lượt / ngày, mỗi món nhớ 30 phút). Lỗi / hết lượt → vẫn có nút tạo link có hoàn. */
type Quoted = { found: Found; shop: number; item: number } | { error: "limit" | "not_found" | "source"; direct?: string };

async function quoteLive(url: string): Promise<Quoted | null> {
  const ip = (await headers()).get("cf-connecting-ip") ?? "";
  const res = await channel("POST", "/quote", { url }, undefined, ip ? { "x-client-ip": ip } : {});
  const direct = typeof res.data?.buy_url === "string" ? res.data.buy_url : undefined;
  if (res.status === 429) return { error: "limit", direct };
  if (res.status === 404) return { error: "not_found", direct };
  if (res.status !== 200 || !res.data?.item_id) return res.status === 503 ? null : { error: "source", direct };
  const q = res.data as { shop_id: number; item_id: number; name: string; price: number; cashback: number; shop: string; buy_url: string; image?: string; price_day?: string };
  return {
    shop: q.shop_id, item: q.item_id,
    found: {
      name: q.name, thumb: q.image ?? "", shop: q.shop, rating: 0, sold: q.price_day ? `Giá ngày ${q.price_day}` : "", price: q.price, usual: 0, from: false,
      cashback: q.cashback > 0 && q.cashback < q.price ? q.cashback : 0, cash_pct: 0, verdict: "", good: false,
      buy_url: q.buy_url, deal_href: "",
    },
  };
}

/** Món TikTok ngoài danh sách: báo giá qua bot (RioHub, cùng cách tính hoàn với bot), PLAN-238. */
async function quoteTikTok(id: string): Promise<Quoted | null> {
  const ip = (await headers()).get("cf-connecting-ip") ?? "";
  const res = await channel("POST", "/quote-tiktok", { id }, undefined, ip ? { "x-client-ip": ip } : {});
  if (res.status === 429) return { error: "limit" };
  if (res.status === 404) return { error: "not_found" };
  if (res.status !== 200 || !res.data?.id) return res.status === 503 ? null : { error: "source" };
  const q = res.data as { id: string; name: string; price: number; cashback: number; image: string };
  return {
    shop: 0, item: 0,
    found: {
      name: q.name, thumb: q.image, shop: "", rating: 0, sold: "", price: q.price, usual: 0, from: true,
      cashback: q.cashback > 0 && q.cashback < q.price ? q.cashback : 0, cash_pct: 0, verdict: "", good: false,
      buy_url: `/tiktok/mua/${q.id}`, // đổi sang link affiliate của chủ bot lúc khách bấm
      deal_href: "",
    },
  };
}

function Form({ value, error }: { value: string; error?: string }) {
  return (
    <NextForm key={value} className="paste light check-form" action="/kiem-tra">
      <label><Icon name="link" size={20} /><span className="sr">Link sản phẩm Shopee hoặc TikTok Shop</span>
        <input name="link" type="text" inputMode="url" autoComplete="off" defaultValue={value} placeholder="Dán link món Shopee hoặc TikTok Shop" required />
        <PasteButton submit /></label>
      <SubmitPending label="Kiểm tra" />
      {error ? <p className="hint bad" role="alert">{error}</p> : null}
    </NextForm>
  );
}

async function Result({ value }: { value: string }) {
  const p = parseLink(value);
  const info = await getInfo();
  let found = await find(p);
  let live: Quoted | null = null;
  const shopeeShort = p.kind === "short" && /(shopee\.vn|shp\.ee)/i.test(p.url);
  if (!found && (p.kind === "shopee" || shopeeShort)) {
    live = await quoteLive(value);
    if (live && "found" in live) found = live.found;
  } else if (!found && p.kind === "tiktok") {
    live = await quoteTikTok(p.id);
    if (live && "found" in live) found = live.found;
  } else if (found && p.kind === "shopee" && found.cashback <= 0 && found.cash_pct <= 0) {
    // Món trong góc Tết chưa tính sẵn số hoàn: báo giá trực tiếp như món ngoài danh sách, giữ ảnh / sao / nhận định giá.
    live = await quoteLive(value);
    if (live && "found" in live) {
      const q = live.found;
      found = { ...found, cashback: q.cashback, price: q.price || found.price, usual: q.price && found.usual > q.price ? found.usual : 0,
        thumb: found.thumb || q.thumb, sold: q.sold || found.sold,
        // Giá vừa lấy cao hơn giá đã quét: nhận định cũ («thấp nhất 30 ngày»…) không còn đúng, bỏ đi.
        verdict: q.price > found.price * 1.02 ? "" : found.verdict };
    }
  }
  const liveNote = live && "error" in live ? (live.error === "limit" ? "Web đang có nhiều lượt kiểm tra. Bấm nút dưới để tạo link, số tiền hoàn hiện cùng link."
    : live.error === "not_found" ? "Không tìm thấy món này trên Shopee, hoặc món chưa có hoa hồng. Bấm nút dưới để kiểm tra lại." : "") : "";
  // Link khách mang đi tạo link có hoàn (CashbackSheet): món đã rõ mã thì dùng link chuẩn, link rút gọn giữ nguyên.
  const cashLink = p.kind === "shopee" ? shopeeLink(p.shop, p.item) : p.kind === "tiktok" ? tiktokLink(p.id)
    : p.kind === "short" && p.host && p.code ? p.url : "";
  // «Mua luôn, không nhận hoàn tiền» khi không đọc được giá: link affiliate nếu biết mã món, không thì link khách dán.
  const plain = (live && "error" in live && live.direct) || (p.kind === "tiktok" ? `/tiktok/mua/${p.id}`
    : p.kind === "short" && !/^https?:\/\//i.test(cashLink) ? `https://${cashLink}` : cashLink);
  const tip = (
    <div className="check-warn" role="note"><Icon name="shield" size={20} />
      <p><b>Lưu ý để được hoàn tiền:</b> món đã có trong giỏ thì <b>xoá đi</b>, mở link vừa tạo rồi mới thêm lại vào giỏ. Đơn mới được ghi nhận.</p></div>
  );

  // PLAN-240: món Shopee → khu «Voucher dùng được cho món này» (mã shop đọc nền + mã sàn kênh ZT báo mã).
  const shopId = p.kind === "shopee" ? p.shop : live && "found" in live ? live.shop : 0;
  const itemId = p.kind === "shopee" ? p.item : live && "found" in live ? live.item : 0;
  const outfitKey = itemId ? `s${itemId}` : p.kind === "tiktok" ? `t${p.id}` : "";
  const isShopee = p.kind === "shopee" || shopeeShort;
  if (found) return (<>
    <section className="panel check-card" aria-label="Kết quả kiểm tra">
      <div className={found.thumb ? "check-top" : "check-top noimg"}>
        {found.thumb ? <img src={shopeeThumb(found.thumb)} alt="" width={96} height={96} referrerPolicy="no-referrer" /> : null}
        <div>
          <h2>{found.name}</h2>
          {found.price ? <div className="prices"><strong>{found.from ? <small>từ </small> : null}{vnd(found.price)}</strong>{found.usual ? <s>{vnd(found.usual)}</s> : null}</div>
            : <p className="meta">Giá Flash xem trên Shopee</p>}
          <p className="meta">{[found.rating ? `★ ${found.rating.toFixed(1).replace(".", ",")}` : "", found.sold, found.shop].filter(Boolean).join(" · ")}</p>
        </div>
      </div>
      {found.cashback > 0 || found.cash_pct > 0 ? (
        <div className="check-hoan"><span>Mua có hoàn, bạn nhận</span>
          <b>{found.cashback > 0 ? `≈${vnd(found.cashback)}` : `≈${found.cash_pct}% giá trị đơn`}</b></div>
      ) : null}
      {found.verdict ? <p className={`verdict${found.good ? " good" : ""}`}><Icon name="check" size={15} />{found.verdict}</p> : null}
      {cashLink ? <CashbackLink className="btn main big" link={cashLink} direct={found.buy_url}
        item={live && "found" in live ? undefined : found /* món khách tự dán, ngoài kho web: không gửi */}
        amount={found.cashback > 0 ? `≈${short(found.cashback)}` : ""}>
        Mua có hoàn{found.cashback > 0 ? ` ≈${short(found.cashback)}` : ""}</CashbackLink> : null}
      {tip}
      {found.deal_href ? <Link className="more" href={found.deal_href}>Đánh giá và mã giảm của món →</Link> : null}
      <details className="check-notes"><summary>Lưu ý về tiền hoàn</summary>
        <p>Tiền vào ví sau khi bạn nhận hàng, không trả hàng. {info?.wait}</p>
        <p>{live && "found" in live ? "Giá và hoa hồng lấy lúc bạn kiểm tra, có thể đổi khi shop đổi giá. " : ""}{info?.not_promise}</p>
      </details>
    </section>
    {isShopee ? (
      <Suspense fallback={<section className="panel vm"><p className="hint">Đang tìm voucher cho món…</p></section>}>
        <VoucherMatch shop={shopId} price={found.price} link={value} name={found.name} image={found.thumb} />
      </Suspense>
    ) : null}
    {outfitKey ? (
      <Suspense fallback={null}>
        <Outfits item={{ key: outfitKey, name: found.name, price: found.price, image: found.thumb }} />
      </Suspense>
    ) : null}
  </>);
  if (cashLink) return (
    <section className="panel check-card" aria-label="Kết quả kiểm tra">
      <h2>{p.kind === "short" ? "Đã nhận link" : "Tạo link mua có hoàn"}</h2>
      <p className="meta">{liveNote || "Web đọc món, báo số tiền được hoàn và tạo link mua riêng cho bạn."}</p>
      <CashbackLink className="btn main big" link={cashLink} direct={plain}>Xem tiền hoàn và lấy link</CashbackLink>
      {tip}
    </section>
  );
  return null;
}

export default async function CheckPage({ searchParams }: Props) {
  const value = pick(await searchParams).slice(0, 2000);
  const p = parseLink(value);
  const bad = p.kind === "bad" || p.kind === "empty" || (p.kind === "short" && !(p.host && p.code));
  const error = !value ? undefined : p.kind === "bad" || p.kind === "empty" ? "Link chưa đúng: cần link món trên Shopee hoặc TikTok Shop."
    : bad ? "Link rút gọn này web chưa đọc được. Mở bot rồi dán link vào khung chat nhé." : undefined;
  if (!value) {
    const [info, home] = await Promise.all([getInfo(), getHome()]);
    return (
      <main>
        <section className="band check-band"><div className="wrap band-row">
          <span className="eyebrow">Kiểm tra hoàn tiền</span>
          <h1>Dán link, xem <em>được hoàn bao nhiêu</em></h1>
        </div></section>
        <div className="wrap page narrow info">
          <Form value="" />
          <ol className="check-steps">
            <li>Mở món trên Shopee / TikTok → <b>Chia sẻ → Sao chép liên kết</b></li>
            <li>Dán vào ô trên → biết giá và số tiền được hoàn</li>
            <li>Mua bằng nút <b>Mua có hoàn</b>, nhận hàng xong tiền vào ví (rút từ {vnd(info?.min_withdraw ?? 10000)})</li>
          </ol>
        </div>
        <div className="wrap page"><DealStrip title="Món đang giảm sâu" deals={deepest(home?.deals ?? [], 6)} href="/" more="Xem hết" /></div>
      </main>
    );
  }
  return (
    <main className="wrap page narrow check-page">
      <h1 className="check-title">Kiểm tra hoàn tiền</h1>
      <Form value={value} error={error} />
      {bad ? null : <Suspense key={value} fallback={<CheckSkeleton />}><Result value={value} /></Suspense>}
    </main>
  );
}
