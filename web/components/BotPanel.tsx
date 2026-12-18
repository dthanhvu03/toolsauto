"use client";
// Khung thao tác ví trên web dạng hội thoại: dán link, xem ví / đơn / hỗ trợ, thêm tài khoản nhận tiền, rút tiền.
// Mọi thao tác đi qua đúng lõi bot (PLAN-235); web chỉ vẽ lại câu trả lời (HTML đã lọc phía máy chủ) và các nút.
import { useEffect, useRef, useState } from "react";
import { ACT_EVENT } from "@/components/ActButton";
import { Icon } from "@/components/Icon";
import { PasteButton } from "@/components/PasteButton";
import type { Button, Reply } from "@/lib/account";

const SHORTCUTS: [string, string][] = [["Ví và rút tiền", "u:p:wallet"], ["Đơn hàng", "u:p:orders"], ["Hỗ trợ", "u:p:support"], ["Điều khoản", "u:p:rules"]];
const KEEP = 8; // giữ vài lượt gần nhất cho dễ xem lại, không phải lịch sử đầy đủ

type Msg = { id: number; who: "me" | "bot"; text?: string; html?: string; buttons?: Button[][] };

const short = (s: string) => (s.length > 70 ? `${s.slice(0, 67)}…` : s);

export function BotPanel({ start }: { start?: string }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [toast, setToast] = useState("");
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState(start ?? "");
  const seq = useRef(0);
  const box = useRef<HTMLElement>(null);
  const thread = useRef<HTMLDivElement>(null);

  function push(m: Omit<Msg, "id">, replace = false) {
    setMsgs((old) => {
      const next = { ...m, id: ++seq.current };
      const base = replace && old.length && old[old.length - 1].who === "bot" ? old.slice(0, -1) : old;
      return [...base, next].slice(-KEEP);
    });
  }

  async function act(body: { text?: string; data?: string }, label: string) {
    if (busy) return;
    setBusy(true); setToast("");
    push({ who: "me", text: short(label) });
    try {
      const res = await fetch("/api/tai-khoan/bot", { method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) });
      if (res.status === 401) { location.href = "/dang-nhap"; return; }
      if (res.status === 429) { setToast("Bạn thao tác nhanh quá, chờ một phút nhé."); return; }
      if (!res.ok) { setToast("Chưa làm được, bạn thử lại sau ít phút."); return; }
      const data = (await res.json()) as Reply;
      if (data.toast) setToast(data.toast);
      if (data.html) push({ who: "bot", html: data.html, buttons: data.buttons }, Boolean(data.replace) && Boolean(body.data));
      if (body.text) setText("");
    } catch { setToast("Mạng chập chờn, bạn thử lại nhé."); }
    finally { setBusy(false); }
  }

  useEffect(() => {
    const onAct = (e: Event) => {
      const { data, label } = (e as CustomEvent<{ data: string; label: string }>).detail;
      box.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      act({ data }, label);
    };
    window.addEventListener(ACT_EVENT, onAct);
    return () => window.removeEventListener(ACT_EVENT, onAct);
  });

  useEffect(() => {
    const el = thread.current;
    if (!el || msgs.length === 0) return; // trang mới mở: không kéo trang xuống
    el.scrollTop = el.scrollHeight;
    // Điện thoại: khung không cuộn riêng, đưa câu trả lời mới vào tầm nhìn.
    el.lastElementChild?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [msgs, busy]);

  const lastBot = msgs.map((m) => m.who).lastIndexOf("bot");

  return (
    <section className="panel chat" aria-label="Lấy link mua có hoàn và thao tác ví" ref={box}>
      <div className="chat-head">
        <span className="chat-ava" aria-hidden="true"><Icon name="send" size={18} /></span>
        <div><h2>Lấy link mua có hoàn</h2><p className="fine">Dán link món, bot gắn mã giảm và gửi link mua. Mọi thao tác ví cũng làm ở đây.</p></div>
      </div>

      <div className="chat-thread" ref={thread} aria-live="polite">
        {msgs.length === 0 ? (
          <div className="chat-empty">
            <b>Bắt đầu bằng một link món</b>
            <ol>
              <li>Trên Shopee hoặc TikTok Shop, bấm <b>Chia sẻ → Sao chép liên kết</b>.</li>
              <li>Dán vào ô bên dưới rồi bấm <b>Gửi</b>.</li>
              <li>Mua bằng nút bot gửi. Nhận hàng xong, tiền hoàn vào ví này.</li>
            </ol>
          </div>
        ) : msgs.map((m, i) => m.who === "me" ? (
          <div key={m.id} className="msg me"><span>{m.text}</span></div>
        ) : (
          <div key={m.id} className={`msg bot${i === lastBot ? "" : " old"}`}>
            <div className="bot-text" dangerouslySetInnerHTML={{ __html: m.html ?? "" }} />
            {(m.buttons ?? []).map((row, r) => {
              // Nút link (Mua trên Shopee…) luôn còn; nút chọn chỉ còn ở câu trả lời mới nhất, như khi bot sửa tin.
              const shown = row.filter((b) => b.url || i === lastBot);
              return shown.length ? (
                <div className="bot-row" key={r}>{shown.map((b, j) => b.url
                  ? <a key={j} className="btn main" href={b.url} target="_blank" rel="noopener nofollow">{b.text}</a>
                  : <button key={j} type="button" className="btn choice" disabled={busy} onClick={() => act({ data: b.data }, b.text)}>{b.text}</button>)}
                </div>
              ) : null;
            })}
          </div>
        ))}
        {busy ? <div className="msg bot typing" aria-label="Bot đang trả lời"><i /><i /><i /></div> : null}
      </div>

      {toast ? <p className="chat-toast" role="status">{toast}</p> : null}

      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); if (text.trim()) act({ text }, text.trim()); }}>
        <label><span className="sr">Dán link món hoặc gõ câu trả lời cho bot</span>
          <Icon name="link" size={18} />
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Dán link món, hoặc gõ trả lời cho bot"
            autoComplete="off" maxLength={2000} enterKeyHint="send" /><PasteButton /></label>
        <button type="submit" disabled={busy || !text.trim()} aria-label="Gửi"><Icon name="send" size={18} /><span>Gửi</span></button>
      </form>
      <div className="chat-chips" aria-label="Thao tác nhanh">{SHORTCUTS.map(([label, data]) => (
        <button key={data} type="button" disabled={busy} onClick={() => act({ data }, label)}>{label}</button>
      ))}</div>
    </section>
  );
}
