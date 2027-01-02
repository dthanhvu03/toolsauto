// PLAN-240: bài kênh ZT báo mã 24 giờ qua (kênh web của bot cashback, chỉ máy chủ Next gọi kèm khoá chung).
const URL_ = process.env.WEB_CHANNEL_URL || "http://127.0.0.1:8093";
const SECRET = process.env.WEB_CHANNEL_SECRET || "";

export type Part = { t: string; href?: string };
export type VoucherPost = { id: string; at: string; lines: Part[][]; buttons: { text: string; url: string }[]; photo?: boolean };
export type Vouchers = { items: VoucherPost[]; push_key: string };

export async function getVouchers(): Promise<Vouchers | null> {
  if (!SECRET) return null;
  try {
    const res = await fetch(URL_ + "/vouchers", { headers: { "x-web-secret": SECRET }, cache: "no-store",
      signal: AbortSignal.timeout(5000) });
    if (!res.ok) return null;
    const data = await res.json();
    return Array.isArray(data?.items) ? { items: data.items, push_key: String(data.push_key ?? "") } : null;
  } catch {
    return null;
  }
}

// Bài kênh ZT báo mã viết kiểu tin nhắn (emoji, gạch ngang, «►»). Ở đây dựng lại thành thẻ mã gọn cho web.
export type Bullet = { t: string; href?: string };
export type Section = { title: string; href?: string; bullets: Bullet[] };
export type Card = {
  id: string; at: string; title: string; badge: { big: string; small: string } | null; tags: string[];
  intro: string[]; sections: Section[]; primary: { url: string; label: string } | null; photo: string | null;
};

const EMOJI = /[\p{Extended_Pictographic}\u{1F3FB}-\u{1F3FF}\u{1F1E6}-\u{1F1FF}️‍]/gu;
const BULLET = /^\s*[►▶•▪◆●\-–—*+]+\s*/u;
const OTHER = "Mã khác";
const PICKY = "Chọn tài khoản"; // «LỌC USER», «lọc acc»: sàn chỉ mở cho một số tài khoản, không tính là mã ai cũng dùng được
const TAGS: [RegExp, string][] = [
  [/free\s?ship|\bfs\b|\bmpvc\b/i, "Freeship"], [/thiết yếu/i, "Thiết yếu"], [/quốc tế/i, "Quốc tế"], [/shopee home|nhà cửa/i, "Nhà cửa"],
  [/thời trang/i, "Thời trang"], [/bách h(?:oá|óa|oa)/i, "Bách hoá"], [/\bs?vip/i, "Shopee VIP"], [/hàng việt/i, "Hàng Việt"],
  [/\be?xtra\b/i, "Xtra"], [/video/i, "Shopee Video"], [/\bfb\b|facebook|instagram|\bmxh\b/i, "FB / IG"], [/cận date/i, "Cận date"],
  [/mã shop/i, "Mã shop"], [/\blive\b/i, "Live"], [/công nghệ|điện tử/i, "Điện tử"], [/làm đẹp|mỹ phẩm/i, "Làm đẹp"],
];

function clean(s: string): string {
  return s.replace(EMOJI, " ").replace(/\s+/g, " ").replace(/\s*:\s*$/, "").trim();
}

