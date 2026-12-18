import { Icon } from "./Icon";

export function Band({ eyebrow, title, lead }: { eyebrow: string; title: string; lead: string }) {
  return (
    <section className="band"><div className="wrap band-row">
      <span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{lead}</p>
    </div></section>
  );
}

export function Rules({ title, rows }: { title: string; rows: React.ReactNode[] }) {
  return (
    <section className="panel"><h2>{title}</h2>
      <ul className="ticks">{rows.map((r, i) => <li key={i}><Icon name="check" size={17} /><span>{r}</span></li>)}</ul>
    </section>
  );
}

export function Steps({ title, rows }: { title?: string; rows: [string, string][] }) {
  return (
    <section className="how">
      {title ? <div><h2>{title}</h2></div> : null}
      <ol>{rows.map(([b, p], i) => <li key={i}><b>{i + 1}</b><strong>{b}</strong><span>{p}</span></li>)}</ol>
    </section>
  );
}

export function BotButton({ href, label }: { href: string; label: string }) {
  return href ? <a className="btn main big inline" href={href} target="_blank" rel="noopener"><Icon name="send" size={18} />{label}</a> : null;
}
