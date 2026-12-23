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

const EMOJI = /[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}️‍]/gu;
const BULLET = /^\s*[►▶•▪◆●\-–—*+]+\s*/u;
const TAGS: [RegExp, string][] = [
  [/thời trang/i, "Thời trang"], [/bách h[oó]a/i, "Bách hoá"], [/\bvip\b/i, "Shopee VIP"], [/hàng việt/i, "Hàng Việt"],
  [/\bxtra\b/i, "Xtra"], [/video/i, "Shopee Video"], [/\bfb\b|facebook|instagram/i, "FB / IG"], [/cận date/i, "Cận date"],
  [/mã shop/i, "Mã shop"], [/\blive\b/i, "Live"], [/công nghệ|điện tử/i, "Điện tử"], [/làm đẹp|mỹ phẩm/i, "Làm đẹp"],
];

function clean(s: string): string {
  return s.replace(EMOJI, " ").replace(/\s+/g, " ").replace(/\s*:\s*$/, "").trim();
}

function tidyTitle(s: string): string {
  const letters = s.replace(/[^\p{L}]/gu, "");
  let t = letters && letters === letters.toUpperCase() ? s.toLowerCase() : s;
  t = t.replace(/\bshopee\b/gi, "Shopee").replace(/\bvip\b/gi, "VIP").replace(/\bfb\b/gi, "FB");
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

const MONEY = "([\\d.,]+\\s?(?:k|tr\\d*|triệu|đ)?)";
const up = (s: string) => s.replace(/\s+/g, "").replace(/k$/i, "K").replace(/tr/i, "TR");

/** «100k» → 100.000, «2tr» → 2.000.000, «1tr2» → 1.200.000, «500.000đ» → 500.000. Không đọc được → 0. */
export function toVnd(raw: string): number {
  const s = raw.toLowerCase().replace(/\s+/g, "");
  let m = /^(\d+)(?:tr|triệu)(\d)?$/.exec(s);
  if (m) return Number(m[1]) * 1_000_000 + (m[2] ? Number(m[2]) * 100_000 : 0);
  m = /^([\d.,]+)k$/.exec(s);
  if (m) return Math.round(Number(m[1].replace(",", ".")) * 1000);
  m = /^([\d.]+)đ?$/.exec(s);
  return m ? Number(m[1].replace(/\./g, "")) : 0;
}

/** Số tiền mã giảm cho món giá `price` (0: chưa đủ đơn tối thiểu hoặc không rõ mức giảm). */
export function savingOf(t: { pct: number; off: number; cap: number; min: number }, price: number): number {
  if (!price || price < t.min) return 0;
  if (t.pct) return t.cap ? Math.round(Math.min(price * t.pct / 100, t.cap)) : 0; // không rõ mức tối đa: không ước tính
  return t.off;
}

function terms(text: string): { value: string | null; unit: string; cond: string | null; rest: string; pct: number; off: number; cap: number; min: number } {
  const pct = [...text.matchAll(/(\d{1,2})\s?%/g)].map((m) => Number(m[1])).filter((n) => n > 0 && n < 100);
  const max = new RegExp(`tối đa\\s*${MONEY}`, "i").exec(text);
  const min = new RegExp(`(?:đơn\\s*)?từ\\s*${MONEY}`, "i").exec(text);
  const money = !pct.length ? /(?:giảm\s*)?(\d{1,3})\s?k\b/i.exec(text) : null;
  const value = pct.length ? `${Math.max(...pct)}%` : money ? `${money[1]}K` : null;
  const cond = [max && /\d/.test(max[1]) ? `Tối đa ${up(max[1])}` : "", min && /\d/.test(min[1]) ? `đơn từ ${up(min[1])}` : ""]
    .filter(Boolean).join(" ");
  const rest = text.replace(/tối đa\s*\S+/i, "").replace(/(?:đơn\s*)?từ\s*[\d.,]+\S*/i, "").replace(/\s+/g, " ").trim();
  return { value, unit: pct.length > 1 ? "Giảm đến" : "Giảm", cond: cond ? cond.charAt(0).toUpperCase() + cond.slice(1) : null, rest,
    pct: pct.length === 1 ? pct[0] : 0, off: money ? Number(money[1]) * 1000 : 0,
    cap: max ? toVnd(max[1]) : 0, min: min ? toVnd(min[1]) : 0 };
}

function groupOf(text: string): string {
  return TAGS.find(([re]) => re.test(text))?.[1] ?? "Toàn sàn";
}

const hourOf = (text: string) => { const m = /(?:^|\blúc\s+)(\d{1,2})\s?h(?=\b|:)/iu.exec(text.trim()); return m && Number(m[1]) < 24 ? `Khung ${Number(m[1])}h` : null; };

/** Bài «Mã nhập tay»: mỗi dòng «AFFDWHY giảm 30% tối đa 60k cho đơn từ 159k» là một mã riêng. */
function typedCodes(p: VoucherPost): Ticket[] {
  const primary = p.buttons[0]?.url;
  return p.lines.flatMap((l, i): Ticket[] => {
    const text = clean(l.filter((x) => !x.href).map((x) => x.t).join("").replace(BULLET, ""));
    const m = /^([A-Z][A-Z0-9]{4,19})\s+(giảm\s.+)$/u.exec(text);
    if (!m) return [];
    const t = terms(m[2]);
    const url = l.find((x) => x.href)?.href ?? primary;
    return [{ key: `${p.id}-ma-${i}`, at: p.at, photo: null, group: "Mã nhập tay", stub: "Mã nhập tay", code: m[1], when: null, value: t.value, unit: t.unit,
      cond: t.cond, note: null, list: null, deal: false, pct: t.pct, off: t.off, cap: t.cap, min: t.min, cta: url ? { url, label: "Mở Shopee" } : null }];
  });
}

export function toTickets(p: VoucherPost): Ticket[] {
  const typed = typedCodes(p);
  if (typed.length) return typed;
  const c = toCard(p);
  const base = { at: c.at, photo: c.photo, code: null };
  if (c.primary || !c.sections.length) {
    const t = terms(c.title);
    const group = c.badge?.big === "Deal" ? "Deal" : groupOf([c.title, ...c.intro].join(" "));
    const list = c.sections.find((s) => s.href)?.href ?? null;
    return [{ ...base, key: c.id, when: hourOf(c.title), group, stub: group, value: c.badge?.big === "Deal" ? null : t.value, unit: t.unit,
      pct: t.pct, off: t.off, cap: t.cap, min: t.min,
      cond: t.cond, note: c.title, list, deal: c.badge?.big === "Deal",
      cta: c.primary ? { url: c.primary.url, label: c.badge?.big === "Deal" ? "Xem món" : "Lưu mã trên Shopee" } : null }];
  }
  const out: Ticket[] = [];
  c.sections.forEach((s, i) => {
    const group = groupOf(s.title);
    const rows = s.bullets.length ? s.bullets : [{ t: s.title, href: s.href }];
    rows.forEach((b, j) => {
      const url = b.href ?? s.href;
      if (!url) return;
      const t = terms(b.t);
      // «15H: Deal 119K, 299K» là giá món, không phải mức giảm.
      if (/^(?:\d{1,2}\s?h\s*:?\s*)?deal\b/i.test(b.t)) {
        out.push({ ...base, key: `${c.id}-${i}-${j}`, when: hourOf(b.t), group: "Deal", stub: "Deal", value: null, unit: "", cond: null, pct: 0, off: 0, cap: 0, min: 0,
          note: b.t.replace(/^\d{1,2}\s?h\s*:?\s*/i, ""), list: null, deal: true, cta: { url, label: "Xem trên Shopee" } });
        return;
      }
      if (/áp list|list áp/i.test(b.t)) t.cond = [t.cond, "chỉ món trong danh sách"].filter(Boolean).join(" · ");
      out.push({ ...base, key: `${c.id}-${i}-${j}`, when: hourOf(b.t), group, stub: s.title, value: t.value, unit: t.unit, cond: t.cond,
        pct: t.pct, off: t.off, cap: t.cap, min: t.min,
        note: b.t === s.title ? null : b.t, list: null, deal: false, cta: { url, label: "Lưu mã trên Shopee" } });
    });
  });
  return out;
}

/** Đơn mẫu để so các mã với nhau: mã «tối đa 2 triệu cho đơn từ 2 triệu» không hữu ích bằng mã dùng được cho đơn nhỏ. */
export const SAMPLE_ORDER = 400_000;

/** Mã nổi bật: dùng được ngay (có nút hoặc có mã chép), rõ mức giảm; xếp theo số tiền giảm cho đơn mẫu, rồi mã mới đăng.
 * `groups`: ngành của nhu cầu khách đang tìm → mã đúng ngành lên đầu, mã của ngành khác bỏ. */
export function pickTop(tickets: Ticket[], groups?: string[], limit = 3): Ticket[] {
  const fits = (t: Ticket) => SITEWIDE.has(t.group) || (groups ? groups.includes(t.group) : BY_CATEGORY.has(t.group));
  const seen = new Set<string>();
  return tickets.filter((t) => !t.deal && t.value && (t.cta || t.code) && fits(t))
    .map((t) => ({ t, own: Number(groups?.includes(t.group) ?? 0), 
      // Mã cần gói VIP hoặc chỉ áp một số món thì ít người dùng được hơn: tính nửa điểm.
      s: savingOf(t, SAMPLE_ORDER) * (t.group === "Shopee VIP" || t.cond?.includes("danh sách") ? 0.5 : 1) }))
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
export const BY_CATEGORY = new Set(["Thời trang", "Bách hoá", "Hàng Việt", "Làm đẹp", "Điện tử"]);

export type ShopCode = { code: string; percent: number; value: number; cap: number; min_spend: number; end: number; used: number; saving: number };
export type ShopCodes = { status: "ok" | "pending" | "rest" | "off" | "bad"; vouchers: ShopCode[] };
