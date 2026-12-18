"use client";
// Bảng thao tác ví trên web: dán link, xem ví / đơn / hỗ trợ, thêm tài khoản nhận tiền, rút tiền.
// Mọi thao tác đi qua đúng lõi bot (PLAN-235); web chỉ vẽ lại câu trả lời (HTML đã lọc phía máy chủ) và các nút.
import { useState } from "react";
import type { Reply } from "@/lib/account";

const SHORTCUTS: [string, string][] = [["👛 Ví và rút tiền", "u:p:wallet"], ["📦 Đơn hàng", "u:p:orders"], ["📩 Hỗ trợ", "u:p:support"], ["📋 Điều khoản", "u:p:rules"]];

export function BotPanel({ start }: { start?: string }) {
  const [reply, setReply] = useState<Reply | null>(null);
  const [toast, setToast] = useState("");
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState(start ?? "");

  async function act(body: { text?: string; data?: string }) {
    setBusy(true); setToast("");
    try {
      const res = await fetch("/api/tai-khoan/bot", { method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) });
      if (res.status === 401) { location.href = "/dang-nhap"; return; }
      if (res.status === 429) { setToast("Bạn thao tác nhanh quá, chờ một phút nhé."); return; }
      if (!res.ok) { setToast("Chưa làm được, bạn thử lại sau ít phút."); return; }
      const data = (await res.json()) as Reply;
      if (data.toast) setToast(data.toast);
      if (data.html) setReply(data);
    } catch { setToast("Mạng chập chờn, bạn thử lại nhé."); }
    finally { setBusy(false); }
  }

  return (
    <section className="panel bot-panel" aria-label="Thao tác ví">
      <form className="paste light" onSubmit={(e) => { e.preventDefault(); if (text.trim()) act({ text }); }}>
        <label><span className="sr">Dán link món hoặc gõ câu trả lời cho bot</span>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Dán link Shopee / TikTok để lấy link mua có hoàn" autoComplete="off" maxLength={2000} /></label>
        <button type="submit" disabled={busy}>{busy ? "Đang xử lý…" : "Gửi"}</button>
      </form>
      <div className="shortcuts">{SHORTCUTS.map(([label, data]) => (
        <button key={data} type="button" className="btn soft" disabled={busy} onClick={() => act({ data })}>{label}</button>
      ))}</div>
      {toast ? <p className="hint" role="status">{toast}</p> : null}
      {reply ? (
        <div className="bot-reply" aria-live="polite">
          <div className="bot-text" dangerouslySetInnerHTML={{ __html: reply.html }} />
          {reply.buttons.map((row, i) => (
            <div className="bot-row" key={i}>{row.map((b, j) => b.url
              ? <a key={j} className="btn main" href={b.url} target="_blank" rel="noopener nofollow">{b.text}</a>
              : <button key={j} type="button" className="btn ghost" disabled={busy} onClick={() => act({ data: b.data })}>{b.text}</button>)}
            </div>
          ))}
          <p className="fine">Cần gõ (ví dụ số tài khoản)? Gõ vào ô phía trên rồi bấm Gửi.</p>
        </div>
      ) : null}
    </section>
  );
}
