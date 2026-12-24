import { useEffect, useRef } from "react";

/** Nấc của tờ vừa đóng, chưa kịp gỡ. Tờ khác mở ngay sau đó thì dùng lại nấc này thay vì để nó bị gỡ nhầm. */
let leaving: string | null = null;

/**
 * Nút Quay lại của điện thoại đóng tờ trượt / hộp hỏi đang mở, không rời màn.
 * Mở thì thêm một nấc lịch sử cùng địa chỉ; đóng bằng nút trên màn thì gỡ nấc đó.
 */
export function useBackClose(open: boolean, onClose: () => void) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    if (!open) return;
    const id = Math.random().toString(36).slice(2);
    const state = { ...window.history.state, sheet: id };
    if (leaving && window.history.state?.sheet === leaving) window.history.replaceState(state, "");
    else window.history.pushState(state, "");
    leaving = null;
    const back = () => { if (window.history.state?.sheet !== id) close.current(); };
    window.addEventListener("popstate", back);
    return () => {
      window.removeEventListener("popstate", back);
      // Đã sang màn khác thì nấc trên cùng không còn là của tờ này: không đụng.
      if (window.history.state?.sheet !== id) return;
      leaving = id;
      setTimeout(() => {
        if (leaving !== id) return;
        leaving = null;
        if (window.history.state?.sheet === id) window.history.back();
      });
    };
  }, [open]);
}
