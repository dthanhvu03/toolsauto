"use client";
// Ruột của tờ trượt (Sheet.tsx tải phần này sau khi trang đã hiện). Ark UI Drawer lo: vuốt xuống để đóng, giữ tiêu điểm bàn phím, khoá cuộn nền,
// phím Esc, trả tiêu điểm về nút đã bấm. Máy tính: hộp giữa màn hình (globals.css).
import { Drawer } from "@ark-ui/react/drawer";
import { Portal } from "@ark-ui/react/portal";
import type { ReactNode } from "react";
import { Icon } from "./Icon";

export type SheetProps = { open: boolean; onClose: () => void; title: string; className?: string; children: ReactNode };

export default function SheetDrawer({ open, onClose, title, className = "", children }: SheetProps) {
  return (
    <Drawer.Root open={open} onOpenChange={(d) => { if (!d.open) onClose(); }} lazyMount unmountOnExit>
      <Portal>
        <Drawer.Backdrop className="sheet-back" />
        <Drawer.Positioner className="sheet-wrap">
          <Drawer.Content className={`sheet ${className}`}>
            <Drawer.Grabber className="sheet-grab"><Drawer.GrabberIndicator className="sheet-grip" /></Drawer.Grabber>
            <div className="sheet-head"><Drawer.Title asChild><b>{title}</b></Drawer.Title>
              <Drawer.CloseTrigger aria-label="Đóng"><Icon name="close" size={20} /></Drawer.CloseTrigger></div>
            {children}
          </Drawer.Content>
        </Drawer.Positioner>
      </Portal>
    </Drawer.Root>
  );
}
