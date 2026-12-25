import { Check, X, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Icon } from "./Icon";

export function Band({ eyebrow, title, lead }: { eyebrow: string; title: string; lead: string }) {
  return (
    <section className="band"><div className="wrap band-row">
      <span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{lead}</p>
    </div></section>
  );
}

/** `no`: danh sách những điều không được / không có, dùng dấu chéo thay dấu tích. */
export function Rules({ title, rows, icon: I, no = false }: { title: string; rows: ReactNode[]; icon?: LucideIcon; no?: boolean }) {
  const Mark = no ? X : Check;
  return (
    <section className={`panel rules${no ? " no" : ""}`}><h2>{I ? <span className="td-ic"><I size={20} aria-hidden="true" /></span> : null}{title}</h2>
      <ul className="ticks">{rows.map((r, i) => <li key={i}><Mark size={17} aria-hidden="true" /><span>{r}</span></li>)}</ul>
    </section>
  );
}

/** Các bước. Có `icons` thì vẽ thành dòng chảy: điện thoại dọc, máy tính ngang. */
export function Steps({ title, rows, icons }: { title?: string; rows: [string, string][]; icons?: LucideIcon[] }) {
  return (
    <section className={`how${icons ? " flow" : ""}`}>
      {title ? <div><h2>{title}</h2></div> : null}
      <ol>{rows.map(([b, p], i) => {
        const I = icons?.[i];
        return <li key={i}>{I ? <i className="flow-ic"><I size={22} aria-hidden="true" /><em>{i + 1}</em></i> : <b>{i + 1}</b>}<strong>{b}</strong><span>{p}</span></li>;
      })}</ol>
    </section>
  );
}

/** Số liệu lớn. */
export function Facts({ rows }: { rows: [string, string][] }) {
  return <dl className="facts">{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

export function BotButton({ href, label }: { href: string; label: string }) {
  return href ? <a className="btn main big inline" href={href} target="_blank" rel="noopener"><Icon name="send" size={18} />{label}</a> : null;
}
