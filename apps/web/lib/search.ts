// PLAN-244: tìm trong kho web đã soát sẵn (deal hôm nay, đánh giá cao theo ngành, góc Tết, TikTok), khoảng 2.000 món.
// Không gọi nguồn ngoài nên có ngay kết quả, kể cả lúc nguồn tìm Shopee lỗi hay hết lượt.
import { getGu, getHome, getTet, getTikTok, getTop, type ShelfItem } from "./api";
import { SCANNED } from "./gu-list";
import { tiktokLink, shopeeLink } from "@/components/CashbackLink";
import { POPULAR, needOf, type Need } from "./needs";
import { fold, hasMarks, tokens } from "./text";
import { toVnd } from "./vouchers";

export type Hit = {
  id: string; name: string; price: number; usual: number; rating: number; sold: number; thumb: string; cashback: number;
  href: string; market: "shopee" | "tiktok"; deal: boolean;
  link?: string; direct?: string; cash?: boolean; // nút mua (trang gu)
};
export type Row = Hit & { gu: string[]; cat: string; kw: string; words: string[]; plain: string[] };
const STUDENT_PRICE = 200_000;
const cap = /(?:dưới|duoi)\s*(\d+(?:[.,]\d+)?\s*(?:k|triệu|trieu|tr\d?))(?![\p{L}\d])/iu;

export async function catalog(): Promise<Row[]> {
  const home = await getHome();
  const [tet, tiktok, gus, ...tops] = await Promise.all([getTet(), getTikTok(), Promise.all(SCANNED.map(getGu)),
    ...(home?.categories ?? []).filter((c) => c.top).map((c) => getTop(c.key))]);
  const rows = new Map<string, Row>();
  const add = (h: Hit, cat: string, kw: string, gu?: string) => {
    const old = rows.get(h.id);
    if (old) { if (gu && !old.gu.includes(gu)) old.gu.push(gu); return; }
    const words = tokens(h.name.normalize("NFKC").toLowerCase());
    rows.set(h.id, { ...h, gu: gu ? [gu] : [], cat, kw: kw.toLowerCase(), words, plain: words.map(fold) });
  };
  const check = (link: string) => `/kiem-tra?link=${encodeURIComponent(link)}`;
  for (const d of home?.deals ?? []) add({ id: String(d.id), name: d.name, price: d.price, usual: d.usual, rating: d.rating, sold: d.sold_30d, thumb: d.thumb,
    cashback: d.cashback, href: `/deal/${d.slug}`, market: "shopee", deal: true,
    link: shopeeLink(d.shop_id, d.id), direct: d.buy_url, cash: d.cashback > 0 }, d.group, "");
  const shelf = (i: ShelfItem, gu?: string) => add({ id: String(i.id), name: i.name, price: i.price, usual: i.change <= -5 ? i.usual : 0,
    rating: i.rating, sold: i.sold_30d, thumb: i.thumb, cashback: 0, href: check(shopeeLink(i.shop_id, i.id)), market: "shopee", deal: false,
    link: shopeeLink(i.shop_id, i.id), direct: i.buy_url, cash: !!i.cashback_url }, i.cat, i.kw, gu);
  for (const i of [...tops.flatMap((t) => t?.items ?? []), ...(tet?.items ?? [])]) shelf(i);
  for (const g of gus) for (const i of g?.items ?? []) shelf(i, g!.gu);
  for (const i of tiktok?.items ?? []) add({ id: `t${i.id}`, name: i.name, price: i.price, usual: 0, rating: i.reviews ? i.score : 0, sold: i.sold, thumb: i.image,
    cashback: i.cashback, href: check(tiktokLink(i.id)), market: "tiktok", deal: false,
    link: tiktokLink(i.id), direct: i.buy_url, cash: !!i.cashback_url }, i.group, "");
  return [...rows.values()];
}

/** Cả cụm từ nằm liền nhau trong tên. Cụm có dấu so đúng dấu («sạc» khác «sắc»), không dấu thì so chữ không dấu. */
function phrase(row: Row, text: string): boolean {
  const want = tokens(text.normalize("NFC").toLowerCase()), marked = hasMarks(text), words = marked ? row.words : row.plain;
  for (let i = 0; i + want.length <= words.length; i++) if (want.every((w, j) => words[i + j] === w)) return true;
  return false;
}