function tidyTitle(s: string): string {
  const letters = s.replace(/[^\p{L}]/gu, "");
  let t = letters && letters === letters.toUpperCase() ? s.toLowerCase() : s;
  t = t.replace(/\bshopee\b/gi, "Shopee").replace(/\bvip\b/gi, "VIP").replace(/\bfb\b/gi, "FB");
  t = t.replace(/[\s:;,]+$/, ""); // «70k/0đ: ,» → «70k/0đ»
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function badgeOf(title: string, all: string): Card["badge"] {
  for (const text of [title, all]) {
    const pct = [...text.matchAll(/(\d{1,2})\s?%/g)].map((m) => Number(m[1])).filter((n) => n > 0 && n < 100);
    if (pct.length) return { big: `${Math.max(...pct)}%`, small: pct.length > 1 ? "Giảm đến" : "Giảm" };
  }
  const k = /(\d{1,3})\s?[kK]\b/.exec(title);
  if (k) return { big: `${k[1]}K`, small: "Giảm" };
  return null;
}

export function toCard(p: VoucherPost): Card {
  const rows = p.lines.filter((l) => l.length).map((l) => ({
    bullet: BULLET.test(l.map((x) => x.t).join("")),
    text: clean(l.filter((x) => !x.href).map((x) => x.t).join("").replace(BULLET, "")),
    href: l.find((x) => x.href)?.href,
  })).filter((r) => r.href || /[\p{L}\p{N}]/u.test(r.text));
  const first = rows.findIndex((r) => r.text);
  const title = first >= 0 ? tidyTitle(rows[first].text) : "Mã giảm giá Shopee";
  const intro: string[] = [];
  const sections: Section[] = [];
  rows.forEach((r, i) => {
    if (i === first && !r.href) return;
    if (r.bullet && sections.length) sections[sections.length - 1].bullets.push({ t: r.text || "Lưu mã", href: r.href });
    else if (r.href || r.bullet) sections.push({ title: r.text || "Lưu mã", href: r.href, bullets: [] });
    else intro.push(r.text);
  });
  const all = rows.map((r) => r.text).join(" ");
  const button = p.buttons[0];
  const deal = /^rẻ(\s|$)/i.test(title) || /mua/i.test(button?.text ?? "");
  return {
    id: p.id, at: p.at, title: deal ? title.replace(/^rẻ\s*[—–-]?\s*/i, "") : title, badge: deal ? { big: "Deal", small: "Giá rẻ" } : badgeOf(title, all),
    tags: TAGS.filter(([re]) => re.test(all)).map(([, name]) => name).slice(0, 3),
    photo: p.photo ? `/api/anh-ma/${p.id}` : null,
    intro, sections, primary: button ? { url: button.url, label: deal ? "Xem món trên Shopee" : "Lưu mã ngay" } : null,
  };
}

// Vé voucher (kiểu danh sách «Voucher hôm nay»): mỗi mã một vé. Bài gom nhiều mã tách thành nhiều vé.
export type Ticket = {
  key: string; at: string; group: string; stub: string; photo: string | null; value: string | null; unit: string;
  cond: string | null; note: string | null; list: string | null; cta: { url: string; label: string } | null; deal: boolean;
  code: string | null; // mã nhập tay (khách chép rồi dán ở Shopee); null = mã lưu bằng nút
  when: string | null; // «Khung 15h» khi bài ghi giờ mở mã
  pct: number; off: number; cap: number; min: number; // số để tính tiền giảm cho một món (0 = không rõ / không giới hạn)
};

// Phải có đơn vị (hoặc viết đủ số): «mua từ 2 sp» không phải là đơn từ 2 đồng.
const MONEY = "(\\d[\\d.,]*\\s?(?:k|triệu|tr\\d*|đ)|\\d[\\d.]{3,})(?![\\p{L}\\d])";
const up = (s: string) => s.replace(/\s+/g, "").replace(/k$/i, "K").replace(/triệu|tr/i, "TR").replace(/^0(?:K|đ)$/i, "0đ");

/** «100k» → 100.000, «2tr» → 2.000.000, «1tr2» → 1.200.000, «500.000đ» → 500.000. Không đọc được → null (khác với «0đ»). */
export function toVnd(raw: string): number | null {
  const s = raw.toLowerCase().replace(/\s+/g, "");
  const m = /^(\d[\d.,]*)(tr|triệu|k|đ)?(\d{1,3})?$/.exec(s);
  if (!m || (m[3] && !m[2].startsWith("tr"))) return null;
  // «1.200k», «1.500.000»: dấu ngăn hàng nghìn; «1.5tr», «99,5k»: phần lẻ.
  const n = Number(/^\d{1,3}([.,]\d{3})+$/.test(m[1]) || !m[2] || m[2] === "đ" ? m[1].replace(/[.,]/g, "") : m[1].replace(",", "."));
  if (!Number.isFinite(n)) return null;
  const unit = m[2] === "k" ? 1000 : m[2]?.startsWith("tr") ? 1_000_000 : 1;
  return Math.round(n * unit) + (m[3] ? Number(m[3].padEnd(3, "0")) * 1000 : 0); // «1tr2», «1tr25»
}

/** Số tiền mã giảm cho món giá `price` (0: chưa đủ đơn tối thiểu hoặc không rõ mức giảm). */
export function savingOf(t: { pct: number; off: number; cap: number; min: number }, price: number): number {
  if (!price || price < t.min) return 0;
  if (t.pct) return t.cap ? Math.round(Math.min(price * t.pct / 100, t.cap)) : 0; // không rõ mức tối đa: không ước tính
  return t.off;
}

type Terms = { value: string | null; unit: string; cond: string | null; pct: number; off: number; cap: number; min: number };

/** Đọc mức giảm + điều kiện. Kênh viết hai kiểu: «30% tối đa 60k từ 159k» và «30% tối đa 60K/159K», «giảm 49K/239K». */
function terms(text: string): Terms {
  const pct = [...text.matchAll(/(\d{1,2})\s?%/g)].map((m) => Number(m[1])).filter((n) => n > 0 && n < 100);
  const pair = new RegExp(`${MONEY}\\s*/\\s*${MONEY}`, "iu").exec(text);
  const max = pct.length ? new RegExp(`(?:tối đa|max)\\s*${MONEY}`, "iu").exec(text)?.[1] : undefined;
  const min = new RegExp(`(?<![\\p{L}])(?:từ|tu)\\s*${MONEY}`, "iu").exec(text)?.[1] ?? pair?.[2];
  const money = pct.length ? undefined : (pair?.[1] ?? /(?:giảm\s*)?(\d{1,3}\s?k)\b/i.exec(text)?.[1]);
  const back = /hoàn\s+(?:xu\s+)?\d/i.test(text); // hoàn xu, không trừ thẳng vào giá
  const many = /mua\s+(?:từ\s+)?(\d)(?=\s*(?:sp|món|sản phẩm|$))/iu.exec(text)?.[1];
  const cond = [max ? `Tối đa ${up(max)}` : "", min ? `đơn từ ${up(min)}` : "", many ? `mua ${many} món` : ""].filter(Boolean).join(" · ");
  const vnd = (raw?: string) => (raw ? toVnd(up(raw)) ?? 0 : 0);
  return { value: pct.length ? `${Math.max(...pct)}%` : money ? up(money) : null, unit: back ? "Hoàn xu" : pct.length > 1 ? "Giảm đến" : "Giảm",
    cond: cond ? cond.charAt(0).toUpperCase() + cond.slice(1) : null,
    pct: pct.length === 1 && !back ? pct[0] : 0, off: money && !back ? vnd(money) : 0, cap: vnd(max),
    min: min ? toVnd(up(min)) ?? Infinity : 0 }; // có ghi mức tối thiểu mà không đọc được: thà không tính còn hơn báo dùng được
}

// Chữ hay gặp trong một dòng mã áp cho mọi shop. Bỏ hết mà còn chữ khác (tên shop, tên món) thì không phải mã toàn sàn.
const COMMON = /\d+\s?%|\d[\d.,]*\s?(?:k|tr|triệu|đ|h)?(?![\p{L}])|(?<![\p{L}])(?:mã|giảm|đến|tối đa|đơn|từ|shopee|toàn sàn|sàn|back|lưu|sẵn|ví|thêm|lẹ|canh|lấy|tại|ở đây|đây|săn|tặng|nhiều|mới|hot|lượt|còn|bất ngờ|lên|voucher|x\d+|áp|list|full|hôm nay|đa số|dùng|sớm|kìa|nè|mn|ơi|nha|có|và|cho|lúc|vào|the?o?|hoàn|xu|cào|k|cpd|xử lý|kèm|aff)(?![\p{L}])|[^\p{L}]/giu;

function groupOf(text: string): string {
  const tag = TAGS.find(([re]) => re.test(text))?.[1];
  return tag ?? (text.replace(COMMON, "").length >= 3 ? OTHER : "Toàn sàn");
}

const hourOf = (text: string) => { const m = /(?:^|\blúc\s+)(\d{1,2})\s?h(?![\p{L}])/iu.exec(text.trim()); return m && Number(m[1]) < 24 ? `Khung ${Number(m[1])}h` : null; };

const picky = (s: string) => /lọc\s*(?:user|acc|tài khoản|tk)/iu.test(s);
/** Mã chỉ áp cho danh sách món đi kèm. */
export const IN_LIST = "món trong danh sách";
const LIST = /^(?:link\s+)?(?:áp\s*list|list(?:\s*áp)?|áp dụng)\b/iu;
const DEAL = /^(?:\d{1,2}\s?h\s*:?\s*)?deal\b/i;
const OFFER = /\d\s?%|(?<![\p{L}])mã(?![\p{L}])|voucher|giảm|xtra|free\s?ship|\bfs\b/iu;
// Ghi chú trong ngoặc («(Mã 50% không áp công nghệ)», «[Còn 3%]») và giờ gửi tin không phải mức giảm hay loại mã.
const bare = (s: string) => s.replace(/\([^)]*\)?|\[[^\]]*\]?/g, " ").replace(/^\d{1,2}:\d\d(?::\d\d)?\s*:?\s*/, "").replace(/(?:\s*\+)+\s*$/, "").replace(/\s+/g, " ").trim();

