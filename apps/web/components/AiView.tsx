"use client";
// PLAN-260: `ai_store_view_item` một lần cho mỗi lần mở trang một món (đổi sang món khác thì gửi món mới).
import { useEffect, useRef } from "react";
import { track, type AiTag } from "@/lib/track";

export function AiView({ tag }: { tag: AiTag }) {
  const last = useRef("");
  useEffect(() => {
    if (last.current === tag.item_id) return;
    last.current = tag.item_id;
    track("ai_store_view_item", { ...tag }); // đường dẫn trang: source_page (gtag nuốt tên page_path)
  }, [tag]);
  return null;
}
