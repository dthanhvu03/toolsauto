"use client";
// PLAN-244: một mã giảm giá. Bản thường (danh sách) và bản nổi bật (màn hình đầu /ma-giam-gia, trang tìm kiếm).
// Tự ghi `voucher_view` khi thẻ thật sự lọt vào màn hình (≥60% thẻ, đủ 1 giây), mỗi mã một lần cho mỗi lần tải trang.
import { useEffect, useRef, useState } from "react";
import type { Ticket } from "@/lib/vouchers";
import { tagOf } from "@/lib/vouchers";
import { track } from "@/lib/track";
import { CopyCode } from "./CopyCode";
import { Icon } from "./Icon";

const FRESH_MIN = 30;
const LINK = { target: "_blank", rel: "nofollow sponsored noopener" } as const;
const FILLER = /mã|giảm|đến|\d+\s?%|\d+\s?k\b|tối đa\s*\S+|(đơn\s*)?từ\s*[\d.,]+\S*|\d{1,2}h\b|[\s:,.!-]/gi;
const OPENED = "md_ma_da_mo";
export const SAVED_EVENT = "md:luu-ma";
const seen = new Set<string>();

function ago(at: string, now: number): string {
  const min = Math.max(0, Math.round((now - Date.parse(at)) / 60000));
  if (min < 1) return "Vừa đăng";
  if (min < 60) return `Đăng ${min} phút trước`;
  return `Đăng ${Math.floor(min / 60)} giờ trước`;
}

function useSeen(t: Ticket) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (!ref.current || seen.has(t.key)) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const io = new IntersectionObserver(([e]) => {
      clearTimeout(timer);
      if (e.isIntersecting) timer = setTimeout(() => {
        io.disconnect();
        if (!seen.has(t.key)) { seen.add(t.key); track("voucher_view", tagOf(t)); }
      }, 1000);
    }, { threshold: 0.6 });
    io.observe(ref.current);
    return () => { clearTimeout(timer); io.disconnect(); };
  }, [t.key]); // eslint-disable-line react-hooks/exhaustive-deps
  return ref;
}

/** Mã đã bấm lưu trong phiên này: khách từ Shopee quay lại vẫn thấy (trình duyệt trong app hay tải lại trang). */
function useOpened(key: string): [boolean, () => void] {
  const [on, setOn] = useState(false);
  const read = (): string[] => { try { return JSON.parse(sessionStorage.getItem(OPENED) || "[]"); } catch { return []; } };
  useEffect(() => setOn(read().includes(key)), [key]);
  return [on, () => {
    try { sessionStorage.setItem(OPENED, JSON.stringify([...new Set([...read(), key])].slice(-60))); } catch { /* chế độ riêng tư */ }
    setOn(true);
    window.dispatchEvent(new Event(SAVED_EVENT));
  }];
}

export function VoucherCard({ t, now, top, lead }: { t: Ticket; now: number; top?: boolean; lead?: boolean }) {
  const ref = useSeen(t);
  const [opened, open] = useOpened(t.key);
  const fresh = now - Date.parse(t.at) < FRESH_MIN * 60000;
  const note = t.note && t.note.replace(FILLER, "").length >= 4 ? t.note : null;
  const tag = t.deal || t.code ? undefined : JSON.stringify(tagOf(t));
  const label = t.cta && opened && tag ? "Mở lại mã" : top && !lead ? t.cta?.label.replace(" trên Shopee", "") : t.cta?.label;
  const button = t.cta ? <a className={`vt-btn${opened && tag ? " done" : ""}${t.code ? " alt" : ""}`} href={t.cta.url} {...LINK} data-voucher={tag}
    data-dest={t.deal ? "product" : "voucher"} onClick={open} onAuxClick={open}>{opened && tag ? <Icon name="check" size={16} /> : null}{label}</a> : null;
  const value = t.value ? <p className="vt-val">{t.unit} <b>{t.value}</b></p> : null;
  const time = <p className="vt-time"><Icon name="flash" size={13} />{t.when ? `${t.when} · ` : ""}{ago(t.at, now)}</p>;

  if (top) return (
    <li ref={ref} className={`vtop${lead ? " lead" : ""}`}>
      {fresh ? <span className="vt-new">Mới</span> : null}
      <div className="vtop-text">
        {value}
        <p className="vt-cond">{t.cond ?? "Điều kiện xem trên Shopee"}</p>
        <p className="vt-time">{t.group} · {t.when ? `${t.when} · ` : ""}{ago(t.at, now)}</p>
      </div>
      {t.code ? <CopyCode code={t.code} tag={tagOf(t)} /> : button}
    </li>
  );
  return (
    <li ref={ref} className={`vt${t.deal ? " deal" : ""}`}>
      {fresh ? <span className="vt-new">Mới</span> : null}
      <div className="vt-stub">
        <span className="vt-logo">{t.photo ? <img src={t.photo} alt="" width={56} height={56} loading="lazy" decoding="async" />
          : <Icon name={t.deal ? "bag" : "tag"} size={24} />}</span>
        <strong>{t.stub}</strong>
        {t.list ? <a href={t.list} {...LINK}>List áp dụng</a> : null}
      </div>
      <div className="vt-main">
        {value}
        {t.cond ? <p className="vt-cond">{t.cond}</p> : null}
        {note ? <p className={t.value ? "vt-note" : "vt-title"}>{note}</p> : null}
        {t.code ? <p className="vt-note">Chỉ áp cho món trong danh sách của mã. Chép mã, dán ở bước thanh toán.</p> : null}
        {time}
        {t.code ? <CopyCode code={t.code} tag={tagOf(t)} /> : null}
        {button}
      </div>
    </li>
  );
}

/** Hàng mã nổi bật: thẻ đầu to có nút rộng, các thẻ sau gọn một hàng để cả ba lọt màn hình đầu. */
export function VoucherTop({ tickets, now }: { tickets: Ticket[]; now: number }) {
  return <ol className="vtops">{tickets.map((t, i) => <VoucherCard key={t.key} t={t} now={now} top lead={!i} />)}</ol>;
}
