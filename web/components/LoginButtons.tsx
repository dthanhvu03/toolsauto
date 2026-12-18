"use client";
// Đăng nhập ví web (PLAN-235): nút Google (Google Identity Services) và nút Telegram chính thức.
// Cả hai chỉ đưa dữ liệu đã ký cho máy chủ web; máy chủ kiểm chữ ký rồi đặt cookie phiên.
import { useEffect, useRef, useState } from "react";

declare global {
  interface Window {
    google?: any;
    onTelegramAuth?: (user: Record<string, unknown>) => void;
  }
}

async function send(path: string, body: unknown): Promise<"ok" | "closed" | "bad"> {
  try {
    const res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) });
    if (res.ok) return "ok";
    return res.status === 503 ? "closed" : "bad";
  } catch { return "bad"; }
}

const MSG = { closed: "Ví trên web đang tạm đóng, bạn dùng ví trong bot nhé.", bad: "Đăng nhập chưa được, bạn thử lại giúp mình." };

export function LoginButtons({ googleClientId, telegramBot, next = "/vi" }: { googleClientId: string; telegramBot: string; next?: string }) {
  const google = useRef<HTMLDivElement>(null);
  const telegram = useRef<HTMLDivElement>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const done = (r: "ok" | "closed" | "bad") => {
      setBusy(false);
      if (r === "ok") location.href = next; else setMsg(MSG[r]);
    };
    if (googleClientId && google.current) {
      const s = document.createElement("script");
      s.src = "https://accounts.google.com/gsi/client"; s.async = true;
      s.onload = () => {
        window.google?.accounts.id.initialize({
          client_id: googleClientId, ux_mode: "popup",
          callback: (r: { credential?: string }) => { setBusy(true); send("/api/tai-khoan/google", { credential: r.credential }).then(done); },
        });
        window.google?.accounts.id.renderButton(google.current, { theme: "outline", size: "large", shape: "pill", text: "continue_with", locale: "vi", width: 300 });
      };
      document.head.appendChild(s);
    }
    if (telegramBot && telegram.current) {
      window.onTelegramAuth = (user) => { setBusy(true); send("/api/tai-khoan/telegram", user).then(done); };
      const s = document.createElement("script");
      s.src = "https://telegram.org/js/telegram-widget.js?22"; s.async = true;
      s.setAttribute("data-telegram-login", telegramBot);
      s.setAttribute("data-size", "large");
      s.setAttribute("data-radius", "20");
      s.setAttribute("data-onauth", "onTelegramAuth(user)");
      s.setAttribute("data-request-access", "write");
      telegram.current.appendChild(s);
    }
    // Trình chặn quảng cáo / mạng chặn script Google, Telegram: sau 6 giây chưa có nút thì báo cách khác.
    const timer = setTimeout(() => {
      const shown = (google.current?.childElementCount ?? 0) + (telegram.current?.querySelector("iframe") ? 1 : 0);
      if (!shown) setMsg("Không tải được nút đăng nhập. Tắt chặn quảng cáo rồi tải lại trang, hoặc dùng ví trong bot.");
    }, 6000);
    return () => clearTimeout(timer);
  }, [googleClientId, telegramBot, next]);

  return (
    <div className="login-buttons" aria-busy={busy}>
      {googleClientId ? <div ref={google} className="login-google" /> : null}
      {telegramBot ? <div ref={telegram} className="login-telegram" /> : null}
      <p className="hint bad" aria-live="polite">{msg}</p>
    </div>
  );
}