/** «giảm 28% tối đa 100K/300K, 25% tối đa 150K/500K» là hai mã. «giảm 20% tối đa 1TR/700K, 250K/350K» cũng là hai mã, cùng 20%. */
function offersIn(text: string): string[] {
  const parts = text.split(/,\s+|\s\+\s/).map((x) => x.trim()).filter(Boolean);
  if (parts.length < 2) return [text];
  const full = (x: string) => /\d\s?%.*(?:tối đa|max)/iu.test(x);
  const pair = (x: string) => /^\D*\d[\d.,]*\s?(?:k|tr)\s*\/\s*\d/iu.test(x) && !x.includes("%");
  if (pair(parts[0]) && parts.slice(1).every((x) => pair(x) || /^\d{1,2}\s?%/.test(x))) return parts;
  if (!full(parts[0]) || !parts.every((x) => full(x) || pair(x))) return [text];
  let pct = "";
  return parts.map((x) => {
    if (full(x)) { pct = /\d{1,2}\s?%/.exec(x)![0]; return x; }
    return `giảm ${pct} tối đa ${x}`;
  });
}

/** Bài gom nhiều mã: đi từng dòng, dòng chữ đứng riêng là tiêu đề cho các dòng sau («📌 SHOPEE VIP»), dòng «Áp list» là
 * danh sách món của mã ngay trên. Dòng «AFFDTINN giảm 30%…» là mã nhập tay. */
