"use client";
import { useState } from "react";
import { copy } from "@/lib/copy";
import { track, type VoucherTag } from "@/lib/track";

/** `tag`: thông tin mã cho GA; mã của shop không truyền thì ghi loại «Mã shop». */
export function CopyCode({ code, tag }: { code: string; tag?: VoucherTag }) {
  const [note, setNote] = useState("");
  return (
    <button type="button" className="copy" aria-label={`Chép mã ${code}`}
      onClick={async () => {
        const ok = await copy(code);
        if (ok) track("voucher_copy", { ...(tag ?? { voucher_id: code, voucher_type: "Mã shop" }), marketplace: "shopee" });
        setNote(ok ? "Đã chép" : "Giữ để chép"); setTimeout(() => setNote(""), 1800);
      }}>
      <span>{code}</span><b aria-live="polite">{note || "Chép mã"}</b>
    </button>
  );
}
