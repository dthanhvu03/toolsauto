"use client";
// Đăng xuất: tắt luôn thông báo đẩy của máy này (PLAN-237) — máy dùng chung không còn nhận tin ví của người vừa thoát.
async function dropPush(): Promise<void> {
  if (!("serviceWorker" in navigator)) return;
  const reg = await navigator.serviceWorker.getRegistration();
  const sub = await reg?.pushManager?.getSubscription();
  if (!sub) return;
  await fetch("/api/tai-khoan/thong-bao", { method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin",
    body: JSON.stringify({ action: "off", endpoint: sub.endpoint }) }).catch(() => null);
  await sub.unsubscribe().catch(() => false);
}

export function LogoutButton() {
  return (
    <button type="button" className="btn ghost small" onClick={async () => {
      await dropPush().catch(() => null);
      await fetch("/api/tai-khoan/dang-xuat", { method: "POST", credentials: "same-origin" }).catch(() => null);
      location.href = "/";
    }}>Đăng xuất</button>
  );
}
