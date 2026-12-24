import { useCallback, useEffect, useState } from "react";
import { NAV } from "@/shell/nav";

const KEY = "console.nhom-menu";

const groupOf = (path: string) => NAV.find((g) => g.label && g.items.some((i) => path === i.to || path.startsWith(`${i.to}/`)))?.label;

function saved(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => NAV.some((g) => g.label === x)) : [];
  } catch { return []; }
}

/** Nhóm menu đang mở, nhớ trên từng máy. Sang màn thuộc nhóm đang gập thì nhóm đó tự mở. */
export function useOpenGroups(path: string) {
  const here = groupOf(path);
  const [open, setOpen] = useState<string[]>(() => [...new Set([...saved(), ...(here ? [here] : [])])]);
  useEffect(() => { if (here) setOpen((o) => (o.includes(here) ? o : [...o, here])); }, [here]);
  const change = useCallback((next: string[]) => {
    setOpen(next);
    try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* máy chặn lưu thì chỉ giữ tới khi tải lại */ }
  }, []);
  return [open, change] as const;
}
