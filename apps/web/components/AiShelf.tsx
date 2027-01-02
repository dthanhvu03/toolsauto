"use client";
// PLAN-294: kệ món AI Store. Điện thoại hiện 4 món đầu, máy tính 8 món (CSS), bấm nút mở đủ.
// HTML vẫn chứa đủ mọi món nên Google đọc được. Món còn hàng đứng trước (API đã xếp).
import { ChevronDown } from "lucide-react";
import { Children, useState, type ReactNode } from "react";

const PHONE = 4, DESKTOP = 8;

export function AiShelf({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const total = Children.count(children);
  return (
    <>
      <div className={open ? "ai-grid" : "ai-grid few"}>{children}</div>
      {!open && total > PHONE ? (
        <button type="button" className={`ai-all${total > DESKTOP ? "" : " phone"}`} onClick={() => setOpen(true)}>
          Xem cả {total} món {label} <ChevronDown size={18} aria-hidden="true" /></button>
      ) : null}
    </>
  );
}
