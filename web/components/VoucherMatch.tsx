// PLAN-240: «Voucher dùng được cho món này» trên /kiem-tra: mã shop (bộ đọc nền qua cầu nối, không gọi Shopee ngay)
// + mã toàn sàn / ngành hàng từ kênh ZT báo mã. Xếp theo số tiền giảm ước tính cho đúng giá món.
import { getShopVouchers } from "@/lib/api";
import { vnd } from "@/lib/format";
import { BY_CATEGORY, SITEWIDE, getVouchers, savingOf, tagOf, toTickets, type ShopCode, type Ticket } from "@/lib/vouchers";
import { CopyCode } from "./CopyCode";
import { Icon } from "./Icon";
import { RememberSearch } from "./RememberSearch";

const LINK = { target: "_blank", rel: "nofollow sponsored noopener" } as const;
const k = (n: number) => (n >= 1_000_000 ? `${(n / 1_000_000).toString().replace(".", ",")}TR` : `${Math.round(n / 1000)}K`);

function shopTerms(v: ShopCode): string {
  const off = v.percent ? `Giảm ${v.percent}%` : `Giảm ${k(v.value)}`;
  return [off, v.percent && v.cap ? `tối đa ${k(v.cap)}` : "", v.min_spend ? `đơn từ ${k(v.min_spend)}` : "đơn từ 0đ"].filter(Boolean).join(" · ");
}

function Row({ name, terms, saving, short = 0, children }: { name: string; terms: string; saving: number; short?: number; children: React.ReactNode }) {
  return (
    <li className="vm-row">
      <div><strong>{name}</strong><span>{terms}</span>{short > 0 ? <em>Mua thêm {k(short)} để dùng mã</em> : null}</div>
      <div className="vm-act">{saving ? <b>−{k(saving)}</b> : null}{children}</div>
    </li>
  );
}

export async function VoucherMatch({ shop, price, link, name, image }: { shop: number; price: number; link: string; name: string; image: string }) {
  const [shopCodes, feed] = await Promise.all([shop ? getShopVouchers(shop, price) : null, getVouchers()]);
  const now = Date.now() / 1000;
  const shopList = (shopCodes?.vouchers ?? []).filter((v) => v.end > now);
  const tickets = (feed?.items ?? []).flatMap(toTickets).filter((t) => t.cta && t.value && (SITEWIDE.has(t.group) || BY_CATEGORY.has(t.group)))
    .filter((t) => !t.min || !price || price >= t.min);
  const seen = new Set<string>();
  const platform = tickets.map((t) => ({ t, s: savingOf(t, price) })).sort((a, b) => b.s - a.s || b.t.pct - a.t.pct)
    .filter(({ t }) => { const key = `${t.group}|${t.value}|${t.cond}`; if (seen.has(key)) return false; seen.add(key); return true; });
  const sitewide = platform.filter(({ t }) => SITEWIDE.has(t.group));
  const category = platform.filter(({ t }) => BY_CATEGORY.has(t.group));
  const bestShop = shopList[0]?.saving ?? 0;
  const bestSite = sitewide[0]?.s ?? 0;
  const after = price && (bestShop || bestSite) ? Math.max(0, price - bestShop - bestSite) : 0;
  const pending = shopCodes?.status === "pending" && !shopList.length;

  return (
    <section className="panel vm" id="voucher" aria-labelledby="vm-h">
      <RememberSearch link={link} name={name} image={image} />
      <h2 id="vm-h"><Icon name="tag" size={20} />Voucher dùng được cho món này</h2>
      {after ? <p className="vm-after">Giá sau mã ≈ <b>{vnd(after)}</b> <span>ước tính, dùng mã shop + mã sàn tốt nhất</span></p> : null}

      <h3>Mã của shop</h3>
      {shopList.length ? (
        <ul className="vm-list">{shopList.slice(0, 6).map((v) => (
          <Row key={v.code} name={v.code} terms={shopTerms(v)} saving={v.saving} short={price && v.min_spend > price ? v.min_spend - price : 0}>
            <CopyCode code={v.code} /></Row>
        ))}</ul>
      ) : <p className="hint">{!shop ? "Mã shop chỉ có với món Shopee."
        : pending ? "Đang tìm mã của shop này, khoảng 2–5 phút nữa bấm Tìm lại."
        : shopCodes?.status === "rest" ? "Tạm chưa đọc được mã shop, bạn thử lại sau vài giờ."
        : "Shop này hiện không có mã đang dùng được."}</p>}

      <h3>Mã toàn sàn đang có</h3>
      {sitewide.length ? (
        <ul className="vm-list">{sitewide.slice(0, 4).map(({ t, s }) => <Platform key={t.key} t={t} s={s} />)}</ul>
      ) : <p className="hint">Chưa có mã toàn sàn mới trong 24 giờ qua.</p>}

      {category.length ? (<>
        <h3>Mã ngành hàng <small>áp khi món đúng ngành</small></h3>
        <ul className="vm-list">{category.slice(0, 3).map(({ t, s }) => <Platform key={t.key} t={t} s={s} />)}</ul>
      </>) : null}

      <p className="fine">Mức giảm thật xem lúc thanh toán trên Shopee; mã có thể hết lượt. Dùng mã thì tiền hoàn tính trên giá sau giảm.</p>
    </section>
  );
}

function Platform({ t, s }: { t: Ticket; s: number }) {
  return (
    <Row name={t.stub} terms={[`${t.unit} ${t.value}`, t.cond].filter(Boolean).join(" · ")} saving={s}>
      {t.cta ? <a className="vsave" href={t.cta.url} {...LINK} data-voucher={JSON.stringify(tagOf(t))}>Lưu mã</a> : null}
    </Row>
  );
}
