import type { Metadata } from "next";
import { AiCard } from "@/components/AiCard";
import { Icon } from "@/components/Icon";
import { getAiStore } from "@/lib/api";
import { SITE_URL } from "@/lib/site";

export const revalidate = 60;

const TITLE = "AI Store: tài khoản AI giá tốt";
const LEAD = "ChatGPT, Claude, Gemini, Muse AI và nhiều món khác. Xem giá ở đây, mua và nhận hàng tự động trong bot Telegram.";

export const metadata: Metadata = {
  title: TITLE, description: LEAD, alternates: { canonical: "/ai-store" },
  openGraph: { title: TITLE, description: LEAD, url: "/ai-store" },
};

export default async function AiStorePage() {
  const store = await getAiStore();
  const groups = (store?.groups ?? []).filter((g) => g.items.length);
  const buyable = groups.flatMap((g) => g.items).filter((i) => i.state !== "out");
  const jsonLd = {
    "@context": "https://schema.org", "@type": "ItemList", name: TITLE,
    itemListElement: buyable.map((item, i) => ({ "@type": "ListItem", position: i + 1, url: `${SITE_URL}/ai-store/${item.slug}`, name: item.name })),
  };
  return (
    <main>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section className="band">
        <div className="wrap band-row">
          <span className="eyebrow">AI Store</span>
          <h1>Tài khoản AI giá tốt, <em>nhận ngay</em> sau khi trả tiền</h1>
          <p>{LEAD}</p>
        </div>
      </section>
      <div className="wrap page">
        <div className="block listing">
        {groups.length ? (
          <nav className="chips" aria-label="Nhóm món">
            {groups.map((g) => <a key={g.key} href={`#nhom-${g.key}`}>{g.label} <small>{g.items.length}</small></a>)}
          </nav>
        ) : null}
        <div className="listing-main">
        {groups.length ? groups.map((g) => (
          <section key={g.key} className="block" id={`nhom-${g.key}`}>
            <div className="block-head"><h2>{g.label}</h2><span>{g.items.length} món</span></div>
            <div className="ai-grid">{g.items.map((item) => <AiCard key={item.id} item={item} light />)}</div>
          </section>
        )) : <p className="hint">Shop đang cập nhật món, bạn quay lại sau nhé.</p>}
        </div>
        </div>
        <section className="how">
          <div><h2>Mua thế nào?</h2><p>Thanh toán và nhận hàng đều trong bot Telegram.</p></div>
          <ol>
            <li><b>1</b>Chọn món, bấm «Mua ngay»: bot mở đúng món</li>
            <li><b>2</b>Trả bằng số dư ví hoặc quét mã QR ngân hàng</li>
            <li><b>3</b>Món tự động gửi ngay trong bot. Món «Hỏi shop» thì shop xác nhận còn hàng trước</li>
          </ol>
        </section>
        <p className="hint"><Icon name="shield" size={15} /> Giá là giá lẻ hiện tại trong bot và có thể đổi theo nguồn hàng. Cộng tác viên xem giá riêng trong bot.</p>
      </div>
    </main>
  );
}
