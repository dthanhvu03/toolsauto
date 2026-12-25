"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { explain, send } from "@/lib/wallet-send";
import { done } from "./Toasts";

export function TermsAccept({ id, version }: { id: number; version: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false), [note, setNote] = useState("");
  return (
    <div className="ta">
      <p><b>Bạn chưa đồng ý phiên bản {version}</b><span>Cần đồng ý trước khi rút tiền.</span></p>
      <button type="button" className="btn main" disabled={busy} onClick={async () => {
        setBusy(true); setNote("");
        const res = await send("dieu-khoan", { id });
        setBusy(false);
        if (res.ok) done("Đã ghi nhận bạn đồng ý", `Điều khoản phiên bản ${version}`);
        else setNote(explain(res.error, { not_current: "Điều khoản vừa có bản mới. Trang đã cập nhật, bạn đọc lại nhé." }));
        router.refresh();
      }}>{busy ? "Đang lưu…" : "Tôi đã đọc và đồng ý"}</button>
      {note ? <p className="form-note bad" role="alert">{note}</p> : null}
    </div>
  );
}
