import Link from "next/link";
import type { Category } from "@/lib/api";

// Nhóm là link thật (/danh-muc/<nhom>): Google đọc được từng trang nhóm, khách bấm như trước.
export function CategoryChips({ categories, total, current }: { categories: Category[]; total: number; current?: string }) {
  return (
    <nav className="chips" aria-label="Nhóm món">
      <Link href="/" aria-current={!current ? "page" : undefined}>Tất cả <small>{total}</small></Link>
      {categories.map((c) => (
        <Link key={c.key} href={`/danh-muc/${c.slug}`} aria-current={current === c.slug ? "page" : undefined}>
          {c.label} <small>{c.count}</small></Link>
      ))}
    </nav>
  );
}
