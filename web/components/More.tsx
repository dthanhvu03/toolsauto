"use client";
// PLAN-236 (3): lưới món hiện `step` món trước, kéo gần tới cuối thì tự mở thêm (có nút dự phòng).
// HTML vẫn chứa đủ mọi món (Google đọc được); món chưa mở bị ẩn nên ảnh lười chưa tải.
import { Children, useEffect, useRef, useState, type ReactNode } from "react";

export function More({ children, step = 20, className = "grid" }: { children: ReactNode; step?: number; className?: string }) {
  const items = Children.toArray(children);
  const [count, setCount] = useState(step);
  const sentinel = useRef<HTMLDivElement>(null);
  const left = items.length - count;

  useEffect(() => {
    const el = sentinel.current;
    if (!el || left <= 0 || !("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) setCount((c) => c + step);
    }, { rootMargin: "900px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [left, step]);

  return (
    <>
      <div className={className}>
        {items.map((child, i) => (i < count ? child : <div key={`h${i}`} hidden>{child}</div>))}
      </div>
      {left > 0 ? (
        <div ref={sentinel} className="more-row">
          <button type="button" className="btn ghost" onClick={() => setCount((c) => c + step)}>Xem thêm {Math.min(step, left)} món · còn {left}</button>
        </div>
      ) : null}
    </>
  );
}
