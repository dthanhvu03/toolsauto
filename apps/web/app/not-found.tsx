import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Không có trang này", robots: { index: false } };

export default function NotFound() {
  return (
    <main className="wrap page">
      <section className="how"><div><h2>Không có trang này</h2><p>Món có thể đã ngừng bán hoặc đổi tên.</p></div>
        <ol><li><Link href="/">Về deal hôm nay</Link></li><li><Link href="/ai-store">Xem AI Store</Link></li></ol></section>
    </main>
  );
}
