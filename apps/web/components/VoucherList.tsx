"use client";
// Khu mã giảm giá: mỗi loại mã một kệ, mỗi mã một dòng. «Tất cả» chỉ hiện vài mã đầu mỗi kệ, bấm tên loại để xem đủ.
import { useEffect, useRef, useState } from "react";
import { Tabs } from "@ark-ui/react/tabs";
import type { Shelf, Ticket } from "@/lib/vouchers";
import { VoucherRow } from "./VoucherCard";

const ALL = "tat-ca";
const FEW = 6; // điện thoại chỉ hiện 3 dòng đầu (CSS), máy tính xếp hai cột nên hiện 6
const FEW_PHONE = 3;
const PAGE = 20;

function toastText(t: Ticket): string {
  const main = t.value ? `${t.unit} ${t.value}` : t.note;
  if (!main) return t.stub;
  return main.toLowerCase().includes(t.stub.toLowerCase()) ? main : `${t.stub} · ${main}`;
}

// Trang đang mở mà có mã mới (LiveRefresh tải về) thì trượt xuống một thông báo nổi ở đầu màn hình, tự ẩn sau 8 giây.
function useNewTicket(tickets: Ticket[]): [Ticket | null, () => void] {
  const seen = useRef<Set<string> | null>(null);
  const [fresh, setFresh] = useState<Ticket | null>(null);
  useEffect(() => {
    if (!seen.current) { seen.current = new Set(tickets.map((t) => t.key)); return; }
    const added = tickets.filter((t) => !seen.current!.has(t.key));
    added.forEach((t) => seen.current!.add(t.key));
    if (!added.length) return;
    setFresh(added[0]);
    const timer = setTimeout(() => setFresh(null), 8000);
    return () => clearTimeout(timer);
  }, [tickets]);
  return [fresh, () => setFresh(null)];
}

export function VoucherList({ tickets, shelves, now }: { tickets: Ticket[]; shelves: Shelf[]; now: number }) {
  const [tab, setTab] = useState(ALL);
  const [shown, setShown] = useState(PAGE);
  const [fresh, closeFresh] = useNewTicket(tickets);
  const top = () => document.getElementById("ma-moi")?.scrollIntoView({ behavior: "smooth" });
  const go = (id: string) => { setTab(id); setShown(PAGE); };
  // Loại đang xem hết mã sau một lần tự tải lại thì về «Tất cả».
  const open = shelves.some((s) => s.id === tab) ? tab : ALL;
  const rows = (s: Shelf, limit: number) => (
    <ol className="vrs">{s.rows.slice(0, limit).map((t) => <VoucherRow key={t.key} t={t} now={now} name={s.id === "shop" || s.id === "deal" ? t.note : s.id === "nganh" ? t.group : null} />)}</ol>
  );
  return (
    <>
      {fresh ? (
        <div className="vtoast" role="status">
          <span className="vtoast-ic" aria-hidden>🎟</span>
          <button type="button" className="vtoast-body" onClick={() => { go(ALL); closeFresh(); top(); }}>
            <strong>Mã mới vừa về</strong>
            <span>{toastText(fresh)}</span>
          </button>
          <button type="button" className="vtoast-x" aria-label="Đóng" onClick={closeFresh}>×</button>
        </div>
      ) : null}
      <Tabs.Root value={open} onValueChange={(e) => go(e.value)} lazyMount unmountOnExit className="vtabs">
        <Tabs.List className="vchips" aria-label="Loại mã">
          <Tabs.Trigger value={ALL}>Tất cả</Tabs.Trigger>
          {shelves.map((s) => <Tabs.Trigger key={s.id} value={s.id}>{s.title} <small>{s.rows.length}</small></Tabs.Trigger>)}
        </Tabs.List>
        <Tabs.Content value={ALL} className="vshelves all">
          {shelves.map((s) => (
            <section key={s.id} className="vshelf" aria-labelledby={`vs-${s.id}`}>
              <div className="vshelf-head"><h3 id={`vs-${s.id}`}>{s.title}</h3><p>{s.hint}</p></div>
              {rows(s, FEW)}
              {s.rows.length > FEW_PHONE ? <button type="button" className={`vmore${s.rows.length > FEW ? "" : " phone"}`} onClick={() => { go(s.id); top(); }}>Xem cả {s.rows.length} mục {s.title.toLowerCase()}</button> : null}
            </section>
          ))}
        </Tabs.Content>
        {shelves.map((s) => (
          <Tabs.Content key={s.id} value={s.id} className="vshelves">
            <section className="vshelf" aria-label={s.title}>
              <div className="vshelf-head"><p>{s.hint}</p></div>
              {rows(s, shown)}
              {s.rows.length > shown ? <button type="button" className="vmore" onClick={() => setShown((n) => n + PAGE)}>Xem thêm {s.rows.length - shown}</button> : null}
            </section>
          </Tabs.Content>
        ))}
      </Tabs.Root>
    </>
  );
}
