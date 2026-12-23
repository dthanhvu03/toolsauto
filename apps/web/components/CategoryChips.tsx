import Link from "next/link";
import type { Category } from "@/lib/api";

// Nhóm là link thật (/danh-muc/<nhom>): Google đọc được từng trang nhóm, khách bấm như trước.
// Trang chủ (khu Deal hôm nay): chỉ nhóm có deal, số = deal. Trang ngành (`withTop`, PLAN-241): mọi nhóm,
// số = món trên trang ngành (deal đang giảm + món đánh giá cao).
export function CategoryChips({ categories, total, current, withTop = false }:
  { categories: Category[]; total: number; current?: string; withTop?: boolean }) {
  const shown = withTop ? categories : categories.filter((c) => c.count > 0);
  return (
    <nav className="chips" aria-label="Nhóm món">
      <Link href="/" aria-current={!current ? "page" : undefined}>Tất cả <small>{total}</small></Link>
      {shown.map((c) => (
        <Link key={c.key} href={`/danh-muc/${c.slug}`} aria-current={current === c.slug ? "page" : undefined}>
          {c.label} <small>{withTop ? c.count + (c.top ?? 0) : c.count}</small></Link>
      ))}
    </nav>
  );
}
