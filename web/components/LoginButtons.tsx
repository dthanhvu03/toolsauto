"use client";
// Đăng nhập ví web (PLAN-235, giao diện PLAN-243): hai nút cùng cỡ, cùng kiểu. Dùng chung cho /dang-nhap, /vi và tờ «Mua có hoàn».
//  - Google: nút chính thức (Google Identity Services, không cho tự vẽ), chữ ngắn, rộng bằng nút Telegram.
//  - Telegram: nút tự vẽ tiếng Việt gọi Telegram.Login.auth. Không mở được cửa sổ / khách đóng giữa chừng → hiện nút chính
//    thức của Telegram. Thiếu WEB_TELEGRAM_BOT_ID → dùng luôn nút chính thức.
//  - Trong Zalo / Facebook / Threads: Google chặn đăng nhập ở trình duyệt nhúng → mời mở Safari / Chrome, đúng món đang xem.
// Cả hai chỉ đưa dữ liệu đã ký cho máy chủ web; máy chủ kiểm chữ ký rồi đặt cookie phiên.
import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
import { isInApp, leaveApp } from "./Install";

type TgUser = Record<string, unknown>;
declare global {
  interface Window {
    google?: any;
    onTelegramAuth?: (user: TgUser) => void;
    Telegram?: { Login?: { auth: (o: Record<string, unknown>, cb: (user: TgUser | false) => void) => void } };
  }
}
export type LoginConfig = { googleClientId: string; telegramBot: string; telegramBotId: string };
type Outcome = "ok" | "closed" | "bad";

async function send(path: string, body: unknown): Promise<Outcome> {
  try {
    const res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) });
    if (res.ok) return "ok";
    return res.status === 503 ? "closed" : "bad";
  } catch { return "bad"; }
}

const MSG = { closed: "Ví trên web đang tạm đóng, bạn dùng ví trong bot nhé.", bad: "Đăng nhập chưa được, bạn thử lại giúp mình." };
const TG_SRC = "https://telegram.org/js/telegram-widget.js?22";

function script(src: string, onload?: () => void, onerror?: () => void): HTMLScriptElement {
  const s = document.createElement("script");
  s.src = src; s.async = true;
  if (onload) s.onload = onload;
  if (onerror) s.onerror = onerror;
  return s;
}

