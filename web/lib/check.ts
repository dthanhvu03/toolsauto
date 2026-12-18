// Đọc link khách dán ở /kiem-tra (giống app.js của site Python, PLAN-207/219).
// Mã mở bot lấy theo cashback_bot/start_links.py: DEAL "w_{shop}_{item}", TIKTOK "tt_{product}", SHORT "l_{host}_{code}".
// Đổi mã bên Python thì đổi cả ở đây.

export type Parsed =
  | { kind: "empty" } | { kind: "bad" }
  | { kind: "shopee"; shop: number; item: number }
  | { kind: "tiktok"; id: string }
  | { kind: "short"; url: string; host?: string; code?: string };

const SHORT_HOSTS: Record<string, string> = { "s.shopee.vn": "s", "vn.shp.ee": "v", "vt.tiktok.com": "vt", "vm.tiktok.com": "vm" };

function shortCode(s: string): { host?: string; code?: string } {
  try {
    const u = new URL(/^https?:/i.test(s) ? s : "https://" + s);
    const h = u.hostname.toLowerCase();
    const seg = u.pathname.split("/").filter(Boolean);
    let host = SHORT_HOSTS[h];
    let code = seg.length === 1 ? seg[0] : "";
    if ((h === "www.tiktok.com" || h === "tiktok.com") && seg.length === 2 && seg[0] === "t") { host = "t"; code = seg[1]; }
    return host && code !== "an_redir" && /^[A-Za-z0-9-]{3,40}$/.test(code) ? { host, code } : {};
  } catch { return {}; }
}

export function parseLink(raw: string): Parsed {
  const text = raw.slice(0, 2000);
  const s = (text.match(/https?:\/\/\S+/i) ?? [text.trim()])[0];
  if (!s) return { kind: "empty" };
  let m = s.match(/-i\.(\d{1,12})\.(\d{1,15})/) ?? s.match(/shopee\.vn\/product\/(\d{1,12})\/(\d{1,15})/i)
    ?? s.match(/shopee\.vn\/[^/?#\s]+\/(\d{1,12})\/(\d{1,15})/i);
  if (m && /shopee\.vn/i.test(s)) return { kind: "shopee", shop: Number(m[1]), item: Number(m[2]) };
  if (/tiktok\.com/i.test(s) && (m = s.match(/\/(?:product|pdp)\/(?:[^?#\s]*\/)?(\d{10,25})/i) ?? s.match(/[?&]product_id=(\d{10,25})/i)))
    return { kind: "tiktok", id: m[1] };
  if (/(shopee\.vn|shp\.ee|tiktok\.com)/i.test(s)) return { kind: "short", url: s, ...shortCode(s) };
  return { kind: "bad" };
}

const start = (bot: string, code: string) => (bot ? `${bot}?start=${code}` : "");
export const botDeal = (bot: string, shop: number, item: number) => start(bot, `w_${shop}_${item}`);
export const botTikTok = (bot: string, id: string) => start(bot, `tt_${id}`);
export const botShort = (bot: string, host: string, code: string) => start(bot, `l_${host}_${code}`);
