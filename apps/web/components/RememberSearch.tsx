"use client";
// PLAN-240: ghi món vừa tìm voucher vào «Sản phẩm đã tìm» (chỉ trên máy khách).
import { useEffect } from "react";
import { rememberSearched } from "@/lib/history";

export function RememberSearch({ link, name, image }: { link: string; name: string; image: string }) {
  useEffect(() => { if (link && name) rememberSearched({ link, name, image, at: Date.now() }); }, [link, name, image]);
  return null;
}
