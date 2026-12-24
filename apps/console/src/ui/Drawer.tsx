import type { ReactNode } from "react";
import { Dialog } from "@ark-ui/react/dialog";
import { Portal } from "@ark-ui/react/portal";
import { X } from "lucide-react";
import { useBackClose } from "@/lib/useBackClose";

/** Tờ trượt bên phải (Ark Dialog) để xem chi tiết một dòng mà không rời danh sách. */
export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  useBackClose(open, onClose);
  return (
    <Dialog.Root open={open} onOpenChange={(d) => !d.open && onClose()} lazyMount unmountOnExit>
      <Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-navy/55" />
        <Dialog.Positioner className="fixed inset-0 z-50 flex justify-end">
          <Dialog.Content className="flex h-full w-[min(100vw,520px)] flex-col bg-paper shadow-pop">
            <header className="flex items-center justify-between gap-3 border-b border-line bg-card px-5 py-4">
              <Dialog.Title className="min-w-0 truncate text-[18px] font-extrabold">{title}</Dialog.Title>
              <Dialog.CloseTrigger className="grid h-11 w-11 shrink-0 place-items-center rounded-xl text-navy-2 hover:bg-soft" aria-label="Đóng">
                <X size={20} aria-hidden />
              </Dialog.CloseTrigger>
            </header>
            <div className="flex-1 space-y-5 overflow-y-auto overscroll-contain p-4 sm:p-5">{children}</div>
          </Dialog.Content>
        </Dialog.Positioner>
      </Portal>
    </Dialog.Root>
  );
}
