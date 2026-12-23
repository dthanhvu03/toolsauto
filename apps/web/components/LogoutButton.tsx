"use client";
// Đăng xuất: tắt luôn thông báo ví của máy này (PLAN-237) — máy dùng chung không còn nhận tin ví của người vừa thoát. Báo mã giữ nguyên.
import { turnOff } from "@/lib/walletPush";

export function LogoutButton() {
  return (
    <button type="button" className="btn ghost small" onClick={async () => {
      if ("serviceWorker" in navigator) await turnOff().catch(() => null);
      await fetch("/api/tai-khoan/dang-xuat", { method: "POST", credentials: "same-origin" }).catch(() => null);
      location.href = "/";
    }}>Đăng xuất</button>
  );
}
