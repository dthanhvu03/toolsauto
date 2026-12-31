"use client";
// Thông báo nổi (Ark UI Toast) của các trang ví và nút Zalo AI Store: báo việc vừa làm xong. Lỗi thì vẫn hiện ngay cạnh nút.
import { Toast, Toaster, createToaster } from "@ark-ui/react/toast";
import { CircleCheck, X } from "lucide-react";

const toaster = createToaster({ placement: "top", gap: 10, max: 3, duration: 5000, pauseOnPageIdle: true, offsets: { top: "var(--toast-top)", left: "12px", right: "12px", bottom: "12px" } });
export const done = (title: string, description?: string) => { toaster.create({ type: "success", title, description }); };

/** Nhắc khách trước khi sang ứng dụng khác: đứng chờ lúc trang bị ẩn, quay lại vẫn đọc được. Bấm lại thì thay tin cũ. */
export const notify = (title: string, description?: string) => { toaster.dismiss(); toaster.create({ type: "info", title, description, duration: 9000 }); };

export function Toasts() {
  return (
    <Toaster toaster={toaster}>{(t) => (
      <Toast.Root className="tst"><CircleCheck size={22} aria-hidden="true" />
        <div><Toast.Title className="tst-t">{t.title}</Toast.Title>{t.description ? <Toast.Description className="tst-d">{t.description}</Toast.Description> : null}</div>
        <Toast.CloseTrigger aria-label="Đóng"><X size={18} /></Toast.CloseTrigger></Toast.Root>
    )}</Toaster>
  );
}
