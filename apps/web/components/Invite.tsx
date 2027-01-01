"use client";
import { Copy, CopyCheck, Share2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { copy } from "@/lib/copy";
import { INVITE_COOKIE, INVITE_DAYS, INVITE_WHY } from "@/lib/invite";
import { track } from "@/lib/track";
import { explain, send } from "@/lib/wallet-send";
import { done } from "./Toasts";

const WORDS = "Mua Shopee, TikTok Shop được hoàn tiền. Bạn đăng nhập qua link này là dùng được:";

/** Link mời + nút chép, nút chia sẻ (máy nào có bảng chia sẻ mới hiện). */
export function InviteShare({ link }: { link: string }) {
  const [copied, setCopied] = useState(false), [canShare, setCanShare] = useState(false);
  useEffect(() => setCanShare(typeof navigator.share === "function"), []);
  const copyLink = async () => {
    const ok = await copy(link);
    if (ok) { track("invite_share", { method: "copy" }); setCopied(true); setTimeout(() => setCopied(false), 2000); }
  };
  const share = async () => {
    try { await navigator.share({ text: WORDS, url: link }); track("invite_share", { method: "share" }); } catch { /* khách đóng bảng chia sẻ */ }
  };
  return (
    <div className="inv-share">
      <input readOnly value={link} aria-label="Link mời của bạn" onFocus={(e) => e.currentTarget.select()} />
      <div className="inv-acts">
        <button type="button" className={`btn ${canShare ? "ghost" : "main"}`} onClick={copyLink}>{copied ? <CopyCheck size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />}<span aria-live="polite">{copied ? "Đã chép" : "Chép link"}</span></button>
        {canShare ? <button type="button" className="btn main" onClick={share}><Share2 size={18} aria-hidden="true" />Chia sẻ</button> : null}
      </div>
    </div>
  );
}

function useJoin() {
  const router = useRouter();
  const [busy, setBusy] = useState(false), [note, setNote] = useState("");
  const join = async (code: string) => {
    if (busy) return;
    setBusy(true); setNote("");
    const res = await send("moi-ban", { code });
    setBusy(false);
    if (res.ok) { track("invite_join"); done("Đã nhận lời mời", "Bạn vẫn nhận đủ tiền hoàn, không bị trừ gì."); router.refresh(); } else setNote(explain(res.error, INVITE_WHY));
  };
  return { busy, note, join };
}

/** App cài trên iPhone không dùng chung bộ nhớ với Safari nên không biết link mời vừa mở: cho nhập tay. */
export function InviteCodeForm() {
  const { busy, note, join } = useJoin();
  const [code, setCode] = useState("");
  return (
    <form className="t-reply" onSubmit={(e) => { e.preventDefault(); void join(code.trim()); }}>
      <input value={code} onChange={(e) => setCode(e.target.value)} maxLength={12} placeholder="Mã 6 ký tự" aria-label="Mã mời của bạn bè" autoComplete="off" autoCapitalize="characters" spellCheck={false} />
      <button type="submit" className="btn main" disabled={busy || code.trim().length !== 6}>{busy ? "Đang lưu…" : "Nhập"}</button>
      {note ? <p className="form-note bad" role="alert">{note}</p> : null}
    </form>
  );
}

export function InviteJoin({ code }: { code: string }) {
  const { busy, note, join } = useJoin();
  return (
    <>
      <button type="button" className="btn main big" disabled={busy} onClick={() => void join(code)}>{busy ? "Đang lưu…" : "Nhận lời mời"}</button>
      {note ? <p className="form-note bad" role="alert">{note}</p> : null}
    </>
  );
}

/** Nhớ mã trên trình duyệt này: khách xem deal trước, đăng nhập sau vẫn được tính. */
export function InviteRemember({ code }: { code: string }) {
  useEffect(() => { document.cookie = `${INVITE_COOKIE}=${code}; Path=/; Max-Age=${INVITE_DAYS * 86400}; SameSite=Lax${location.protocol === "https:" ? "; Secure" : ""}`; }, [code]);
  return null;
}