export function toTickets(p: VoucherPost): Ticket[] {
  const c = toCard(p);
  const base = { at: c.at, photo: c.photo, code: null, list: null };
  const rows = p.lines.filter((l) => l.length).map((l) => {
    const raw = l.filter((x) => !x.href).map((x) => x.t).join("");
    return { bullet: /^\s*[\u25A0-\u25FF\u2B1B\u2B1C►▶•\-–+]/u.test(raw), href: l.find((x) => x.href)?.href,
      text: clean(raw.replace(/^[\s\u25A0-\u25FF\uFE0F]+/u, "").replace(BULLET, "")).replace(/\s*(?:tại|ở đây|áp list|list áp)?\s*:?\s*$/iu, (m) => /list/i.test(m) ? " áp list" : "").trim() };
  }).filter((r) => r.href || /[\p{L}\p{N}]/u.test(r.text));
  const linked = rows.filter((r) => r.href).length;
  const typed = (text: string) => /^((?:[A-Z][A-Z0-9]{4,19})(?:\s*,\s*[A-Z][A-Z0-9]{4,19})*)\s+(giảm\s.+)$/u.exec(text.replace(/^(?:\d{1,2}h\s*:?\s*)?(?:(?:lẹ|back|thêm|mã)\s+)*/iu, ""));

  // Bài một mã: cả bài là một vé, nút ở dưới bài.
  if (c.primary && !linked && !rows.some((r) => typed(r.text))) {
    const deal = c.badge?.big === "Deal" || !OFFER.test(c.title);
    const t = terms(bare(c.title));
    const own = groupOf(bare(c.title));
    const group = deal ? "Deal" : picky(c.title) ? PICKY : own === "Toàn sàn" ? TAGS.find(([re]) => re.test(c.intro.join(" ")))?.[1] ?? own : own;
    return [{ ...base, ...t, key: c.id, when: hourOf(c.title), group, stub: group, value: deal ? null : t.value, note: tidyTitle(bare(c.title)), deal,
      cta: { url: c.primary.url, label: deal ? "Xem món" : "Lưu mã trên Shopee" } }];
  }

  const out: Ticket[] = [];
  let head = { text: "", href: c.primary?.url as string | undefined };
  let last = 0; // vé đầu tiên của dòng mã gần nhất, để gắn danh sách món
  rows.forEach((row, i) => {
    const r = { ...row, text: bare(row.text) };
    const code = typed(r.text);
    const next = rows[i + 1];
    if (code) {
      const url = r.href ?? head.href ?? c.primary?.url;
      const t = terms(code[2]);
      last = out.length;
      code[1].split(/\s*,\s*/).forEach((name, n) => out.push({ ...base, ...t, key: `${p.id}-ma-${i}${n ? `-${n}` : ""}`, group: "Mã nhập tay", stub: "Mã nhập tay",
        code: name, when: hourOf(r.text), note: null, deal: false, cta: url ? { url, label: "Mở Shopee" } : null }));
      return;
    }
    if (LIST.test(r.text) && r.href) { for (const t of out.slice(last)) t.list ??= r.href; return; }
    if (!r.bullet && (!r.href || next?.bullet)) { head = { text: row.text, href: r.href ?? c.primary?.url }; if (!r.href || next?.bullet) return; }
    const url = r.href ?? head.href;
    if (!url || !r.text) return;
    // «Mã 1», «Hồng», «Nếu chưa đủ 2 món…» chỉ có nghĩa khi đọc cùng tiêu đề: lấy tiêu đề làm nội dung.
    if (!/\d\s?(?:%|k|tr)/iu.test(r.text) && /\d\s?(?:%|k\b)/iu.test(head.text) && !/^(?:full|săn)\s/iu.test(head.text)) r.text = bare(head.text);
    const own = groupOf(r.text);
    // Tiêu đề bài («FULL MÃ SHOPEE 9H») không nói loại mã; tiêu đề mục («SHOPEE VIP») thì có.
    const ofHead = TAGS.find(([re]) => re.test(head.text))?.[1];
    const deal = DEAL.test(r.text) || (/\bdeal\b|rẻ/i.test(head.text) && !/%/.test(r.text)) || (!OFFER.test(r.text) && !OFFER.test(head.text) && !ofHead);
    if (deal && r.text.length <= 8 && !/\d/.test(r.text)) return; // «Hồng», «Tím»: màu của món, không phải một món riêng
    const group = deal ? "Deal" : picky(row.text) || picky(head.text) ? PICKY : own === "Toàn sàn" || own === OTHER ? ofHead ?? own : own;
    const offers = deal ? [r.text] : offersIn(r.text);
    last = out.length;
    offers.forEach((text, n) => {
      const t = terms(text);
      if (/áp list/i.test(r.text)) t.cond = [t.cond, IN_LIST].filter(Boolean).join(" · ");
      out.push({ ...base, ...t, key: `${p.id}-${i}${n ? `-${n}` : ""}`, when: hourOf(r.text), group, stub: group, value: deal ? null : t.value,
        note: tidyTitle(r.text.replace(/^\d{1,2}\s?h\s*:?\s*/i, "").replace(/\s*áp list$/i, "")), deal, cta: { url, label: deal ? "Xem trên Shopee" : "Lưu mã trên Shopee" } });
    });
  });
  return out;
}

