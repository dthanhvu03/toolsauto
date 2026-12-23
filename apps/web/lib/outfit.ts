// PLAN-252 «Phối với món này»: hỏi kênh web của bot (cashback_bot/phoi_do.py) rồi ghép thêm tiền hoàn, nút mua từ kho web.
import { channel } from "./account";
import { shopeeThumb } from "./img";
import { shopeeLink } from "@/components/CashbackLink";
import { catalog } from "./search";

export type OutfitPiece = { id: string; kind: string; name: string; price: number; thumb: string; cashback: number; cash: boolean; link: string; direct: string; href: string };
export type OutfitSet = { pieces: OutfitPiece[]; total: number; cashback: number };
export type OutfitItem = { key: string; name: string; price: number; image: string };
type Raw = { item_id: number; shop_id: number; name: string; price: number; image: string; kind: string };

const KIND: Record<string, string> = { ao: "Áo", ao_khoac: "Áo khoác", dam: "Đầm", vay: "Chân váy", quan: "Quần", giay: "Giày dép", tui: "Túi", ao_dai: "Áo dài", bo: "Nguyên bộ" };

/** `item` có đủ tên / ảnh: món mới (chỉ máy chủ web gọi). Chỉ có `key`: đổi bộ cho món đã biết. null: chưa có gì để hiện. */
export async function getOutfits(item: Partial<OutfitItem> & { key: string }, turn = 0, ip = ""): Promise<OutfitSet[] | null> {
  const [res, stock] = await Promise.all([
    channel("POST", "/outfit", { ...item, lan: turn }, undefined, ip ? { "x-client-ip": ip } : {}, 20000), catalog()]);
  if (res.status !== 200 || !Array.isArray(res.data?.sets) || !res.data.sets.length) return null;
  const known = new Map(stock.map((r) => [r.id, r]));
  return (res.data.sets as Raw[][]).map((set) => {
    const pieces = set.map((p) => {
      const row = known.get(String(p.item_id)), link = shopeeLink(p.shop_id, p.item_id);
      return { id: String(p.item_id), kind: KIND[p.kind] ?? "", name: p.name, price: row?.price ?? p.price, thumb: row?.thumb || shopeeThumb(p.image),
        cashback: row?.cashback ?? 0, cash: row?.cash ?? true, link: row?.link ?? link, direct: row?.direct ?? link,
        href: `/kiem-tra?link=${encodeURIComponent(link)}` };
    });
    return { pieces, total: pieces.reduce((a, p) => a + p.price, 0), cashback: pieces.reduce((a, p) => a + p.cashback, 0) };
  });
}
