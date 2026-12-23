import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

/** Bộ lọc nằm trên thanh địa chỉ: tải lại trang hay gửi link cho người khác vẫn giữ đúng chỗ đang xem. */
export function useFilters() {
  const [params, setParams] = useSearchParams();
  const set = useCallback(
    (patch: Record<string, string | number | null>) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          // Đổi bộ lọc thì về trang 1, trừ khi chính lượt này đổi số trang.
          if (!("trang" in patch)) next.delete("trang");
          for (const [k, v] of Object.entries(patch)) {
            if (v === null || v === "" || (k === "trang" && Number(v) <= 1)) next.delete(k);
            else next.set(k, String(v));
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );
  return { get: (k: string) => params.get(k) ?? "", page: Math.max(1, Number(params.get("trang")) || 1), set };
}