/** Khu mã trên /ma-giam-gia: mỗi mã một dòng, chia theo việc khách làm được với nó; mã trùng mức giảm + điều kiện chỉ giữ bản mới nhất. */
export type Shelf = { id: string; title: string; hint: string; rows: Ticket[] };
const SHELVES: [string, string, string, (t: Ticket) => boolean][] = [
  ["san", "Toàn sàn", "Áp nhiều shop, bấm lưu rồi mua", (t) => !t.deal && !t.code && !!t.value && (SITEWIDE.has(t.group) || t.group === "Freeship")],
  ["nhap", "Nhập tay", "Chép mã, dán ở bước thanh toán. Chỉ áp cho món trong danh sách", (t) => !!t.code],
  ["nganh", "Theo ngành", "Chỉ áp món đúng ngành", (t) => !t.deal && !t.code && !!t.value && BY_CATEGORY.has(t.group)],
  ["shop", "Shop & mã khác", "Chỉ áp shop, món hoặc tài khoản được chọn", (t) => !t.deal && !t.code],
  ["deal", "Deal lẻ", "Món giá rẻ, không phải mã giảm", (t) => t.deal],
];

/** `best`: mã đã nằm ở thẻ nổi bật phía trên, không lặp lại trong kệ. */
export function shelvesOf(tickets: Ticket[], groups?: string[], best: Ticket[] = []): Shelf[] {
  const same = (t: Ticket) => best.some((b) => b.group === t.group && b.value === t.value && b.cap === t.cap && b.min === t.min && b.code === t.code);
  const left = tickets.filter((t) => !same(t) && (t.value || t.note)).sort((a, b) => b.at.localeCompare(a.at));
  // Mã trong 3 giờ gần nhất lên trước, trong đó mã giảm nhiều cho đơn mẫu đứng đầu; mã cũ hơn giữ thứ tự mới → cũ.
  const newest = Date.parse(left[0]?.at ?? "");
  const late = (t: Ticket) => newest - Date.parse(t.at) < 3 * 3600_000;
  const shelves = SHELVES.map(([id, title, hint, fits]) => {
    const seen = new Set<string>();
    const rows: Ticket[] = [];
    for (let i = 0; i < left.length;) {
      if (!fits(left[i])) { i++; continue; }
      const [t] = left.splice(i, 1);
      const key = t.code ?? (t.deal || !t.value || id === "shop" ? `${t.note}` : `${t.group}|${t.value}|${t.cap}|${t.min}`).toLowerCase();
      if (!seen.has(key)) { seen.add(key); rows.push(t); }
    }
    if (id === "san" || id === "nganh") rows.sort((a, b) => Number(late(b)) - Number(late(a)) || (late(a) ? worth(b) - worth(a) : 0));
    return { id, title, hint, rows: id === "shop" ? [...rows.filter((t) => t.value), ...rows.filter((t) => !t.value)] : rows };
  }).filter((x) => x.rows.length);
  // Khách đang tìm một nhu cầu có ngành riêng thì khu theo ngành lên đầu, đúng ngành đó trước.
  if (groups?.length) {
    shelves.sort((a, b) => Number(b.id === "nganh") - Number(a.id === "nganh"));
    for (const x of shelves) if (x.id === "nganh") x.rows.sort((a, b) => Number(groups.includes(b.group)) - Number(groups.includes(a.group)));
  }
  return shelves;
}

