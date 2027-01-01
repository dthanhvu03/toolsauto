"use client";
// PLAN-287: lưới món tải dần. FIRST món đầu (children) nằm sẵn trong trang; kéo gần tới cuối mới tải phần còn lại (một lần),
// rồi mở dần 20 món.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { InView } from "react-intersection-observer";
import type { DealCardItem, FlashCardItem, Kind, Lists, ShelfCardItem, TikTokCardItem } from "@/lib/cards";
import { keepOpened, openedBefore } from "@/lib/nav";
import { DealCard } from "./DealCard";
import { FlashCard } from "./FlashCard";
import { ShelfCard } from "./ShelfCard";
import { TikTokCard } from "./TikTokCard";

const STEP = 20;
type Item = Lists[Kind];
/** Phần đã tải theo địa chỉ, để quay lại đúng chỗ đang cuộn mà không tải lại. */
const loaded = new Map<string, Item[]>();

function Card({ kind, item }: { kind: Kind; item: Item }) {
  switch (kind) {
    case "deal": return <DealCard deal={item as DealCardItem} />;
    case "flash": return <FlashCard item={item as FlashCardItem} />;
    case "tiktok": return <TikTokCard item={item as TikTokCardItem} />;
    default: return <ShelfCard item={item as ShelfCardItem} />;
  }
}

async function read(src: string): Promise<Item[]> {
  const res = await fetch(src);
  if (!res.ok) throw new Error(String(res.status));
  const { items } = (await res.json()) as { items: Item[] };
  loaded.set(src, items);
  return items;
}

/** `src`: địa chỉ /danh-muc/mon của đúng danh sách này; `total`: số món của danh sách; `shown`: mã các món có sẵn trong trang. */
export function LazyGrid({ children, kind, src, total, shown }: { children: ReactNode; kind: Kind; src: string; total: number; shown: (string | number)[] }) {
  const [all, setAll] = useState<Item[] | null>(() => (openedBefore(src) ? loaded.get(src) ?? null : null));
  const [count, setCount] = useState(() => (all ? openedBefore(src) : 0)); // số món tải thêm đang hiện
  const [state, setState] = useState<"" | "busy" | "failed">("");
  const asking = useRef(false), page = useRef(shown);
  // Danh sách có thể vừa đổi thứ tự: bỏ món đã có trong trang.
  const rest = useMemo(() => { const have = new Set(shown); return all?.filter((i) => !have.has(i.id)) ?? null; }, [all, shown]);

  // Trang vừa lấy lại dữ liệu (Resume): phần đã tải thêm cũng lấy giá mới; hỏng thì giữ bản đang có.
  useEffect(() => {
    if (page.current === shown) return;
    page.current = shown;
    if (all) read(src).then(setAll, () => undefined);
  }, [shown, all, src]);

  const open = (n: number) => { keepOpened(src, n); setCount(n); };
  async function more() {
    if (rest) { open(count + STEP); return; }
    if (asking.current) return;
    asking.current = true; setState("busy");
    try { setAll(await read(src)); open(STEP); setState(""); }
    catch { setState("failed"); } finally { asking.current = false; }
  }
  const left = (rest ? rest.length : total - shown.length) - count;
  return (
    <>
      <div className="grid">
        {children}
        {rest?.slice(0, count).map((i) => <Card key={i.id} kind={kind} item={i} />)}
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
