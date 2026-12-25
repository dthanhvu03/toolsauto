"use client";
// Thông báo nổi của các trang ví (Ark UI Toast): báo việc vừa làm xong. Lỗi thì vẫn hiện ngay cạnh nút.
import { Toast, Toaster, createToaster } from "@ark-ui/react/toast";
import { CircleCheck, X } from "lucide-react";

const toaster = createToaster({ placement: "top", gap: 10, max: 3, duration: 5000, offsets: { top: "var(--toast-top)", left: "12px", right: "12px", bottom: "12px" } });
export const done = (title: string, description?: string) => { toaster.create({ type: "success", title, description }); };

export function Toasts() {
  return (
    <Toaster toaster={toaster}>{(t) => (
      <Toast.Root className="tst"><CircleCheck size={22} aria-hidden="true" />
        <div><Toast.Title className="tst-t">{t.title}</Toast.Title>{t.description ? <Toast.Description className="tst-d">{t.description}</Toast.Description> : null}</div>
        <Toast.CloseTrigger aria-label="Đóng"><X size={18} /></Toast.CloseTrigger></Toast.Root>
    )}</Toaster>
  );
}