/** Đơn mẫu để so các mã với nhau: mã «tối đa 2 triệu cho đơn từ 2 triệu» không hữu ích bằng mã dùng được cho đơn nhỏ. */
export const SAMPLE_ORDER = 400_000;

// Mã cần gói VIP hoặc chỉ áp một số món thì ít người dùng được hơn: tính nửa điểm.
const worth = (t: Ticket) => savingOf(t, SAMPLE_ORDER) * (t.group === "Shopee VIP" || t.list || t.cond?.includes(IN_LIST) ? 0.5 : 1);

/** Mã nổi bật: dùng được ngay (có nút hoặc có mã chép), rõ mức giảm; xếp theo số tiền giảm cho đơn mẫu, rồi mã mới đăng.
 * `groups`: ngành của nhu cầu khách đang tìm → mã đúng ngành lên đầu, mã của ngành khác bỏ. */
export function pickTop(tickets: Ticket[], groups?: string[], limit = 3): Ticket[] {
  const fits = (t: Ticket) => SITEWIDE.has(t.group) || (groups ? groups.includes(t.group) : BY_CATEGORY.has(t.group));
  const seen = new Set<string>();
  return tickets.filter((t) => !t.deal && t.value && (t.cta || t.code) && fits(t))
    .map((t) => ({ t, own: Number(groups?.includes(t.group) ?? 0), 
s: worth(t) }))
    .sort((a, b) => b.own - a.own || b.s - a.s || b.t.at.localeCompare(a.t.at))
    .filter(({ t }) => { const k = `${t.group}|${t.value}|${t.cond}`; return !seen.has(k) && !!seen.add(k); })
    .slice(0, limit).map((x) => x.t);
}