/** Điểm xếp hạng cho học sinh, sinh viên: bán chạy, sao cao, giá thấp; món đang giảm được cộng thêm. */
export const worth = (r: Row) => Math.log10(r.sold + 10) + (r.rating ? (r.rating - 4.5) * 2 : 0) - Math.max(0, Math.log10(r.price / STUDENT_PRICE)) * 2.5
  + (r.price <= STUDENT_PRICE ? 0.4 : 0) + (r.deal ? 0.5 : 0);

const strip = ({ gu: _g, cat: _c, kw: _k, words: _w, plain: _p, ...hit }: Row): Hit => hit;

function pickNeed(rows: Row[], n: Need, any: string[]): Row[] {
  return rows.filter((r) => (!n.cats || n.cats.includes(r.cat)) && any.some((t) => phrase(r, t)) && !n.not?.some((t) => phrase(r, t)))
    .sort((a, b) => Number(n.kw?.includes(b.kw) ?? 0) - Number(n.kw?.includes(a.kw) ?? 0) || worth(b) - worth(a));
}

/** Nhu cầu gồm nhiều loại món: xen kẽ từng loại để không dồn toàn kệ hay toàn móc lên đầu. */
function mix(rows: Row[], any: string[]): Row[] {
  const piles = any.map((t) => [] as Row[]);
  for (const r of rows) piles[any.findIndex((t) => phrase(r, t))]?.push(r);
  const out: Row[] = [];
  for (let i = 0; out.length < rows.length && i < rows.length; i++) for (const p of piles) if (p[i]) out.push(p[i]);
  return out;
}

const SIDE = new Set("khay giấy lót ốp dây túi hộp vỉ miếng kệ nắp phụ kiện giá đỡ bao vỏ đế tấm cho".split(" "));
/** Chính món đang tìm: cụm nằm trong 3 chữ đầu của tên, không phải đồ đi kèm («Khay giấy lót nồi chiên»). Như `side_item` bên cashback. */
function headed(r: Row, want: string[], marked: boolean): boolean {
  const list = marked ? r.words : r.plain;
  for (let i = 0; i < 3; i++) if (want.every((w, j) => list[i + j] === w)) return !r.words.slice(0, i).some((w) => SIDE.has(w));
  return false;
}

export type Local = { hits: Hit[]; near: Hit[]; need?: Need };

export async function searchNeed(n: Need, limit: number, max = 0): Promise<Local> {
  const rows = (await catalog()).filter((r) => !max || r.price <= max);
  const found = pickNeed(rows, n, n.any);
  const many = n.any.length > 3 && !n.kw ? mix(found, n.any) : found;
  const near = found.length < 3 && n.near ? pickNeed(rows, { ...n, cats: undefined, kw: undefined }, n.near).filter((r) => !found.includes(r)) : [];
  return { hits: many.slice(0, limit).map(strip), near: near.slice(0, limit).map(strip), need: n };
}

