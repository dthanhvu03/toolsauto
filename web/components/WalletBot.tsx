"use client";
// PLAN-238: ví kiểu ví điện tử. Lõi vẫn là bot (PLAN-235, POST /api/tai-khoan/bot): web chỉ vẽ câu trả lời (HTML đã lọc
// phía máy chủ) thành thẻ, nút chọn thành danh sách, không còn bong bóng chat.
//  - LinkMaker: ô dán link → thẻ kết quả (link mua có hoàn) ngay dưới.
//  - WalletActions: hàng nút Rút tiền · Đơn hàng · Hỗ trợ · Điều khoản → mở tờ trượt từ dưới, làm tiếp trong tờ.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "@/components/Icon";
import { PasteButton } from "@/components/PasteButton";
import type { Reply } from "@/lib/account";
import { marketIn, marketOf, track } from "@/lib/track";

type Body = { text?: string; data?: string };

export function useBot(onAuth?: () => void) {
  const [reply, setReply] = useState<Reply | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const making = useRef(""); // sàn của link đang tạo; tạo xong thì xoá để mỗi link chỉ ghi GA một lần

  async function act(body: Body): Promise<boolean> {
    if (busy) return false;
    setBusy(true); setToast("");
    if (body.text) making.current = marketIn(body.text);
    try {
      const res = await fetch("/api/tai-khoan/bot", { method: "POST", headers: { "content-type": "application/json" },
        credentials: "same-origin", body: JSON.stringify(body) });
      if (res.status === 401) { if (onAuth) onAuth(); else location.href = "/dang-nhap"; return false; }
      if (res.status === 429) { setToast("Bạn thao tác nhanh quá, chờ một phút nhé."); return false; }
      if (!res.ok) { setToast("Chưa làm được, bạn thử lại sau ít phút."); return false; }
      const data = (await res.json()) as Reply;
      if (data.toast) setToast(data.toast);
      if (data.html) setReply(data);
      const url = making.current && data.buttons?.flat().find((b) => b.url && !/^https:\/\/(t\.me|zalo\.me)\//.test(b.url))?.url;
      if (url) { track("cashback_link_create", { marketplace: marketOf(url) || making.current }); making.current = ""; }
      return true;
    } catch { setToast("Mạng chập chờn, bạn thử lại nhé."); return false; }
    finally { setBusy(false); }
  }
  return { reply, busy, toast, act, clear: () => { setReply(null); setToast(""); } };
}

/** Câu trả lời bot dạng thẻ: chữ + nút mở link (nút to) + lựa chọn (danh sách). */
export function ReplyCard({ reply, busy, onPick }: { reply: Reply; busy: boolean; onPick: (data: string) => void }) {
  const links = reply.buttons.flat().filter((b) => b.url);
  const picks = reply.buttons.flat().filter((b) => !b.url && b.data);
  return (
    <div className={`reply-card${busy ? " is-busy" : ""}`}>
      <div className="bot-text" dangerouslySetInnerHTML={{ __html: reply.html }} />
      {links.length ? <div className="reply-links">{links.map((b, i) => (
        <a key={i} className="btn main big" href={b.url} data-dest="cashback_link" target="_blank" rel="noopener nofollow">{b.text}</a>))}</div> : null}
      {picks.length ? <div className="reply-picks">{picks.map((b, i) => (
        <button key={i} type="button" disabled={busy} onClick={() => onPick(b.data!)}>{b.text}<span aria-hidden="true">›</span></button>))}</div> : null}
    </div>
  );
}

export function LinkMaker({ start }: { start?: string }) {
  const bot = useBot();
  const [text, setText] = useState(start ?? "");
  return (
    <section className="panel maker" aria-label="Tạo link mua có hoàn">
      <div className="maker-head"><span className="maker-ic"><Icon name="link" size={20} /></span>
        <div><h2>Tạo link mua có hoàn</h2><p className="fine">Dán link món Shopee hoặc TikTok Shop, mua bằng link được tạo.</p></div></div>
      <form className="maker-form" onSubmit={async (e) => { e.preventDefault(); if (text.trim() && await bot.act({ text: text.trim() })) setText(""); }}>
        <label><span className="sr">Link món</span>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Dán link món vào đây" autoComplete="off"
            maxLength={2000} enterKeyHint="go" readOnly={bot.busy} /><PasteButton /></label>
        <button type="submit" className="btn main big" disabled={bot.busy || !text.trim()}>
          {bot.busy ? <><i className="spin" aria-hidden="true" />Đang tạo link…</> : "Tạo link"}</button>
      </form>
      {bot.toast ? <p className="maker-toast" role="status">{bot.toast}</p> : null}
      {bot.reply ? <ReplyCard reply={bot.reply} busy={bot.busy} onPick={(data) => bot.act({ data })} /> : (
        <ol className="maker-steps">
          <li>Trên app Shopee / TikTok: <b>Chia sẻ → Sao chép liên kết</b></li>
          <li>Dán vào ô trên, bấm <b>Tạo link</b></li>
          <li>Mua bằng nút <b>Mua</b> hiện ra. Nhận hàng xong, tiền hoàn vào ví</li>
        </ol>
      )}
    </section>
  );
}

const ACTIONS = [
  { data: "u:p:wallet", label: "Rút tiền", title: "Ví và rút tiền", icon: "wallet" },
  { data: "u:p:orders", label: "Đơn hàng", title: "Đơn hàng", icon: "bag" },
  { data: "u:p:support", label: "Hỗ trợ", title: "Hỗ trợ", icon: "send" },
  { data: "u:p:rules", label: "Điều khoản", title: "Điều khoản", icon: "shield" },
] as const;

export function WalletActions({ canWithdraw }: { canWithdraw: boolean }) {
  const bot = useBot();
  const [open, setOpen] = useState<(typeof ACTIONS)[number] | null>(null);
  const [text, setText] = useState("");

  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(null); };
    document.body.style.overflow = "hidden";
    addEventListener("keydown", esc);
    return () => { document.body.style.overflow = ""; removeEventListener("keydown", esc); };
  }, [open]);

  function start(a: (typeof ACTIONS)[number]) {
    bot.clear(); setText(""); setOpen(a);
    bot.act({ data: a.data });
  }

  return (
    <>
      <nav className="wallet-acts" aria-label="Thao tác ví">
        {ACTIONS.filter((a) => canWithdraw || a.data !== "u:p:wallet").map((a) => (
          <button key={a.data} type="button" onClick={() => start(a)}>
            <span className="act-ic"><Icon name={a.icon} size={22} /></span>{a.label}</button>
        ))}
      </nav>
      {open ? createPortal(
        <div className="sheet-wrap" onClick={() => setOpen(null)}>
          <div className="sheet wallet-sheet" role="dialog" aria-modal="true" aria-label={open.title} onClick={(e) => e.stopPropagation()}>
            <div className="sheet-grip" aria-hidden="true" />
            <div className="sheet-head"><b>{open.title}</b>
              <button type="button" onClick={() => setOpen(null)} aria-label="Đóng"><Icon name="close" size={20} /></button></div>
            <div aria-live="polite" className="sheet-body">
              {bot.reply ? <ReplyCard reply={bot.reply} busy={bot.busy} onPick={(data) => bot.act({ data })} />
                : bot.busy ? <div className="sheet-loading"><i className="spin" aria-hidden="true" />Đang mở…</div> : null}
              {bot.toast ? <p className="maker-toast" role="status">{bot.toast}</p> : null}
            </div>
            <form className="sheet-input" onSubmit={async (e) => { e.preventDefault(); if (text.trim() && await bot.act({ text: text.trim() })) setText(""); }}>
              <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Nhập khi được hỏi (số tài khoản, số tiền…)"
                autoComplete="off" maxLength={2000} enterKeyHint="send" aria-label="Nhập trả lời" />
              <button type="submit" disabled={bot.busy || !text.trim()} aria-label="Gửi"><Icon name="send" size={18} /></button>
            </form>
          </div>
        </div>, document.body,
      ) : null}
    </>
  );
}
