"use client";
// PLAN-278: nút mua / hỏi hàng AI Store mở Zalo của shop. Link Zalo không điền sẵn được tin nhắn nên bấm là chép câu có
// tên món, báo khách dán vào. Là thẻ <a> thật: trình duyệt tự mở Zalo, chép hỏng hay chưa tải xong JavaScript vẫn mở được.
import { MessageCircle } from "lucide-react";
import { copyNow } from "@/lib/copy";
import { SHOP_ZALO_URL, SITE_NAME } from "@/lib/site";
import type { AiClick } from "@/lib/track";
import { notify } from "./Toasts";

export function ZaloBuy({ name, out, click, className, icon = 17 }: { name: string; out: boolean; click: AiClick; className: string; icon?: number }) {
  const say = out ? `Em muốn hỏi khi nào ${name} có hàng lại ạ.` : `Em muốn mua ${name} trên ${SITE_NAME} ạ.`;
  const onClick = () => {
    if (copyNow(say)) notify("Đã sao chép tên món, anh/chị dán vào Zalo giúp shop nhé.");
    else notify("Anh/chị nhắn Zalo giúp shop câu này nhé:", say);
  };
  return (
    <a className={className} href={SHOP_ZALO_URL} target="_blank" rel="noopener" onClick={onClick} data-ai={JSON.stringify(click)}>
      <MessageCircle size={icon} aria-hidden="true" />{out ? "Hỏi khi có hàng" : <span>Nhắn <span className="zl">Zalo </span>mua</span>}</a>
  );
}
