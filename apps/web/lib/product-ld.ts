// JSON-LD Product (PLAN-276). Google bắt buộc có `image`: mọi Product đi qua hàm này, không có ảnh hợp lệ thì không xuất.
// Chỉ khai điều có thật. Không khai gtin (món không có mã vạch), shippingDetails và hasMerchantReturnPolicy (web chưa
// công bố chính sách giao hàng / đổi trả nào; món Shopee thì do từng shop trên sàn quyết định).
import type { AiItem, Deal } from "./api";
import { compact, vnd } from "./format";
import { SITE_NAME, SITE_URL } from "./site";

type Json = Record<string, unknown>;
type Input = { name: string; image: string | null | undefined; description: string; offer: Json; url?: string; brand?: string | null; aggregateRating?: Json };

/** URL ảnh tuyệt đối https; đường dẫn trong web thì ghép tên miền. Không hợp lệ → null. */
export function absoluteImage(image: string | null | undefined): string | null {
  const raw = image?.trim();
  if (!raw) return null;
  try {
    const url = new URL(raw, SITE_URL);
    return url.protocol === "https:" && url.pathname !== "/" ? url.href : null;
  } catch {
    return null;
  }
}

export function productLd({ name, image, description, offer, url, brand, aggregateRating }: Input): Json | null {
  const picture = absoluteImage(image);
  if (!picture || !name.trim()) return null;
  return {
    "@type": "Product", name, image: [picture], description: description || undefined, url,
    brand: brand ? { "@type": "Brand", name: brand } : undefined, aggregateRating,
    offers: { "@type": "Offer", priceCurrency: "VND", ...offer },
  };
}

// ---------- deal Shopee ----------

export function dealSummary(d: Deal): string {
  return [`Giá ${vnd(d.price)}${d.usual > d.price ? `, thường ${vnd(d.usual)}` : ""}${d.lowest_30d ? ", thấp nhất 30 ngày" : ""}.`,
    d.cashback > 0 ? `Mua có hoàn tiền khoảng ${vnd(d.cashback)}.` : "",
    `Bán ${compact(d.sold_30d)} trong 30 ngày${d.rating ? `, ${d.rating.toFixed(1)}★` : ""}.`].filter(Boolean).join(" ");
}

/** Tên shop là người bán, không phải thương hiệu: khai ở `seller`, không khai `brand`. */
export const dealLd = (d: Deal, extra: Pick<Input, "url" | "aggregateRating"> = {}) => productLd({
  name: d.name, image: d.image, description: `${d.name}. ${dealSummary(d)}`, ...extra,
  offer: { price: d.price, availability: "https://schema.org/InStock", url: d.buy_url,
    seller: d.shop ? { "@type": "Organization", name: d.shop } : undefined },
});

// ---------- món AI Store ----------

/** Chỉ chữ in được bằng phông ảnh: bỏ biểu tượng cảm xúc, ký hiệu lạ. */
export const plainName = (text: string) => text.normalize("NFC").replace(/[^\p{Script=Latin}\p{N} .,:;+%$()[\]&/|~<>·–-]/gu, " ")
  .replace(/\s+/g, " ").replace(/^[\s.,:;·–-]+|[\s,:;·–-]+$/g, "");

/** Ảnh riêng của món (app/ai-store/[slug]/anh). Tên không còn chữ nào để in → null. */
export const aiImage = (item: AiItem) => (plainName(item.name) ? `/ai-store/${item.slug}/anh` : null);

export function aiSummary(item: AiItem): string {
  const text = item.description.replace(/\s+/g, " ").trim();
  const base = `${item.name}: ${vnd(item.price)}${item.warranty ? `, bảo hành ${item.warranty}` : ""}. Mua và nhận ngay trong bot Telegram.`;
  return text ? `${base} ${text}`.slice(0, 160) : base;
}

// Thương hiệu: chỉ khi tên món MỞ ĐẦU bằng tên sản phẩm của hãng. «API Claude», «Số Verify Chat GPT»… không phải hàng của
// hãng nên không khai.
const BRANDS: [RegExp, string][] = [
  [/^(?:slot )?chat ?gpt\b/i, "ChatGPT"], [/^claude pro\b/i, "Claude"], [/^muse ai\b/i, "Muse AI"], [/^(?:slot )?canva\b/i, "Canva"],
  [/^capcut\b/i, "CapCut"], [/^meitu\b/i, "Meitu"], [/^xingtu\b/i, "Xingtu"], [/^wink\b/i, "Wink"], [/^higgsfield\b/i, "Higgsfield"],
  [/^elevenlabs\b/i, "ElevenLabs"], [/^grok premium\b/i, "Grok"], [/^zoom\b/i, "Zoom"], [/^autodesk\b/i, "Autodesk"],
  [/^express ?vpn\b/i, "ExpressVPN"], [/^(?:key )?hma vpn\b/i, "HMA"], [/^nordvpn\b/i, "NordVPN"], [/^proton vpn\b/i, "Proton VPN"],
  [/^surfshark\b/i, "Surfshark"], [/^netflix\b/i, "Netflix"], [/^(?:key )?(?:office|windows)\b/i, "Microsoft"],
];
export const aiBrand = (name: string) => BRANDS.find(([pattern]) => pattern.test(plainName(name)))?.[1] ?? null;

const AVAILABILITY: Record<AiItem["state"], string> = {
  in: "https://schema.org/InStock", ask: "https://schema.org/LimitedAvailability", out: "https://schema.org/OutOfStock",
};

export function aiLd(item: AiItem) {
  const url = `${SITE_URL}/ai-store/${item.slug}`;
  return productLd({ name: item.name, image: aiImage(item), description: aiSummary(item), url, brand: aiBrand(item.name),
    offer: { price: item.price, availability: AVAILABILITY[item.state], url, seller: { "@type": "Organization", name: SITE_NAME } } });
}
