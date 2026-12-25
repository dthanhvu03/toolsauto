// Tìm món AI Store: theo đường dẫn cũ / thiếu hậu tố (proxy.ts) và theo từ khoá (/ai-store?q=).
import type { AiItem } from "./api";

type Row = Pick<AiItem, "id" | "slug" | "name">;
export const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toLowerCase();
const tidy = (s: string) => plain(s).replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
const only = <T>(rows: T[]) => (rows.length === 1 ? rows[0] : null);

/**
 * Địa chỉ đang có của món ứng với `slug`: cùng mã số ở đuôi (món đổi tên) → trùng tên, thiếu mã số → phần đầu chỉ khớp đúng một món
 * («meitu-svip-7-ngay» → «meitu-svip-7-ngay-fw-68»). null: không món nào, hoặc nhiều món cùng khớp.
 */
export function canonicalSlug(slug: string, items: Row[]): string | null {
  const s = tidy(slug);
  if (!s) return null;
  const id = Number(/(?:^|-)(\d+)$/.exec(s)?.[1] ?? NaN);
  const hit = items.find((i) => i.slug === s) ?? items.find((i) => i.id === id)
    ?? only(items.filter((i) => i.slug === `${s}-${i.id}`)) ?? only(items.filter((i) => i.slug.startsWith(`${s}-`)));
  return hit?.slug ?? null;
}

/** «noi-bia-dat-999» → «noi bia dat»: bỏ mã số ở đuôi khi phần còn lại đủ để tìm. */
export function slugWords(slug: string): string {
  const words = tidy(slug).split("-").filter(Boolean);
  if (words.length > 2 && /^\d+$/.test(words.at(-1)!)) words.pop();
  return words.join(" ").slice(0, 80).trim();
}

/** `exact`: món có đủ mọi từ; không có thì trả món khớp nhiều từ nhất. */
export function searchAi<T extends Row>(q: string, items: T[]): { items: T[]; exact: boolean } {
  const words = [...new Set(tidy(q).split("-").filter(Boolean))];
  if (!words.length) return { items: [], exact: false };
  const scored = items.map((item) => {
    const own = tidy(item.name).split("-");
    return { item, all: words.filter((w) => own.some((o) => o.startsWith(w))).length,
      strong: words.filter((w) => w.length > 2 && !/^\d/.test(w) && own.some((o) => o === w || (w.length > 3 && o.startsWith(w)))).length };
  });
  const full = scored.filter((r) => r.all === words.length);
  if (full.length) return { items: full.map((r) => r.item), exact: true };
  return { items: scored.filter((r) => r.strong).sort((a, b) => b.strong - a.strong || b.all - a.all).slice(0, 12).map((r) => r.item), exact: false };
}
