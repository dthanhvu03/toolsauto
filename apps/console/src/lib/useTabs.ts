import { useCallback, useState } from "react";
import { ALL_ITEMS } from "@/shell/nav";

const KEY = "console.thanh-duoi";
export const MAX_TABS = 4;
export const DEFAULT_TABS = ["/", "/lich-dang", "/kho-video", "/cashbot-vi"];

/** Bỏ màn không còn trong menu và màn trùng; không còn gì thì về mặc định. */
function clean(v: unknown): string[] {
  const list = Array.isArray(v) ? [...new Set(v)].filter((to): to is string => ALL_ITEMS.some((i) => i.to === to)).slice(0, MAX_TABS) : [];
  return list.length ? list : DEFAULT_TABS;
}

/** Các màn ở thanh dưới, nhớ trên từng máy (localStorage). */
export function useTabs() {
  const [tabs, setTabs] = useState<string[]>(() => {
    try { return clean(JSON.parse(localStorage.getItem(KEY) || "null")); } catch { return DEFAULT_TABS; }
  });
  const save = useCallback((next: string[]) => {
    const list = clean(next);
    setTabs(list);
    try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* máy chặn lưu thì chỉ giữ tới khi tải lại */ }
  }, []);
  return [tabs, save] as const;
}
