"use client";
// PLAN-244: một mã giảm giá. Bản dòng gọn (khu mã /ma-giam-gia) và bản nổi bật (mã tốt nhất, trang tìm kiếm).
// Tự ghi `voucher_view` khi thẻ thật sự lọt vào màn hình (≥60% thẻ, đủ 1 giây), mỗi mã một lần cho mỗi lần tải trang.
import { useEffect, useRef, useState } from "react";
import type { Ticket } from "@/lib/vouchers";
import { IN_LIST, tagOf } from "@/lib/vouchers";
import { track } from "@/lib/track";
import { CopyCode } from "./CopyCode";
import { Icon } from "./Icon";

const FRESH_MIN = 30;
const LINK = { target: "_blank", rel: "nofollow sponsored noopener" } as const;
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

function useAction(t: Ticket, label: string | undefined, className: string) {
  const [opened, open] = useOpened(t.key);
  const tag = t.deal || t.code ? undefined : JSON.stringify(tagOf(t));
  const done = opened && !!tag;
  return t.cta ? <a className={`${className}${done ? " done" : ""}`} href={t.cta.url} {...LINK} data-voucher={tag}
    data-dest={t.deal ? "product" : "voucher"} onClick={open} onAuxClick={open}>{done ? <Icon name="check" size={16} /> : null}{done ? "Mở lại" : label}</a> : null;
}

const isFresh = (t: Ticket, now: number) => now - Date.parse(t.at) < FRESH_MIN * 60000;

/** Một dòng trong khu mã: mức giảm · điều kiện · nút. `name`: tên cần hiện trước điều kiện (tên shop / món, tên ngành). */
export function VoucherRow({ t, now, name }: { t: Ticket; now: number; name?: string | null }) {
  const ref = useSeen(t);
  const button = useAction(t, t.deal ? "Xem" : "Lưu", "vr-btn");
  const price = t.deal ? /(\d[\d.,]*)k(?![\p{L}\d])/iu.exec(t.note ?? "")?.[1] : undefined;
  const inList = t.cond?.includes(IN_LIST);
  const cond = t.cond?.replace(IN_LIST, "").replace(/ · $/, "") || null;
  const title = t.code ?? name ?? (t.value ? cond : t.note) ?? "Điều kiện xem trên Shopee";
  const list = t.code ? t.list ?? t.cta?.url : t.list;
  const more = [t.code || name ? cond : t.value && t.group !== "Toàn sàn" ? t.group : "", inList ? "chỉ món trong danh sách" : "", t.when, ago(t.at, now).replace("Đăng ", "")].filter(Boolean).join(" · ");
  return (
    <li ref={ref} className={`vr${t.deal ? " deal" : ""}`}>
      <div className="vr-val">{t.value || price ? <><small>{t.deal ? "Giá" : t.unit}</small><b>{t.value ?? `${price}K`}</b></>
        : <Icon name={t.deal ? "bag" : "tag"} size={22} />}</div>
      <div className="vr-txt">
        <strong>{title}{isFresh(t, now) ? <i>Mới</i> : null}</strong>
        <span>{more}</span>
        {list ? <a href={list} {...LINK} data-dest="voucher">Xem món áp dụng</a> : null}
      </div>
      {t.code ? <CopyCode code={t.code} tag={tagOf(t)} /> : button}
    </li>
  );
}

function VoucherCard({ t, now, lead }: { t: Ticket; now: number; lead?: boolean }) {
  const ref = useSeen(t);
  const button = useAction(t, lead ? t.cta?.label : t.cta?.label.replace(" trên Shopee", ""), "vt-btn");
  return (
    <li ref={ref} className={`vtop${lead ? " lead" : ""}`}>
      {isFresh(t, now) ? <span className="vt-new">Mới</span> : null}
      <div className="vtop-text">
        {t.value ? <p className="vt-val">{t.unit} <b>{t.value}</b></p> : null}
        <p className="vt-cond">{t.cond ?? "Điều kiện xem trên Shopee"}</p>
        <p className="vt-time">{t.group} · {t.when ? `${t.when} · ` : ""}{ago(t.at, now)}</p>
      </div>
      {t.code ? <CopyCode code={t.code} tag={tagOf(t)} /> : button}
    </li>
  );
}

/** Hàng mã nổi bật: thẻ đầu to có nút rộng, các thẻ sau gọn một hàng để cả ba lọt màn hình đầu. */
export function VoucherTop({ tickets, now }: { tickets: Ticket[]; now: number }) {
  return <ol className="vtops">{tickets.map((t, i) => <VoucherCard key={t.key} t={t} now={now} lead={!i} />)}</ol>;
}
