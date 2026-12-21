"use client";
import { useState } from "react";
import { track, type VoucherTag } from "@/lib/track";

async function copy(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* trình duyệt trong app hay chặn → cách cũ */ }
  const box = document.createElement("textarea");
  box.value = text; box.style.cssText = "position:fixed;opacity:0"; box.readOnly = true;
  document.body.append(box); box.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { /* không chép được */ }
  box.remove();
  return ok;
}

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
