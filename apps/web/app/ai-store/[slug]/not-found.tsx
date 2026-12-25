import type { Metadata } from "next";
import Link from "next/link";
import { AiSearch } from "@/components/AiSearch";

export const metadata: Metadata = { title: "Không có món này", robots: { index: false } };

export default function AiNotFound() {
  return (
    <main className="wrap page ai-none">
      <div><h1 className="h1">Không có món này</h1><p className="hint">Món đã đổi tên hoặc ngừng bán.</p></div>
      <AiSearch />
      <Link className="btn main inline" href="/ai-store">Xem AI Store</Link>
    </main>
  );
}
