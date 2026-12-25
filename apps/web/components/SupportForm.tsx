"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { explain, send } from "@/lib/wallet-send";

const ERRORS: Record<string, string> = {
  empty: "Bạn viết vài chữ mô tả giúp shop nhé.", category: "Bạn chọn vấn đề đang gặp nhé.",
  limit: "Bạn đã gửi nhiều yêu cầu trong 24 giờ qua. Cần thêm thông tin thì bổ sung vào yêu cầu cũ bên cạnh nhé.",
  closed: "Yêu cầu này đã kết thúc. Bạn gửi yêu cầu mới nhé.", not_found: "Không thấy yêu cầu này nữa. Bạn tải lại trang nhé.",
};

export function SupportForm({ categories, max, pick, code }: { categories: { code: string; label: string }[]; max: number; pick: string; code: string }) {
  const router = useRouter();
  const [category, setCategory] = useState(pick);
  const [text, setText] = useState("");
  const [about, setAbout] = useState(code);
  const [busy, setBusy] = useState(false), [note, setNote] = useState<{ bad: boolean; text: string } | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (!category) { setNote({ bad: true, text: ERRORS.category }); return; }
    setBusy(true); setNote(null);
    const res = await send("ho-tro", { category, text: about ? `Mã link ${about}: ${text}` : text });
    setBusy(false);
    if (!res.ok) { setNote({ bad: true, text: explain(res.error, ERRORS) }); return; }
    setText(""); setCategory(""); setAbout(""); setNote({ bad: false, text: `Shop đã nhận yêu cầu #${res.id}. Câu trả lời hiện ngay ở trang này.` });
    router.refresh();
  }

  return (
    <form className="vform" onSubmit={submit}>
      <fieldset className="pick"><legend>Bạn đang gặp vấn đề gì?</legend>
        {categories.map((c) => <label key={c.code}><input type="radio" name="loai" value={c.code} checked={category === c.code} onChange={() => setCategory(c.code)} /><span>{c.label}</span></label>)}</fieldset>
      <label><span>Mô tả</span>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={5} maxLength={max - 40} required placeholder="Bạn mua gì, khoảng ngày nào, mã đơn nếu có" />
        <small>Đừng gửi mật khẩu, mã OTP hay số thẻ. Shop không bao giờ hỏi những thứ này.</small></label>
      {about ? <p className="form-note">Gửi kèm mã link <b>{about}</b> của đơn bạn vừa chọn.</p> : null}
      {note ? <p className={`form-note${note.bad ? " bad" : " good"}`} role={note.bad ? "alert" : "status"}>{note.text}</p> : null}
      <button type="submit" className="btn main big" disabled={busy || !text.trim()}>{busy ? "Đang gửi…" : "Gửi yêu cầu"}</button>
    </form>
  );
}

export function TicketReply({ id, max }: { id: number; max: number }) {
  const router = useRouter();
  const [text, setText] = useState(""), [busy, setBusy] = useState(false), [note, setNote] = useState("");
  return (
    <form className="t-reply" onSubmit={async (e) => {
      e.preventDefault();
      if (busy || !text.trim()) return;
      setBusy(true); setNote("");
      const res = await send("ho-tro", { ticket: id, text });
      setBusy(false);
      if (res.ok) { setText(""); router.refresh(); } else setNote(explain(res.error, ERRORS));
    }}>
      <input value={text} onChange={(e) => setText(e.target.value)} maxLength={max} placeholder="Bổ sung thông tin" aria-label="Bổ sung thông tin" autoComplete="off" />
      <button type="submit" className="btn main" disabled={busy || !text.trim()}>Gửi</button>
      {note ? <p className="form-note bad" role="alert">{note}</p> : null}
    </form>
  );
}
