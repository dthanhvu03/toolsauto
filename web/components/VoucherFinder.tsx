"use client";
// PLAN-240: «Tìm voucher cho món cần mua»: ô dán link (sang /kiem-tra, khu voucher) + «Sản phẩm đã tìm» trên máy khách.
import NextForm from "next/form";
import Link from "next/link";
import { useEffect, useState } from "react";
import { readSearched, writeSearched, type Searched } from "@/lib/history";
import { shopeeThumb } from "@/lib/img";
import { Icon } from "./Icon";
import { PasteButton } from "./PasteButton";
import { SubmitPending } from "./SubmitPending";

function ago(at: number): string {
  const min = Math.round((Date.now() - at) / 60000);
  if (min < 1) return "Vừa tìm";
  if (min < 60) return `${min} phút trước`;
  if (min < 1440) return `${Math.floor(min / 60)} giờ trước`;
  return `${Math.floor(min / 1440)} ngày trước`;
}

export function VoucherFinder() {
  const [list, setList] = useState<Searched[]>([]);
  useEffect(() => { setList(readSearched()); }, []);
  const save = (next: Searched[]) => { writeSearched(next); setList(next); };
  const again = (link: string) => `/kiem-tra?link=${encodeURIComponent(link)}#voucher`;
  return (
    <section className="vfind" aria-labelledby="vfind-h">
      <div className="vfind-top">
        <span className="vfind-ic"><Icon name="search" size={22} /></span>
        <h2 id="vfind-h">Tìm voucher cho món cần mua</h2>
      </div>
      <NextForm className="paste light check-form vfind-form" action="/kiem-tra" data-intent="voucher">
        <label><Icon name="link" size={20} /><span className="sr">Link sản phẩm Shopee</span>
          <input name="link" type="text" inputMode="url" autoComplete="off" placeholder="Dán link sản phẩm để tìm voucher" required />
          <PasteButton submit /></label>
        <SubmitPending label="Tìm voucher" />
      </NextForm>
      <p className="fine vfind-tip">Web tìm mã của shop và mã toàn sàn <b>có thể áp dụng</b> cho món, xếp theo số tiền giảm.</p>
      {list.length ? (
        <div className="vfind-hist">
          <div className="vfind-hist-head"><h3>Sản phẩm đã tìm <span>{list.length}</span></h3>
            <button type="button" onClick={() => save([])}>Xoá tất cả</button></div>
          <ul>{list.map((s) => (
            <li key={s.link}>
              {s.image ? <img src={shopeeThumb(s.image)} alt="" width={56} height={56} loading="lazy" referrerPolicy="no-referrer" />
                : <span className="vfind-noimg"><Icon name="bag" size={22} /></span>}
              <div><strong>{s.name}</strong><span>{ago(s.at)}</span></div>
              <button type="button" className="vfind-del" aria-label={`Xoá ${s.name}`} onClick={() => save(list.filter((x) => x.link !== s.link))}>
                <Icon name="close" size={18} /></button>
              <Link className="btn soft vfind-again" href={again(s.link)} prefetch={false}>Tìm voucher mới</Link>
            </li>
          ))}</ul>
        </div>
      ) : null}
    </section>
  );
}
