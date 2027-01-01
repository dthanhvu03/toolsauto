"use client";
// PLAN-236 (3): lưới món hiện `step` món trước, kéo gần tới cuối thì tự mở thêm (react-intersection-observer; có nút dự phòng).
// HTML vẫn chứa đủ mọi món (Google đọc được); món chưa mở bị ẩn nên ảnh lười chưa tải.
import { Children, useState, type ReactNode } from "react";
import { InView } from "react-intersection-observer";
import { keepOpened, openedBefore } from "@/lib/nav";

export function More({ children, step = 20, className = "grid" }: { children: ReactNode; step?: number; className?: string }) {
  const items = Children.toArray(children);
  const [count, setCount] = useState(() => Math.max(step, openedBefore("san"))); // quay lại từ trang món: mở đủ như lúc rời đi
  const left = items.length - count, more = () => { keepOpened("san", count + step); setCount(count + step); };
  return (
    <>
      <div className={className}>
        {items.map((child, i) => (i < count ? child : <div key={`h${i}`} hidden>{child}</div>))}
      </div>
      {left > 0 ? (
        <InView key={count} as="div" className="more-row" rootMargin="900px 0px" onChange={(seen) => { if (seen) more(); }}>
          <button type="button" className="btn ghost" onClick={more}>Xem thêm {Math.min(step, left)} món · còn {left}</button>
        </InView>
      ) : null}
    </>
  );
}
