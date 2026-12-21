"use client";
// Ghi GA khi một lượt tìm không có món nào khớp thật (món gợi ý gần đúng vẫn tính là không có): biết khách đang cần gì mà web thiếu.
import { useEffect } from "react";
import { searchTerm, track } from "@/lib/track";

const sent = new Set<string>();
export function NoResult({ q, reason }: { q: string; reason: "empty" | "source" | "limit" }) {
  useEffect(() => {
    if (sent.has(q)) return;
    sent.add(q);
    track("search_no_result", { search_term: searchTerm(q), reason });
  }, [q, reason]);
  return null;
}