const DROPS = [0, 9, 15, 20];
/** Đợt sàn thường thêm lượt gần nhất tới đây, giờ Việt Nam. */
export function nextDrop(now: number): string {
  const hour = new Date(now + 7 * 3600_000).getUTCHours();
  const next = DROPS.find((h) => h > hour);
  return next === undefined ? "0h đêm nay" : `${next}h hôm nay`;
}

/** Thông tin mã gửi GA (không có link). */
export const tagOf = (t: Ticket) => ({ voucher_id: t.key, voucher_type: t.group, ...(t.pct ? { discount_percent: t.pct } : {}), ...(t.off ? { discount_amount: t.off } : {}) });

/** Loại vé áp được cho món bất kỳ (toàn sàn) / chỉ món đúng ngành; còn lại (mã một shop, cận date, kênh video, deal) bỏ. */
export const SITEWIDE = new Set(["Toàn sàn", "Xtra", "Shopee VIP", "FB / IG"]);
export const BY_CATEGORY = new Set(["Thời trang", "Bách hoá", "Hàng Việt", "Làm đẹp", "Điện tử", "Thiết yếu", "Quốc tế", "Nhà cửa"]);

export type ShopCode = { code: string; percent: number; value: number; cap: number; min_spend: number; end: number; used: number; saving: number };
export type ShopCodes = { status: "ok" | "pending" | "rest" | "off" | "bad"; vouchers: ShopCode[] };

/** Đổi khi có bài thêm, bớt hoặc sửa nội dung. */
export function voucherStamp(v: Vouchers): string {
  let h = 0;
  for (const c of JSON.stringify(v.items)) h = (Math.imul(h, 31) + c.charCodeAt(0)) | 0;
  return `${v.items.length}.${h}`;
}
