"use client";
// PLAN-287: 20 món đầu nằm sẵn trong trang; kéo gần tới cuối mới tải phần còn lại (một lần), rồi mở dần 20 món như More.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { InView } from "react-intersection-observer";
import { keepOpened, openedBefore } from "@/lib/nav";
import type { TikTokCardItem } from "@/lib/tiktok";
import { TikTokCard } from "./TikTokCard";

const STEP = 20;
/** Phần đã tải theo nhóm, để quay lại đúng chỗ đang cuộn mà không tải lại. */
const loaded = new Map<string, TikTokCardItem[]>();

async function read(cat: string): Promise<TikTokCardItem[]> {
  const res = await fetch(`/api/tiktok${cat ? `?cat=${encodeURIComponent(cat)}` : ""}`);
  if (!res.ok) throw new Error(String(res.status));
  const { items } = (await res.json()) as { items: TikTokCardItem[] };
  loaded.set(cat, items);
  return items;
}

export function TikTokMore({ children, cat, total, shown }: { children: ReactNode; cat: string; total: number; shown: string[] }) {
  const [all, setAll] = useState<TikTokCardItem[] | null>(() => (openedBefore() ? loaded.get(cat) ?? null : null));
  const [count, setCount] = useState(() => (all ? openedBefore() : 0)); // số món tải thêm đang hiện
  const [state, setState] = useState<"" | "busy" | "failed">("");
  const asking = useRef(false), page = useRef(shown);
  // Danh sách có thể vừa đổi thứ tự: bỏ món đã có trong trang.
  const rest = useMemo(() => { const have = new Set(shown); return all?.filter((i) => !have.has(i.id)) ?? null; }, [all, shown]);

  // Trang vừa lấy lại dữ liệu (Resume): phần đã tải thêm cũng lấy giá mới; hỏng thì giữ bản đang có.
  useEffect(() => {
    if (page.current === shown) return;
    page.current = shown;
    if (all) read(cat).then(setAll, () => undefined);
  }, [shown, all, cat]);

  const open = (n: number) => { keepOpened(n); setCount(n); };
  async function more() {
    if (rest) { open(count + STEP); return; }
    if (asking.current) return;
    asking.current = true; setState("busy");
    try { setAll(await read(cat)); open(STEP); setState(""); }
    catch { setState("failed"); } finally { asking.current = false; }
  }
  const left = (rest ? rest.length : total - shown.length) - count;
  return (
    <>
      <div className="grid">
        {children}
        {rest?.slice(0, count).map((i) => <TikTokCard key={i.id} item={i} />)}
      </div>
      {left > 0 ? (
        <InView key={count} as="div" className="more-row" rootMargin="900px 0px" onChange={(seen) => { if (seen && state === "") void more(); }}>
          <button type="button" className="btn ghost" disabled={state === "busy"} onClick={() => void more()}>
            {state === "busy" ? "Đang tải…" : state === "failed" ? "Chưa tải được, bấm để thử lại" : `Xem thêm ${Math.min(STEP, left)} món · còn ${left}`}</button>
        </InView>
      ) : null}
    </>
  );
}
