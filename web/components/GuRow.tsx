"use client";
// PLAN-245: nhớ gu trên máy khách (không gửi máy chủ) + hàng gu ở trang chủ: đã chọn thì «Hợp gu bạn», chưa thì gợi ý gu.
import Link from "next/link";
import { useEffect, useState } from "react";
import { guBySlug } from "@/lib/gu-list";

const KEY = "md_gu";
const START = ["banh-beo", "sexy", "vintage", "street", "nang-tho", "lich-lam", "goc-ban", "an-vat"];

export function GuRemember({ gus }: { gus: string[] }) {
  const key = gus.join(",");
  useEffect(() => { if (key) try { localStorage.setItem(KEY, key); } catch { /* chế độ riêng tư */ } }, [key]);
  return null;
}

export function GuRow() {
  const [mine, setMine] = useState<string[]>([]);
  useEffect(() => { try { setMine((localStorage.getItem(KEY) ?? "").split(",").filter(guBySlug)); } catch { /* bỏ qua */ } }, []);
  const href = mine.length === 1 ? `/danh-muc/gu/${mine[0]}` : `/danh-muc/gu?chon=${mine.join(",")}`;
  return (
    <section className="block" aria-labelledby="gu-h">
      <div className="block-head"><h2 id="gu-h">{mine.length ? "Hợp gu bạn" : "Bạn thuộc gu nào?"}</h2><Link href="/danh-muc/gu" className="more">{mine.length ? "Đổi gu" : "Xem hết gu"}</Link></div>
      {mine.length ? <Link className="btn main big" href={href} prefetch={false}>Xem món gu {mine.map((g) => guBySlug(g)!.label).join(" + ")}</Link> : null}
      <ul className="gu-mini">{START.filter((g) => !mine.includes(g)).map((g) => (
        <li key={g}><Link href={`/danh-muc/gu/${g}`} prefetch={false} data-gu={g}>{guBySlug(g)!.label}</Link></li>))}</ul>
    </section>
  );
}
