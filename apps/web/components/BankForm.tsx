"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { explain, send } from "@/lib/wallet-send";

type Bank = { code: string; name: string };
const ERRORS: Record<string, string> = {
  bank: "Bạn chọn ngân hàng nhé.", account: "Số tài khoản chỉ gồm 6 đến 19 chữ số.", name: "Tên chủ tài khoản chỉ gồm chữ cái và khoảng trắng, từ 3 chữ trở lên.",
  format: "Bạn điền đủ số tài khoản và tên chủ tài khoản nhé.", disabled: "Rút tiền đang tạm đóng nên chưa lưu được tài khoản.",
};

export function BankForm({ banks, saved, open }: { banks: Bank[]; saved: { code: string; name: string; tail: string; owner: string } | null; open: boolean }) {
  const router = useRouter();
  const [edit, setEdit] = useState(false);
  const [bank, setBank] = useState(""), [number, setNumber] = useState(""), [owner, setOwner] = useState("");
  const [busy, setBusy] = useState(false), [note, setNote] = useState("");
  const sorted = [...banks].sort((a, b) => a.name.localeCompare(b.name, "vi"));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setNote("");
    const res = await send("ngan-hang", { bank, number, owner });
    setBusy(false);
    if (!res.ok) { setNote(explain(res.error, ERRORS)); return; }
    setEdit(false); setNumber(""); setOwner(""); router.refresh();
  }

  if (saved && !edit) return (
    <div className="bank-row"><div><b>{saved.name} ••••{saved.tail}</b><small>{saved.owner}</small></div>
      <button type="button" className="btn ghost small" onClick={() => setEdit(true)}>Đổi</button></div>
  );
  return (
    <form className="vform" onSubmit={save}>
      {saved ? <p className="form-note">{open ? "Bạn đang có yêu cầu rút: đổi tài khoản thì yêu cầu đó phải kiểm tra lại. " : ""}Để an toàn, tài khoản mới chờ 7 ngày mới nhận được tiền rút.</p> : null}
      <label><span>Ngân hàng</span>
        <select value={bank} onChange={(e) => setBank(e.target.value)} required><option value="" disabled>Chọn ngân hàng</option>
          {sorted.map((b) => <option key={b.code} value={b.code}>{b.name}</option>)}</select></label>
      <label><span>Số tài khoản</span>
        <input value={number} onChange={(e) => setNumber(e.target.value)} inputMode="numeric" autoComplete="off" maxLength={30} placeholder="0123456789" required /></label>
      <label><span>Tên chủ tài khoản</span>
        <input value={owner} onChange={(e) => setOwner(e.target.value)} autoComplete="name" autoCapitalize="characters" maxLength={50} placeholder="NGUYEN VAN A" required />
        <small>Đúng tên trên tài khoản. Sai tên thì ngân hàng trả lại tiền.</small></label>
      {note ? <p className="form-note bad" role="alert">{note}</p> : null}
      <div className="vform-acts">{saved ? <button type="button" className="btn ghost" onClick={() => { setEdit(false); setNote(""); }}>Huỷ</button> : null}
        <button type="submit" className="btn main" disabled={busy}>{busy ? "Đang lưu…" : "Lưu tài khoản"}</button></div>
    </form>
  );
}
