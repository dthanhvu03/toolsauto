// Văn bản điều khoản viết cho bot (mỗi dòng một ý, gạch đầu dòng «•») → khối có cấu trúc để web dàn trang.
// Chỉ đổi cách trình bày, không đổi chữ (riêng các bước tách dòng thì viết hoa đầu dòng). Dòng nào thẻ HTML không đóng ngay trong dòng thì trả null, trang hiện nguyên văn.
export type Block = { kind: "h" | "p"; html: string } | { kind: "ul" | "ol"; items: string[] };

const closed = (line: string) => (line.match(/<[a-z][^>]*>/gi)?.length ?? 0) === (line.match(/<\/[a-z]+>/gi)?.length ?? 0);

export function blocks(html: string): Block[] | null {
  const out: Block[] = [];
  for (const raw of html.split(/\n|<br\s*\/?>/i)) {
    const line = raw.trim();
    if (!line) continue;
    if (!closed(line)) return null;
    const title = line.match(/^<b>((?:(?!<\/?b>).)+)<\/b>$/);
    if (title) { out.push({ kind: "h", html: title[1] }); continue; }
    if (line.startsWith("• ")) {
      const last = out.at(-1);
      if (last?.kind === "ul") last.items.push(line.slice(2)); else out.push({ kind: "ul", items: [line.slice(2)] });
      continue;
    }
    if (/^1\) .+ → 2\) /.test(line)) { out.push({ kind: "ol", items: line.split(/\s*→\s*/).map((s) => s.replace(/^\d+\)\s*/, "").replace(/^./u, (c) => c.toUpperCase())) }); continue; }
    out.push({ kind: "p", html: line });
  }
  return out;
}

export const minutes = (html: string) => Math.max(1, Math.round(html.replace(/<[^>]+>/g, " ").split(/\s+/).length / 220));
