"use client";
// Đăng nhập ví web (PLAN-235, giao diện PLAN-243): hai nút cùng cỡ, cùng kiểu. Dùng chung cho /dang-nhap, /vi và tờ «Mua có hoàn».
//  - Google: nút chính thức (Google Identity Services, không cho tự vẽ), chữ ngắn, rộng bằng nút Telegram.
//  - Telegram: mở app / quét QR, bấm đúng số trong bot (TelegramLogin, PLAN-290). «Cách khác» mới tải nút chính thức của
//    Telegram (gõ số điện thoại trên web) cho máy không có app.
//  - Trong Zalo / Facebook / Threads: Google chặn đăng nhập ở trình duyệt nhúng → mời mở Safari / Chrome, đúng món đang xem.
// Cả hai chỉ đưa dữ liệu đã ký cho máy chủ web; máy chủ kiểm chữ ký rồi đặt cookie phiên.
import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
import { isInApp, leaveApp } from "./Install";
import { TelegramLogin } from "./TelegramLogin";

type TgUser = Record<string, unknown>;
declare global {
  interface Window {
    google?: any;
    onTelegramAuth?: (user: TgUser) => void;
  }
}
export type LoginConfig = { googleClientId: string; telegramBot: string };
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

export function LoginButtons({ googleClientId, telegramBot, next = "/vi", onDone }: LoginConfig & { next?: string; onDone?: () => void }) {
  const google = useRef<HTMLDivElement>(null);
  const widget = useRef<HTMLDivElement>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [inApp, setInApp] = useState<"" | "Safari" | "Chrome">("");
  const [gReady, setGReady] = useState(false);
  const [official, setOfficial] = useState(false);
  const after = useRef(onDone); // có onDone (tờ «Mua có hoàn»): ở lại trang, làm tiếp việc đang dở
  useEffect(() => { after.current = onDone; }, [onDone]);

  async function login(path: string, body: unknown) {
    setBusy(true); setMsg("");
    const r = await send(path, body);
    if (r !== "ok") { setBusy(false); setMsg(MSG[r]); return; }
    entered();
  }
  function entered() {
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
    if (!telegramBot || !official) return;
    const box = widget.current;
    if (!box || box.childElementCount) return;
    window.onTelegramAuth = (user) => loginRef.current("/api/tai-khoan/telegram", user);
    const s = script(TG_SRC, undefined, () => setMsg("Không tải được nút Telegram. Tắt chặn quảng cáo rồi tải lại trang."));
    const set: Record<string, string> = { "telegram-login": telegramBot, size: "large", radius: "20", lang: "vi", onauth: "onTelegramAuth(user)", "request-access": "write" };
    for (const [k, v] of Object.entries(set)) s.setAttribute(`data-${k}`, v);
    box.appendChild(s);
    const watch = new MutationObserver(() => box.querySelectorAll("iframe:not([title])").forEach((f) => f.setAttribute("title", "Đăng nhập bằng Telegram")));
    watch.observe(box, { childList: true, subtree: true });
    return () => watch.disconnect();
  }, [telegramBot, official]);

  return (
    <div className="login" aria-busy={busy}>
      {inApp ? (
        <div className="login-inapp"><p><b>Bạn đang xem trong app khác.</b> Google không cho đăng nhập ở đây, mở bằng {inApp} là được.</p>
          <button type="button" className="btn main" onClick={() => leaveApp(new URL(next, location.origin))}>Mở bằng {inApp}</button></div>
      ) : null}
      <div className={`login-buttons${busy ? " is-busy" : ""}`}>
        {googleClientId ? <div className="login-google"><div ref={google} />{gReady ? null : <span className="login-wait" aria-hidden="true" />}</div> : null}
        {telegramBot ? <TelegramLogin onDone={entered} onOther={() => setOfficial(true)} /> : null}
        {telegramBot && official ? <div className="login-other"><p>Gõ số điện thoại Telegram trên web:</p><div ref={widget} className="login-telegram" /></div> : null}
      </div>
      {busy ? <p className="login-busy" role="status"><i className="spin" aria-hidden="true" />Đang đăng nhập…</p> : null}
      <p className="hint bad login-msg" aria-live="polite">{msg}</p>
      <details className="login-zalo"><summary>Bạn đang dùng bot Zalo?</summary>
        <p>Mở bot Zalo, gõ <code>web</code>. Bot gửi link đăng nhập dùng một lần (10 phút), mở ra là thấy đúng ví Zalo của bạn.</p></details>
      <p className="login-safe"><Icon name="shield" size={15} />Web chỉ lưu mã tài khoản và tên hiển thị, không lưu email hay ảnh.</p>
    </div>
  );
}
