// Dải món giảm sâu: khách thấy hàng ngay dưới ô tìm. Điện thoại vuốt ngang, máy tính một hàng lưới.
import type { Deal } from "@/lib/api";
import { DealCard } from "./DealCard";

/** Món đang thấp hơn giá thường nhiều nhất (đã soát giá), mỗi nhóm hàng tối đa hai món cho đỡ trùng. */
export function deepest(deals: Deal[], limit = 12): Deal[] {
  const used = new Map<string, number>();
  return deals.filter((d) => d.drop > 0 && d.thumb).sort((a, b) => b.drop - a.drop).filter((d) => {
    const n = used.get(d.group) ?? 0;
    used.set(d.group, n + 1);
    return n < 2;
  }).slice(0, limit);
}

export function DealStrip({ title, note, deals, href, more }: { title: string; note?: string; deals: Deal[]; href?: string; more?: string }) {
  if (deals.length < 3) return null;
  return (
    <section className="block">
      <div className="block-head"><h2>{title}</h2>{note ? <span className="strip-note">{note}</span> : null}{href ? <a className="more" href={href}>{more}</a> : null}</div>
      <div className="strip">{deals.map((d, i) => <DealCard key={d.id} deal={d} eager={i < 3} />)}</div>
    </section>
  );
}
