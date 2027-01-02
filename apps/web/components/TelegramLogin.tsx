"use client";
// Đăng nhập bằng app Telegram, không gõ số điện thoại (PLAN-290). Điện thoại: nút mở thẳng app. Máy tính: quét QR.
// Web hiện một số, khách bấm đúng số đó trong bot; trang hỏi máy chủ 2 giây một lần, quay lại từ Telegram thì hỏi ngay.
import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";

type Ask = { url: string; qr: string; number: number; until: number };
type State = "waiting" | "opened" | "denied" | "expired" | "approved";
const KEEP = "md_tg_login"; // máy chưa cài Telegram thì link mở trang khác: bấm quay lại vẫn còn bước này
const post = (step: "start" | "wait") => fetch("/api/tai-khoan/telegram", { method: "POST", credentials: "same-origin",
  headers: { "content-type": "application/json" }, body: JSON.stringify({ step }) });

function kept(): Ask | null {
  try { const ask = JSON.parse(sessionStorage.getItem(KEEP) ?? "null") as Ask | null; return ask && ask.until > Date.now() ? ask : null; } catch { return null; }
}
function keep(ask: Ask | null) {
  try { if (ask) sessionStorage.setItem(KEEP, JSON.stringify(ask)); else sessionStorage.removeItem(KEEP); } catch { /* chế độ riêng tư */ }
}

export const TgMark = () => (
  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24"><circle cx="12" cy="12" r="12" fill="#229ed9" />
    <path fill="#fff" d="M5.4 11.8 17 7.3c.6-.2 1 .1.9.9l-2 9.3c-.1.7-.6.8-1.1.5l-3-2.2-1.5 1.4c-.2.2-.3.3-.6.3l.2-3 5.6-5c.2-.3 0-.4-.3-.2l-6.9 4.3-3-.9c-.6-.2-.6-.6.1-.9z" /></svg>);

export function TelegramLogin({ onDone, onOther }: { onDone: () => void; onOther: () => void }) {
  const [ask, setAsk] = useState<Ask | null>(null);
  const [state, setState] = useState<State>("waiting");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const done = useRef(onDone);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => { done.current = onDone; }, [onDone]);
  useEffect(() => { setAsk(kept()); }, []);

  const close = (why = "") => { keep(null); setAsk(null); setMsg(why); };

  async function start() {
    setBusy(true); setMsg("");
    try {
      const res = await post("start");
      if (!res.ok) throw new Error(String(res.status));
      const got = await res.json();
      const next = { url: got.url, qr: got.qr, number: got.number, until: Date.now() + got.seconds * 1000 };
      keep(next); setState("waiting"); setAsk(next);
    } catch (e) {
      setMsg((e as Error).message === "429" ? "Bạn bấm hơi nhanh, chờ một phút rồi thử lại nhé." : "Chưa mở được Telegram. Bạn thử lại, hoặc chọn cách khác bên dưới.");
    } finally { setBusy(false); }
  }

  useEffect(() => {
    if (!ask) return;
    panel.current?.focus();
    let stop = false, asking = false, timer = 0;
    const look = async () => {
      if (stop || asking || document.hidden) return;
      asking = true;
      try {
        const res = await post("wait");
        const got: State | undefined = res.ok ? (await res.json()).state : undefined; // lỗi mạng: lượt sau hỏi lại
        if (stop || !got) return;
        if (got === "approved") { stop = true; keep(null); setState(got); done.current(); }
        else if (got === "denied") close("Lần đăng nhập này đã bị huỷ trong Telegram. Bạn bấm lại để lấy số mới.");
        else if (got === "expired") close("Hết 5 phút rồi. Bạn bấm lại để lấy số mới.");
        else setState(got);
      } catch { /* mất mạng: lượt sau hỏi lại */ } finally { asking = false; }
    };
    timer = window.setInterval(look, 2000);
    document.addEventListener("visibilitychange", look);
    window.addEventListener("focus", look);
    look();
    return () => { stop = true; clearInterval(timer); document.removeEventListener("visibilitychange", look); window.removeEventListener("focus", look); };
  }, [ask]);

  if (!ask) return (<>
    <button type="button" className="login-tg" onClick={start} disabled={busy}>
      {busy ? <i className="spin" aria-hidden="true" /> : <TgMark />}Đăng nhập bằng Telegram</button>
    {msg ? <p className="hint bad login-msg" role="status">{msg} <button type="button" className="login-link" onClick={onOther}>Cách khác</button></p> : null}
  </>);

  return (
    <div className="tg-ask" ref={panel} tabIndex={-1} aria-label="Đăng nhập bằng Telegram">
      <p className="tg-step"><b>1</b><span>Nhớ số này</span></p>
      <strong className="tg-number">{ask.number}</strong>
      <p className="tg-step tg-wide"><b>2</b><span>Quét mã bằng camera điện thoại, bấm <em>Start</em></span></p>
      <p className="tg-step tg-slim"><b>2</b><span>Mở Telegram, bấm <em>Start</em></span></p>
      <img className="tg-qr tg-wide" alt="Mã QR mở bot Telegram để đăng nhập" width={184} height={184} src={`data:image/svg+xml,${encodeURIComponent(ask.qr)}`} />
      <a className="btn main tg-slim" href={ask.url}><Icon name="send" />Mở Telegram</a>
      <a className="login-link tg-wide" href={ask.url} target="_blank" rel="noopener">Mở Telegram trên máy này</a>
      <p className="tg-step"><b>3</b><span>Bấm đúng số <em>{ask.number}</em> trong bot, rồi quay lại đây</span></p>
      <p className="tg-wait" role="status"><i className="spin" aria-hidden="true" />
        {state === "approved" ? "Xong, đang vào ví…" : state === "opened" ? `Bot đang chờ bạn bấm số ${ask.number}` : "Đang chờ bạn mở Telegram…"}</p>
      <p className="tg-foot"><button type="button" className="login-link" onClick={() => close()}>Huỷ</button>
        <button type="button" className="login-link" onClick={() => { close(); onOther(); }}>Cách khác</button></p>
    </div>
  );
}
