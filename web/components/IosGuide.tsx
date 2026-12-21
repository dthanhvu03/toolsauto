"use client";
import { Dialog } from "@ark-ui/react/dialog";
import { Portal } from "@ark-ui/react/portal";
import { useEffect } from "react";
import { track } from "@/lib/track";
import { Icon } from "./Icon";

/** Hướng dẫn có hình cho iPhone: mũi tên nhấp nháy chỉ vào nút Chia sẻ, 3 bước. */
export default function IosGuide({ onClose }: { onClose: () => void }) {
  const ua = navigator.userAgent;
  // Safari iPhone: nút Chia sẻ ở thanh dưới; iPad và Chrome iOS: ở góc trên bên phải.
  const top = /iPad|Macintosh/i.test(ua) || /CriOS|EdgiOS|FxiOS/i.test(ua);
  useEffect(() => { track("app_ios_guide_open"); }, []);
  // Hộp thoại Ark UI: mở chồng lên menu «Thêm» mà không làm menu đóng.
  return (
    <Dialog.Root open onOpenChange={(d) => { if (!d.open) onClose(); }}><Portal><Dialog.Positioner className="ios-guide">
      <div className={`ios-arrow ${top ? "top" : "bottom"}`} aria-hidden="true">
        <span>Nút Chia sẻ {top ? "ở trên" : "ở dưới"}</span><Icon name="back" size={40} /></div>
      <Dialog.Content className="ios-card">
        <div className="sheet-head"><Dialog.Title asChild><b>Cài app trên iPhone</b></Dialog.Title>
          <Dialog.CloseTrigger aria-label="Đóng"><Icon name="close" size={20} /></Dialog.CloseTrigger></div>
        <ol className="ios-steps">
          <li><span className="ios-key"><Icon name="share" size={20} /></span>
            <div><b>Bấm nút Chia sẻ</b><small>{top ? "Ở góc trên bên phải (mũi tên đang chỉ)." : "Ở thanh dưới cùng của Safari (mũi tên đang chỉ). Không thấy thì bấm ⋯ trước."}</small></div></li>
          <li><span className="ios-key"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><rect x="3" y="3" width="18" height="18" rx="4" /><path d="M12 8v8M8 12h8" /></svg></span>
            <div><b>Chọn «Thêm vào MH chính»</b><small>Kéo danh sách lên một chút nếu chưa thấy.</small></div></li>
          <li><span className="ios-key ok">Thêm</span>
            <div><b>Bấm «Thêm» ở góc phải</b><small>Icon túi xanh hiện trên màn hình chính, mở như app.</small></div></li>
        </ol>
        <button type="button" className="btn main big" onClick={onClose}>Đã hiểu</button>
      </Dialog.Content>
    </Dialog.Positioner></Portal></Dialog.Root>
  );
}
