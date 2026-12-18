"use client";
export function LogoutButton() {
  return (
    <button type="button" className="btn ghost small" onClick={async () => {
      await fetch("/api/tai-khoan/dang-xuat", { method: "POST", credentials: "same-origin" }).catch(() => null);
      location.href = "/";
    }}>Đăng xuất</button>
  );
}
