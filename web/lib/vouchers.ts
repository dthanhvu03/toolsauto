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
};

const MONEY = "([\\d.,]+\\s?(?:k|tr\\d*|triệu|đ)?)";
const up = (s: string) => s.replace(/\s+/g, "").replace(/k$/i, "K").replace(/tr/i, "TR");

function terms(text: string): { value: string | null; unit: string; cond: string | null; rest: string } {
  const pct = [...text.matchAll(/(\d{1,2})\s?%/g)].map((m) => Number(m[1])).filter((n) => n > 0 && n < 100);
  const max = new RegExp(`tối đa\\s*${MONEY}`, "i").exec(text);
  const min = new RegExp(`(?:đơn\\s*)?từ\\s*${MONEY}`, "i").exec(text);
  const money = !pct.length ? /(?:giảm\s*)?(\d{1,3})\s?k\b/i.exec(text) : null;
  const value = pct.length ? `${Math.max(...pct)}%` : money ? `${money[1]}K` : null;
  const cond = [max && /\d/.test(max[1]) ? `Tối đa ${up(max[1])}` : "", min && /\d/.test(min[1]) ? `đơn từ ${up(min[1])}` : ""]
    .filter(Boolean).join(" ");
  const rest = text.replace(/tối đa\s*\S+/i, "").replace(/(?:đơn\s*)?từ\s*[\d.,]+\S*/i, "").replace(/\s+/g, " ").trim();
  return { value, unit: pct.length > 1 ? "Giảm đến" : "Giảm", cond: cond ? cond.charAt(0).toUpperCase() + cond.slice(1) : null, rest };
}

function groupOf(text: string): string {
  return TAGS.find(([re]) => re.test(text))?.[1] ?? "Toàn sàn";
}

export function toTickets(p: VoucherPost): Ticket[] {
  const c = toCard(p);
  const base = { at: c.at, photo: c.photo };
  if (c.primary || !c.sections.length) {
    const t = terms(c.title);
    const group = c.badge?.big === "Deal" ? "Deal" : groupOf([c.title, ...c.intro].join(" "));
    const list = c.sections.find((s) => s.href)?.href ?? null;
    return [{ ...base, key: c.id, group, stub: group, value: c.badge?.big === "Deal" ? null : t.value, unit: t.unit,
      cond: t.cond, note: c.title, list, deal: c.badge?.big === "Deal",
      cta: c.primary ? { url: c.primary.url, label: c.badge?.big === "Deal" ? "Xem món" : "Lưu mã" } : null }];
  }
  const out: Ticket[] = [];
  c.sections.forEach((s, i) => {
    const group = groupOf(s.title);
    const rows = s.bullets.length ? s.bullets : [{ t: s.title, href: s.href }];
    rows.forEach((b, j) => {
      const url = b.href ?? s.href;
      if (!url) return;
      const t = terms(b.t);
      out.push({ ...base, key: `${c.id}-${i}-${j}`, group, stub: s.title, value: t.value, unit: t.unit, cond: t.cond,
        note: b.t === s.title ? null : b.t, list: null, deal: false, cta: { url, label: "Lưu mã" } });
    });
  });
  return out;
}
