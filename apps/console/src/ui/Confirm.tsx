import type { ReactNode } from "react";
import { Dialog } from "@ark-ui/react/dialog";
import { Portal } from "@ark-ui/react/portal";
import { useBackClose } from "@/lib/useBackClose";
import { Button } from "./Button";

type Props = {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  /** Chữ trên nút làm: nói rõ việc sẽ xảy ra, ví dụ «Xoá nguồn». */
  action: string;
  onConfirm: () => void;
  busy?: boolean;
  /** Chữ trên nút thôi. Mặc định hợp với việc xoá. */
  cancel?: string;
  /** Màu nút làm: mặc định đỏ (việc mất dữ liệu); «leaf» cho việc gửi đi. */
  tone?: "danger" | "leaf";
};

/** Hộp hỏi lại trước việc không hoàn tác được. */
export function Confirm({ open, onClose, title, children, action, onConfirm, busy, cancel = "Thôi, giữ lại", tone = "danger" }: Props) {
  useBackClose(open, onClose);
  return (
    <Dialog.Root open={open} onOpenChange={(d) => !d.open && onClose()} role="alertdialog" lazyMount unmountOnExit>
      <Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-navy/55" />
        <Dialog.Positioner className="fixed inset-0 z-50 grid place-items-end p-3 sm:place-items-center">
          <Dialog.Content className="w-full max-w-md rounded-2xl bg-card p-5 shadow-pop">
            <Dialog.Title className="text-[18px] font-extrabold">{title}</Dialog.Title>
            <Dialog.Description className="mt-2 text-[14.5px] text-muted">{children}</Dialog.Description>
            <div className="mt-5 grid gap-2 sm:flex sm:flex-wrap sm:justify-end">
              <Button tone="ghost" onClick={onClose}>
                {cancel}
              </Button>
              <Button tone={tone} onClick={onConfirm} busy={busy}>
                {action}
              </Button>
            </div>
          </Dialog.Content>
        </Dialog.Positioner>
      </Portal>
    </Dialog.Root>
  );
}
