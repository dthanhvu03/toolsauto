"use client";
// PLAN-240: danh sách vé voucher kiểu «Voucher hôm nay»: thanh lọc theo loại, mỗi mã một vé (cuống trái + phần mã).
import { useEffect, useMemo, useRef, useState } from "react";
import type { Ticket } from "@/lib/vouchers";
import { Icon } from "./Icon";

const PAGE = 10;
const FRESH_MIN = 30;
const LINK = { target: "_blank", rel: "nofollow sponsored noopener" } as const;
const FILLER = /mã|giảm|đến|\d+\s?%|\d+\s?k\b|tối đa\s*\S+|(đơn\s*)?từ\s*[\d.,]+\S*|[\s:,.!-]/gi;

function ago(at: string, now: number): string {
  const min = Math.max(0, Math.round((now - Date.parse(at)) / 60000));
  if (min < 1) return "Vừa đăng";
  if (min < 60) return `Đăng ${min} phút trước`;
  return `Đăng ${Math.floor(min / 60)} giờ trước`;
}

function Vticket({ t, now }: { t: Ticket; now: number }) {
  const fresh = now - Date.parse(t.at) < FRESH_MIN * 60000;
  const note = t.note && t.note.replace(FILLER, "").length >= 4 ? t.note : null;
  return (
    <li className={`vt${t.deal ? " deal" : ""}`}>
      {fresh ? <span className="vt-new">Mới</span> : null}
      <div className="vt-stub">
        <span className="vt-logo">{t.photo ? <img src={t.photo} alt="" width={56} height={56} loading="lazy" decoding="async" />
          : <Icon name={t.deal ? "bag" : "tag"} size={24} />}</span>
        <strong>{t.stub}</strong>
        {t.list ? <a href={t.list} {...LINK}>List áp dụng</a> : null}
      </div>
      <div className="vt-main">
        {t.value ? <p className="vt-val">{t.unit} <b>{t.value}</b></p> : null}
        {t.cond ? <p className="vt-cond">{t.cond}</p> : null}
        {note ? <p className={t.value ? "vt-note" : "vt-title"}>{note}</p> : null}
        <p className="vt-time"><Icon name="flash" size={13} />{ago(t.at, now)}</p>
        <div className="vt-foot">
          <span className="vt-hash">{t.deal ? "#Deal_rẻ" : t.group === "Toàn sàn" ? "#Toàn_sàn" : "#Lưu_mã"}</span>
          {t.cta ? <a className="vt-btn" href={t.cta.url} {...LINK}>{t.cta.label}</a> : null}
        </div>
      </div>
    </li>
  );
}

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

export function VoucherList({ tickets, now }: { tickets: Ticket[]; now: number }) {
  const [pick, setPick] = useState("Tất cả");
  const [shown, setShown] = useState(PAGE);
  const [fresh, closeFresh] = useNewTicket(tickets);
  const groups = useMemo(() => {
    const count = new Map<string, number>();
    for (const t of tickets) count.set(t.group, (count.get(t.group) ?? 0) + 1);
    return ["Tất cả", ...[...count.entries()].sort((a, b) => b[1] - a[1]).map(([g]) => g)];
  }, [tickets]);
  const list = pick === "Tất cả" ? tickets : tickets.filter((t) => t.group === pick);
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
      <div className="vchips" role="tablist" aria-label="Lọc loại mã">
        {groups.map((g) => (
          <button key={g} type="button" role="tab" aria-selected={g === pick} className={g === pick ? "on" : ""}
            onClick={() => { setPick(g); setShown(PAGE); }}>{g}</button>
        ))}
      </div>
      <ol className="vts">{list.slice(0, shown).map((t) => <Vticket key={t.key} t={t} now={now} />)}</ol>
      {list.length > shown ? (
        <button type="button" className="vmore" onClick={() => setShown((n) => n + PAGE)}>Xem thêm {list.length - shown} mã</button>
      ) : null}
    </>
  );
}
