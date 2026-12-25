"use client";
// Điều khoản dạng tài liệu (Ark UI Accordion + Toc). Máy tính: mở sẵn mọi mục, mục lục bên phải chạy theo chỗ đang đọc.
// Điện thoại: danh sách mục gập, mở từng mục.
import { Accordion } from "@ark-ui/react/accordion";
import { Toc } from "@ark-ui/react/toc";
import { Ban, Calculator, ChevronDown, FileText, Handshake, LifeBuoy, Medal, ScrollText, ShieldCheck, Wallet, type LucideIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Block } from "@/lib/terms";

export type Section = { key: string; label: string; html: string; blocks: Block[] | null };
const ICONS: Record<string, LucideIcon> = { chung: ScrollText, ghi_nhan: Calculator, khong_hop_le: Ban, hang: Medal, moi_ban: Handshake, vi: Wallet, du_lieu: ShieldCheck, ho_tro: LifeBuoy };

const Html = ({ as: Tag, html }: { as: "h3" | "p" | "li" | "div"; html: string }) => <Tag dangerouslySetInnerHTML={{ __html: html }} />;

function Body({ s }: { s: Section }) {
  if (!s.blocks) return <div className="td-raw" dangerouslySetInnerHTML={{ __html: s.html }} />;
  return s.blocks.map((b, i) => ("html" in b ? <Html key={i} as={b.kind === "h" ? "h3" : "p"} html={b.html} />
    : b.kind === "ol" ? <ol key={i} className="td-flow">{b.items.map((t, n) => <Html key={n} as="li" html={t} />)}</ol>
    : <ul key={i}>{b.items.map((t, n) => <Html key={n} as="li" html={t} />)}</ul>));
}

export function TermsDoc({ sections }: { sections: Section[] }) {
  const keys = useMemo(() => sections.map((s) => s.key), [sections]);
  const toc = useMemo(() => keys.map((value) => ({ value, depth: 2 })), [keys]);
  const [open, setOpen] = useState<string[]>(keys.slice(0, 1)), [ready, setReady] = useState(false);
  const all = open.length === keys.length;

  useEffect(() => {
    const wide = matchMedia("(min-width:1000px)").matches, asked = decodeURIComponent(location.hash.slice(1));
    if (wide) setOpen(keys); else if (keys.includes(asked)) setOpen([asked]);
    setReady(true);
    if (!keys.includes(asked)) return;
    const t = setTimeout(() => document.getElementById(asked)?.scrollIntoView({ behavior: "smooth" }), 320); // chờ mục mở hết chiều cao
    return () => clearTimeout(t);
  }, [keys]);

  return (
    <Toc.Root className="td" items={toc} multiple={false} rootMargin="-130px 0px -55% 0px">
      <Accordion.Root className="td-doc" multiple value={open} onValueChange={(d) => setOpen(d.value)} data-ready={ready || undefined}>
        <div className="td-bar"><span>{sections.length} mục</span>
          <button type="button" onClick={() => setOpen(all ? [] : keys)}>{all ? "Thu gọn tất cả" : "Mở tất cả"}</button></div>
        {sections.map((s) => {
          const I = ICONS[s.key] ?? FileText;
          return (
            <Accordion.Item key={s.key} value={s.key} className="td-sec">
              <h2 id={s.key}><Accordion.ItemTrigger className="td-head"><span className="td-ic"><I size={20} aria-hidden="true" /></span><span>{s.label}</span>
                <Accordion.ItemIndicator className="fold-go"><ChevronDown size={20} /></Accordion.ItemIndicator></Accordion.ItemTrigger></h2>
              <Accordion.ItemContent className="fold-wrap"><div className="td-body"><Body s={s} /></div></Accordion.ItemContent>
            </Accordion.Item>
          );
        })}
      </Accordion.Root>
      <Toc.Nav className="td-toc"><Toc.Title className="td-toc-t">Trong trang này</Toc.Title>
        <Toc.List className="td-toc-l"><Toc.Indicator className="td-toc-i" />
          {sections.map((s, i) => <Toc.Item key={s.key} item={toc[i]}><Toc.Link href={`#${s.key}`} onClick={() => setOpen((o) => (o.includes(s.key) ? o : [...o, s.key]))}>{s.label}</Toc.Link></Toc.Item>)}
        </Toc.List></Toc.Nav>
    </Toc.Root>
  );
}
