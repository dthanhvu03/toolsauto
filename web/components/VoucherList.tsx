"use client";
// PLAN-240: danh sách vé voucher kiểu «Voucher hôm nay»: thanh lọc theo loại, mỗi mã một vé (cuống trái + phần mã).
import { useEffect, useMemo, useRef, useState } from "react";
import type { Ticket } from "@/lib/vouchers";
import { VoucherCard } from "./VoucherCard";

const PAGE = 10;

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

/** `top`: mã đã nằm ở hàng nổi bật phía trên, không lặp lại khi đang xem «Tất cả». */
export function VoucherList({ tickets, now, top }: { tickets: Ticket[]; now: number; top: string[] }) {
  const [pick, setPick] = useState("Tất cả");
  const [shown, setShown] = useState(PAGE);
  const [fresh, closeFresh] = useNewTicket(tickets);
  const groups = useMemo(() => {
    const count = new Map<string, number>();
    for (const t of tickets) count.set(t.group, (count.get(t.group) ?? 0) + 1);
    return ["Tất cả", ...[...count.entries()].sort((a, b) => b[1] - a[1]).map(([g]) => g)];
  }, [tickets]);
  const list = pick === "Tất cả" ? tickets.filter((t) => !top.includes(t.key)) : tickets.filter((t) => t.group === pick);
  return (
    <>
      {fresh ? (
        <div className="vtoast" role="status">
          <span className="vtoast-ic" aria-hidden>🎟</span>
          <button type="button" className="vtoast-body" onClick={() => {
            setPick("Tất cả"); closeFresh();
            document.getElementById("ma-moi")?.scrollIntoView({ behavior: "smooth" });
          }}>
            <strong>Mã mới vừa về</strong>
            <span>{toastText(fresh)}</span>
          </button>
          <button type="button" className="vtoast-x" aria-label="Đóng" onClick={closeFresh}>×</button>
        </div>
      ) : null}
      {tickets.length > top.length ? <div className="vchips" role="tablist" aria-label="Lọc loại mã">
        {groups.map((g) => (
          <button key={g} type="button" role="tab" aria-selected={g === pick} className={g === pick ? "on" : ""}
            onClick={() => { setPick(g); setShown(PAGE); }}>{g}</button>
        ))}
      </div> : null}
      <ol className="vts">{list.slice(0, shown).map((t) => <VoucherCard key={t.key} t={t} now={now} />)}</ol>
      {list.length > shown ? (
        <button type="button" className="vmore" onClick={() => setShown((n) => n + PAGE)}>Xem thêm {list.length - shown} mã</button>
      ) : null}
    </>
  );
}
