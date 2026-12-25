"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { explain, send } from "@/lib/wallet-send";

export function TermsAccept({ id }: { id: number }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false), [note, setNote] = useState("");
  return (
    <div className="terms-ok">
      <button type="button" className="btn main big" disabled={busy} onClick={async () => {
        setBusy(true); setNote("");
        const res = await send("dieu-khoan", { id });
        setBusy(false);
        if (!res.ok) setNote(explain(res.error, { not_current: "Điều khoản vừa có bản mới. Trang đã cập nhật, bạn đọc lại nhé." }));
        router.refresh();
      }}>{busy ? "Đang lưu…" : "Tôi đã đọc và đồng ý"}</button>
      {note ? <p className="form-note bad" role="alert">{note}</p> : null}
    </div>
  );
}