export async function searchLocal(q: string, limit = 12): Promise<Local> {
  const m = cap.exec(q), max = m ? toVnd(m[1].replace(/trieu/i, "tr")) ?? 0 : 0;
  const text = q.replace(cap, "").trim() || q;
  const need = needOf(text) ?? needOf(q);
  if (need) return searchNeed(need, limit, max);
  const rows = (await catalog()).filter((r) => !max || r.price <= max);
  const want = tokens(text.normalize("NFC").toLowerCase());
  if (!want.length) return { hits: [], near: [] };
  // Từ ngắn phải đúng cả từ («ao» không khớp «bao»); từ dài khớp phần đầu («nghe» khớp «nghemax»).
  const has = (r: Row, w: string) => { const list = hasMarks(w) ? r.words : r.plain; return list.some((x) => x === w || (w.length >= 5 && x.startsWith(w))); };
  const scored = rows.map((r) => ({ r, n: want.filter((w) => has(r, w)).length })).filter((x) => x.n);
  const full = scored.filter((x) => x.n === want.length).map(({ r }) => ({ r, s: worth(r) + (phrase(r, text) ? 4 : 0) + (headed(r, want, hasMarks(text)) ? 2 : 0) + (r.kw && fold(r.kw).includes(fold(text)) ? 2 : 0) }));
  // Đủ mọi chữ nhưng rời rạc trong tên dài thường là món khác hẳn → chỉ coi là gần đúng.
  const tight = want.length === 1 ? full : full.filter((x) => x.s - worth(x.r) >= 2);
  const loose = full.filter((x) => !tight.includes(x)).sort((a, b) => b.s - a.s).map((x) => x.r);
  const part = scored.filter((x) => x.n < want.length && x.n >= Math.ceil(want.length / 2)).sort((a, b) => b.n - a.n || worth(b.r) - worth(a.r)).map((x) => x.r);
  return { hits: tight.sort((a, b) => b.s - a.s).slice(0, limit).map((x) => strip(x.r)), near: tight.length >= 3 ? [] : [...loose, ...part].slice(0, limit).map(strip) };
}

/** Món cùng loại với một tên sản phẩm dài: thử cụm 3 chữ rồi 2 chữ từ đầu tên («Quần jeans nam dáng…» → «quần jeans nam»). */
export async function similar(name: string, limit: number): Promise<Hit[]> {
  const words = tokens(name.normalize("NFC").toLowerCase()).filter((w) => !/\d/.test(w)), rows = await catalog();
  const kids = words.includes("bé");
  for (const size of [3, 2]) for (let i = 0; i + size <= Math.min(words.length, 6); i++) {
    const found = rows.filter((r) => phrase(r, words.slice(i, i + size).join(" ")) && (kids || !(r.cat === "be" || r.words.includes("bé"))));
    if (found.length >= 4) return found.sort((a, b) => worth(b) - worth(a)).slice(0, limit).map(strip);
  }
  return [];
}

/** Món bán chạy giá mềm, cho lúc không có gì khớp. */
export async function popular(limit = 6): Promise<Hit[]> {
  return (await catalog()).filter((r) => r.price <= STUDENT_PRICE).sort((a, b) => worth(b) - worth(a)).slice(0, limit).map(strip);
}

export type Suggest = { words: string[]; items: Hit[] };

/** Gợi ý khi khách đang gõ: chữ cuối chỉ cần khớp phần đầu («áo kho» → «áo khoác»). Chỉ đọc kho web. */
export async function suggest(q: string, limit = 6): Promise<Suggest> {
  const text = q.normalize("NFC").toLowerCase().trim(), want = tokens(text);
  if (!want.length || text.length < 2) return { words: [], items: [] };
  const rows = await catalog(), last = want.length - 1;
  const kids = want.some((w) => w === "bé" || w === "be"); // không nhắc tới bé thì đồ trẻ em xuống dưới
  const at = (list: string[], marked: string[]) => { // vị trí cụm liền nhau, -1 nếu không có
    for (let i = 0; i + want.length <= list.length; i++)
      if (want.every((w, j) => { const x = (hasMarks(w) ? marked : list)[i + j]; return j === last ? x.startsWith(w) : x === w; })) return i;
    return -1;
  };
  const items = rows.map((r) => ({ r, at: at(r.plain, r.words) })).filter((x) => x.at >= 0)
    .map(({ r, at: i }) => ({ r, s: worth(r) + (i < 3 ? 1 : 0) + (r.thumb ? 0 : -5) - (!kids && (r.cat === "be" || r.words.includes("bé")) ? 3 : 0) })).sort((a, b) => b.s - a.s).slice(0, limit).map((x) => strip(x.r));
  const words = [...new Set([...POPULAR, ...rows.map((r) => r.kw)])].filter((k) => {
    if (!k || k.toLowerCase() === text) return false;
    const w = tokens(k.toLowerCase());
    return at(w.map(fold), w) >= 0;
  }).sort((a, b) => a.length - b.length).slice(0, 3);
  return { words, items };
}