export function LoginButtons({ googleClientId, telegramBot, telegramBotId, next = "/vi", onDone }: LoginConfig & { next?: string; onDone?: () => void }) {
  const google = useRef<HTMLDivElement>(null);
  const widget = useRef<HTMLDivElement>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [inApp, setInApp] = useState<"" | "Safari" | "Chrome">("");
  const [gReady, setGReady] = useState(false);
  const [tgReady, setTgReady] = useState(false);
  const [official, setOfficial] = useState(!telegramBotId);
  const after = useRef(onDone); // có onDone (tờ «Mua có hoàn»): ở lại trang, làm tiếp việc đang dở
  useEffect(() => { after.current = onDone; }, [onDone]);

  async function login(path: string, body: unknown) {
    setBusy(true); setMsg("");
    const r = await send(path, body);
    if (r !== "ok") { setBusy(false); setMsg(MSG[r]); return; }
    if (after.current) { setBusy(false); after.current(); } else location.href = next;
  }
  const loginRef = useRef(login);
  useEffect(() => { loginRef.current = login; });

  useEffect(() => {
    const ua = navigator.userAgent;
    if (isInApp(ua)) setInApp(/iPhone|iPad|iPod/i.test(ua) ? "Safari" : "Chrome");
  }, []);

  useEffect(() => {
    const box = google.current;
    if (!googleClientId || !box) return;
    const fail = () => setMsg("Không tải được nút Google. Tắt chặn quảng cáo rồi tải lại trang, hoặc dùng Telegram.");
    const draw = () => {
      if (!window.google || !box.isConnected) return;
      window.google.accounts.id.initialize({ client_id: googleClientId, ux_mode: "popup",
        callback: (r: { credential?: string }) => loginRef.current("/api/tai-khoan/google", { credential: r.credential }) });
      window.google.accounts.id.renderButton(box, { theme: "outline", size: "large", shape: "pill", text: "signin_with", logo_alignment: "center",
        locale: "vi", width: Math.min(360, Math.max(200, Math.floor(box.clientWidth))) });
      setGReady(true);
    };
    if (window.google?.accounts?.id) draw(); else document.head.appendChild(script("https://accounts.google.com/gsi/client", draw, fail));
    // Nút Google là iframe không có title: đặt tên cho trình đọc màn hình (Lighthouse 18/12).
    const watch = new MutationObserver(() => box.querySelectorAll("iframe:not([title])").forEach((f) => f.setAttribute("title", "Đăng nhập bằng Google")));
    watch.observe(box, { childList: true, subtree: true });
    return () => watch.disconnect();
  }, [googleClientId]);

  useEffect(() => {
    if (!telegramBot) return;
    if (!official) { // tải sẵn để lúc bấm mở được cửa sổ ngay (Safari chặn cửa sổ mở trễ)
      if (window.Telegram?.Login) { setTgReady(true); return; }
      document.head.appendChild(script(TG_SRC, () => setTgReady(true), () => setOfficial(true)));
      return;
    }
    const box = widget.current;
    if (!box || box.childElementCount) return;
    window.onTelegramAuth = (user) => loginRef.current("/api/tai-khoan/telegram", user);
    const s = script(TG_SRC);
    const set: Record<string, string> = { "telegram-login": telegramBot, size: "large", radius: "20", lang: "vi", onauth: "onTelegramAuth(user)", "request-access": "write" };
    for (const [k, v] of Object.entries(set)) s.setAttribute(`data-${k}`, v);
    box.appendChild(s);
    const watch = new MutationObserver(() => box.querySelectorAll("iframe:not([title])").forEach((f) => f.setAttribute("title", "Đăng nhập bằng Telegram")));
    watch.observe(box, { childList: true, subtree: true });
    return () => watch.disconnect();
  }, [telegramBot, official]);

  function telegram() {
    const auth = window.Telegram?.Login?.auth;
    const backup = (why: string) => { setOfficial(true); setMsg(why); };
    if (!auth) return backup("Bấm nút xanh của Telegram bên dưới để đăng nhập.");
    setMsg("");
    // Script Telegram không báo khi trình duyệt chặn cửa sổ: nhìn kết quả window.open trong đúng lượt gọi này.
    const open = window.open;
    let opened = false;
    window.open = (...a) => { const w = open.apply(window, a); opened = !!w; return w; };
    try {
      auth({ bot_id: telegramBotId, request_access: "write", lang: "vi" }, (user) => {
        if (user) loginRef.current("/api/tai-khoan/telegram", user);
        else backup("Chưa đăng nhập xong. Thử lại bằng nút xanh của Telegram bên dưới.");
      });
    } catch { opened = false; } finally { window.open = open; }
    if (!opened) backup("Trình duyệt chặn cửa sổ Telegram. Bấm nút xanh bên dưới để đăng nhập.");
  }

  return (
    <div className="login" aria-busy={busy}>
      {inApp ? (
        <div className="login-inapp"><p><b>Bạn đang xem trong app khác.</b> Google không cho đăng nhập ở đây, mở bằng {inApp} là được.</p>
          <button type="button" className="btn main" onClick={() => leaveApp(new URL(next, location.origin))}>Mở bằng {inApp}</button></div>
      ) : null}
      <div className={`login-buttons${busy ? " is-busy" : ""}`}>
        {googleClientId ? <div className="login-google"><div ref={google} />{gReady ? null : <span className="login-wait" aria-hidden="true" />}</div> : null}
        {telegramBot && !official ? (
          <button type="button" className="login-tg" onClick={telegram} disabled={!tgReady || busy}>
            <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24"><circle cx="12" cy="12" r="12" fill="#229ed9" />
              <path fill="#fff" d="M5.4 11.8 17 7.3c.6-.2 1 .1.9.9l-2 9.3c-.1.7-.6.8-1.1.5l-3-2.2-1.5 1.4c-.2.2-.3.3-.6.3l.2-3 5.6-5c.2-.3 0-.4-.3-.2l-6.9 4.3-3-.9c-.6-.2-.6-.6.1-.9z" /></svg>
            Đăng nhập bằng Telegram</button>
        ) : null}
        {telegramBot && official ? <div ref={widget} className="login-telegram" /> : null}
      </div>
      {busy ? <p className="login-busy" role="status"><i className="spin" aria-hidden="true" />Đang đăng nhập…</p> : null}
      <p className="hint bad login-msg" aria-live="polite">{msg}</p>
      <details className="login-zalo"><summary>Bạn đang dùng bot Zalo?</summary>
        <p>Mở bot Zalo, gõ <code>web</code>. Bot gửi link đăng nhập dùng một lần (10 phút), mở ra là thấy đúng ví Zalo của bạn.</p></details>
      <p className="login-safe"><Icon name="shield" size={15} />Web chỉ lưu mã tài khoản và tên hiển thị, không lưu email hay ảnh.</p>
    </div>
  );
}
