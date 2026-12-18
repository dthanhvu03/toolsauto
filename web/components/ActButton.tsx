"use client";
// Nút ở đầu trang ví (Rút tiền, Xem đơn…): báo cho BotPanel chạy đúng thao tác bot và cuộn tới khung trả lời.
import type { ReactNode } from "react";

export const ACT_EVENT = "vi-act";

export function ActButton({ data, label, className, children }: { data: string; label: string; className?: string; children: ReactNode }) {
  return (
    <button type="button" className={className}
      onClick={() => window.dispatchEvent(new CustomEvent(ACT_EVENT, { detail: { data, label } }))}>{children}</button>
  );
}
